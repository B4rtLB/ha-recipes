"""Does a read recipe say what its source says? Pure Python (tested in dev/test_parser.py).

Only for web pages with schema.org JSON-LD: its ingredient lines, step times and total time
are a structured reference to hold the AI's reading against. The AI may reword, regroup and
(when the language setting asks for it) translate, but every source ingredient keeps its
amount, every time in the steps stays, and nothing appears that the source never mentions.

``review`` lists what differs: ``problems`` (shown as "Check this" when a second reading
does not fix them) and ``hints`` (only a reason to read again). ``anchor`` puts the
source's own total time and servings in place of the AI's.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import re
from typing import Any

from . import parser

# Words that don't say which ingredient it is.
_STOP = {
    "hele", "heel", "halve", "verse", "vers", "grote", "groot", "kleine", "klein", "fijne", "fijn", "grove", "grof",
    "gemalen", "milde", "mild", "extra", "vierge", "naar", "smaak", "voor", "van", "het", "een", "met", "zonder",
    "fresh", "large", "small", "medium", "whole", "ground", "fine", "finely", "coarse", "virgin", "the", "and",
    "for", "with", "without", "taste", "optional", "optioneel", "eventueel",
}
_WORD = re.compile(r"[a-zà-ÿ]+")
_UNIT_ALIASES = {word: canon for canon, (_, _, words) in parser._UNIT_DEFS.items() for word in (canon, *words) if word}
# "1 el stoofvocht", "1 tl water" in a step: the amount and its unit.
_STEP_AMOUNT = re.compile(
    rf"(?<![\w.,/]){parser._NUM}\s*(?P<unit>{'|'.join(sorted(map(re.escape, _UNIT_ALIASES), key=len, reverse=True))})(?![\wà-ÿ])",
    re.IGNORECASE,
)
# A plain number of servings: "4", "4 porties", "Serves 4", "4 personen".
_PLAIN_YIELD = re.compile(
    r"(?:serves\s+|voor\s+)?(\d+)\s*(?:porties?|personen|persoon|pers\.?|servings?|people|persons|portions?)?",
    re.IGNORECASE,
)


@dataclass
class Review:
    problems: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)

    @property
    def score(self) -> int:
        return 2 * len(self.problems) + len(self.hints)


def _words(text: Any) -> set[str]:
    return {w for w in _WORD.findall(str(text or "").lower()) if len(w) >= 3 and w not in _STOP}


def _same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    # plurals ("kruidnagel" / "kruidnagels") and Dutch compounds ("olie" / "olijfolie")
    return len(short) >= 4 and (long.startswith(short) or long.endswith(short))


def same_thing(a: Any, b: Any) -> bool:
    """Do two ingredient names share a word that says what it is?"""
    return any(_same_word(x, y) for x in _words(a) for y in _words(b))


def canon_unit(unit: Any) -> str | None:
    """"el" -> "tbsp", "Gram" -> "g"; None for no unit; unknown units are kept lower-cased."""
    if not unit:
        return None
    word = str(unit).strip().lower().rstrip(".")
    return _UNIT_ALIASES.get(word, word)


def _base(qty: float, unit: str | None) -> tuple[str | None, float]:
    """Mass in g and volume in ml, so "1 kg" and "1000 g" are the same; spoons and pieces stay."""
    unit = canon_unit(unit)
    if unit in parser._UNIT_DEFS:
        kind, factor, _ = parser._UNIT_DEFS[unit]
        if kind in ("mass", "volume"):
            return kind, qty * factor
    return unit, qty


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.12 * max(abs(a), abs(b)), 0.01)


def _same_amount(src: dict[str, Any], item: dict[str, Any]) -> bool | None:
    """True / False when the two amounts can be compared, None when they can't (g against pieces)."""
    if src.get("qty") is None or item.get("qty") is None:
        return None
    a_kind, a = _base(float(src["qty"]), src.get("unit"))
    b_kind, b = _base(float(item["qty"]), item.get("unit"))
    if a_kind == b_kind:
        return _close(a, b)
    def counted(kind: str | None) -> bool:  # pieces: no unit, "stick", "whole", "clove"...
        return kind is None or kind not in ("mass", "volume") and parser._UNIT_DEFS.get(kind, ("count",))[0] == "count"

    if counted(a_kind) and counted(b_kind) and None in (a_kind, b_kind):
        return _close(a, b)  # "4 kruidnagels" against 4 "whole", 1 "kaneelstokje" against 1 "stick"
    return None  # g against pieces, tbsp against ml: can't tell


def _fmt_seconds(seconds: int) -> str:
    hours, minutes = divmod(seconds // 60, 60)
    if hours and minutes:
        return f"{hours} h {minutes} min"
    return f"{hours} h" if hours else f"{minutes} min"


def _amount_text(item: dict[str, Any]) -> str:
    qty = item.get("qty")
    if qty is None:
        return "no amount"
    qty = int(qty) if float(qty).is_integer() else qty
    return f"{qty} {item.get('unit') or ''}".strip()


def reference(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """The reference from ``sources.jsonld_to_data``: parsed ingredient lines, steps, times."""
    if not data:
        return None
    lines = [line for group in data.get("ingredient_groups") or [] for line in group.get("items") or [] if isinstance(line, str)]
    if len(lines) < 2:
        return None
    return {
        "ingredients": [{**parser.parse_ingredient(line), "line": line} for line in lines],
        "steps": [s for s in data.get("steps") or [] if isinstance(s, str)],
        "total_min": data.get("total_min"),
        "prep_min": data.get("prep_min"),
        "cook_min": data.get("cook_min"),
        "servings_text": data.get("servings_text"),
    }


def _plain_servings(text: Any) -> int | None:
    match = _PLAIN_YIELD.fullmatch(str(text or "").strip())
    return int(match.group(1)) if match and int(match.group(1)) > 0 else None


def anchor(fields: dict[str, Any], ref: dict[str, Any] | None) -> dict[str, Any]:
    """The source's own times and servings win over the AI's reading or estimate."""
    if not ref:
        return fields
    out = dict(fields)
    for key in ("prep_min", "cook_min", "total_min"):
        if ref.get(key):
            out[key] = ref[key]
    total = out.get("total_min")
    if ref.get("total_min") and (out.get("prep_min") or 0) + (out.get("cook_min") or 0) > total:
        # an estimate that doesn't fit the source's total: better none
        if not ref.get("prep_min"):
            out["prep_min"] = None
        if not ref.get("cook_min"):
            out["cook_min"] = None
    if ref.get("total_min") and all(out.get(k) is None or ref.get(k) for k in ("prep_min", "cook_min")):
        out["estimated"] = False
    if (servings := _plain_servings(ref.get("servings_text"))) and not out.get("servings_text"):
        out["servings"] = servings
    return out


def review(fields: dict[str, Any], ref: dict[str, Any] | None, source_text: str = "", same_language: bool = True) -> Review:
    """What the reading (``ai.normalize`` output) leaves out or changes compared with the source."""
    result = Review()
    if not ref:
        return result
    items = [item for group in fields.get("ingredient_groups") or [] for item in group.get("items") or []]
    claimed: set[int] = set()

    for src in ref["ingredients"]:
        by_name = [i for i, item in enumerate(items) if same_thing(src.get("name"), item.get("name"))]
        found = by_name or [
            i for i, item in enumerate(items) if i not in claimed and _same_amount(src, item) and src.get("qty") is not None
        ][:1]
        if not found:
            result.problems.append(f"Missing: {src['line']}")
            continue
        claimed.update(found)
        if src.get("qty") is None:
            continue
        with_amount = [items[i] for i in found if items[i].get("qty") is not None]
        if not with_amount:
            result.problems.append(f"No amount for {items[found[0]]['name']} (source: {src['line']})")
            continue
        verdicts = [_same_amount(src, item) for item in with_amount]
        if any(verdicts) or all(v is None for v in verdicts):
            continue
        total = {"qty": sum(float(item["qty"]) for item in with_amount), "unit": with_amount[0].get("unit")}
        if len({canon_unit(item.get("unit")) for item in with_amount}) == 1 and _same_amount(src, total):
            continue  # divided over two components
        read = " + ".join(_amount_text(item) for item in with_amount)
        result.problems.append(f"Amount changed: {src['line']} became {read}")

    if same_language:
        text = source_text.lower()
        for i, item in enumerate(items):
            if i in claimed:
                continue
            words = _words(item.get("name"))
            if words and not any(w in text or (len(w) > 4 and w[:-1] in text) for w in words):
                result.problems.append(f"Not in the source: {item.get('name')}")

    steps = fields.get("steps") or []
    in_text = Counter(s for step in steps for s in parser.find_durations(step.get("text") or ""))
    on_timer = Counter(int(t["seconds"]) for step in steps for t in step.get("timers") or [] if t.get("seconds"))
    for src_step in ref["steps"]:
        for seconds in parser.find_durations(src_step):
            if in_text[seconds] > 0:
                in_text[seconds] -= 1
            elif on_timer[seconds] > 0:
                on_timer[seconds] -= 1
                result.hints.append(f"The step text lost the time {_fmt_seconds(seconds)} (only on a timer)")
            else:
                result.problems.append(f"Time missing: {_fmt_seconds(seconds)} in “{src_step[:60]}”")

    read_amounts = Counter(_step_amounts(" ".join(step.get("text") or "" for step in steps)))
    for step in steps:  # an amount shown from the list ("uses") counts as written
        for use in step.get("uses") or []:
            for item in items:
                if (item.get("name") or "").lower() == (use.get("name") or "").lower() and item.get("qty") is not None:
                    read_amounts[_base(float(item["qty"]), item.get("unit"))] += 1
    for src_step in ref["steps"]:
        for amount, (start, end) in zip(_step_amounts(src_step), _step_amount_spans(src_step)):
            if read_amounts[amount] > 0:
                read_amounts[amount] -= 1
            else:
                result.hints.append(f"The amount “{src_step[start:end]}” in a step is gone")
    return result


def _step_amounts(text: str) -> list[tuple[str | None, float]]:
    out = []
    for match in _STEP_AMOUNT.finditer(text):
        number = re.match(parser._NUM, match.group(0)).group(0)
        out.append(_base(parser._value(number), match.group("unit")))
    return out


def _step_amount_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in _STEP_AMOUNT.finditer(text)]


def retry_note(found: Review) -> str:
    """The extra instruction for the second reading."""
    lines = "\n".join(f"- {text}" for text in [*found.problems, *found.hints])
    return (
        "\n\nCHECKED AGAINST THE SOURCE\nYour previous answer differed from the source:\n"
        + lines
        + "\nRead the source again and return the whole recipe as JSON with these fixed. Every ingredient "
        "of the source with its amount, every time and amount the source's steps give kept in the step text, "
        "and nothing the source doesn't mention."
    )
