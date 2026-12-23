"""The AI's amounts held against the parser: the AI picks the lines, the parser reads the numbers.

Pure Python (tested in dev/test_parser.py). The classic prompt asks for each ingredient's line
exactly as the source writes it ("source_line"). ``check`` reads that line again with
``parser.parse_ingredient`` and compares it with the AI's qty and unit:

- the same amount: nothing changes;
- spoons the AI turned into ml or grams with a sensible weight (the prompt says to keep tsp and
  tbsp): the parser's spoons replace them, quietly;
- a different number, a different unit the line names, spoons turned into an impossible weight,
  or an amount the AI dropped: the parser's amount replaces the AI's and the item shows in
  "Check this" (``recipe["amount_check"]``);
- the line has no amount at all while the AI gave one: the AI's amount stays and shows in
  "Check this";
- what the parser can't settle (no number it can read, a unit only one of them sees, two
  amounts in one line): the AI's reading stays.

Every difference also goes in the household log (``store.amount_log``, service
``recipes.amount_log``). The log is for reviewing by hand, so the parser can learn new rules
with tests; it is never learned from automatically, because the AI makes mistakes too.
"""

from __future__ import annotations

import re
from typing import Any

from . import parser

# kinds of log entry; the ones in FLAGGED show in "Check this"
FIXED = "fixed"            # the parser's amount replaced the AI's
NOT_IN_LINE = "not_in_line"  # the AI has an amount, the source line has none
SPOONS = "spoons"          # spoons the AI converted, put back (quiet)
UNIT = "unit"              # only the unit differs in a way the parser can't settle (AI kept)
UNREAD = "unread"          # the parser could not read the line's amount (AI kept)
COMPLEX = "complex"        # more than one amount in the line and they disagree (AI kept)
FLAGGED = (FIXED, NOT_IN_LINE)

_SPOON_ML = {"tsp": 5.0, "tbsp": 15.0}
# Weights per ml that a spoon of something can have (salt about 1.2, dried herbs 0.4).
_DENSITY = (0.35, 1.4)
_CLOSE = 0.06  # 6 %: rounding of conversions
# An amount in words the parser has no number for: the line is not "without an amount".
_IN_WORDS = re.compile(
    r"\b(?:a|an|one|half|some|few|little|bit|handfuls?|pinch|splash|drizzle|dash|knob|"
    r"een|halve?|beetje|snuf\w*|scheut\w*|handje\w*|handvol|paar|klontje|wat)\b",
    re.IGNORECASE,
)
_LEAD = re.compile(r"^[^\w½⅓⅔¼¾⅛⅜⅝⅞]+")
_NUMBER = re.compile(r"\d|[½⅓⅔¼¾⅛⅜⅝⅞]")
_SECOND_AMOUNT = re.compile(
    r"(?:\+|\bplus\b|\ben\b|\band\b|\bx\b|×)\s*(?:\d|[½⅓⅔¼¾⅛])", re.IGNORECASE
)


def _canon(unit: Any) -> str:
    """The parser's own name for a unit word ("el" -> "tbsp"), "" for none, else the word."""
    word = re.sub(r"\s+", " ", str(unit or "").strip().lower().rstrip("."))
    return parser._UNIT_LOOKUP.get(word, word)  # noqa: SLF001 (same package)


def _measure(qty: float, unit: str) -> tuple[str, float]:
    """(kind, value): mass in g, volume in ml, spoons in ml, else a count of that unit."""
    if unit in _SPOON_ML:
        return "spoon", qty * _SPOON_ML[unit]
    kind, factor, _ = parser._UNIT_DEFS.get(unit, ("count", 1, ()))  # noqa: SLF001
    if kind in ("mass", "volume"):
        return kind, qty * factor
    return f"count:{unit}", qty


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= _CLOSE * max(abs(a), abs(b)) + 1e-9


def _fmt(qty: Any, qty_max: Any, unit: Any) -> str:
    if qty is None:
        return "no amount"
    number = parser._fmt(qty) + (f"-{parser._fmt(qty_max)}" if qty_max else "")  # noqa: SLF001
    return f"{number} {unit}".strip() if unit else number


def _names_unit(line: str, unit: str) -> bool:
    """Does the line itself say this unit (in any of its words)?"""
    if not unit:
        return False
    words = parser._UNIT_DEFS.get(unit, (None, None, (unit,)))[2]  # noqa: SLF001
    return any(re.search(rf"\b{re.escape(w)}\b", line, re.IGNORECASE) for w in words)


def compare(item: dict[str, Any], line: str) -> tuple[str | None, dict[str, Any] | None]:
    """(kind of difference or None, the parser's reading of the line)."""
    read = parser.parse_ingredient(line)
    ai_qty = item.get("qty") or None  # 0 is not an amount
    p_qty = read.get("qty")
    if read.get("qty_max") is not None and p_qty is not None and read["qty_max"] <= p_qty:
        p_qty = None  # "1-1/2" read as a range from 1 to 1/2: not to be trusted
    if p_qty is None:
        if ai_qty is None or (read.get("unit") and _canon(item.get("unit")) == read["unit"]):
            return None, read  # "Handje basilicum" as 1 handful
        if _NUMBER.search(line) or _IN_WORDS.search(line):
            return UNREAD, read
        return NOT_IN_LINE, read
    if ai_qty is None:
        return FIXED, read  # the AI dropped an amount the line has ("een snuf MSG")
    ai_unit, p_unit = _canon(item.get("unit")), _canon(read.get("unit"))
    a_kind, a_val = _measure(float(ai_qty), ai_unit)
    p_kind, p_val = _measure(float(p_qty), p_unit)
    several = bool(_SECOND_AMOUNT.search(line))
    if a_kind == p_kind:
        if _close(a_val, p_val):
            return None, read
        return (COMPLEX if several else FIXED), read
    if p_kind == "spoon" and a_kind in ("mass", "volume"):
        ratio = a_val / p_val if p_val else 0
        plausible = _close(a_val, p_val) if a_kind == "volume" else _DENSITY[0] <= ratio <= _DENSITY[1]
        if several:
            return (None if plausible else COMPLEX), read
        return (SPOONS if plausible else FIXED), read
    if {a_kind, p_kind} == {"mass", "volume"}:
        # cups of something: the AI may know its weight better than the parser's table
        ratio = (a_val / p_val) if a_kind == "mass" else (p_val / a_val)
        return (None if _DENSITY[0] <= ratio <= 1.5 else UNIT), read
    if a_kind.startswith("count:") and p_kind.startswith("count:"):
        if p_unit and _names_unit(line, p_unit) and not _names_unit(line, ai_unit):
            # "2 stengels bosui" read as 2 bunches: the line names its unit
            return (FIXED if not several else COMPLEX), read
        if not p_unit and _names_unit(line, ai_unit):
            return None, read  # "3 garlic cloves": the parser left "cloves" in the name
        return UNIT, read  # "2 x 15-oz cans", "2 stuks" as 2 bunches
    return UNIT, read  # a count against a weight: "1 stick butter" as 113 g, "2 cans" as 800 g


def check(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hold every item with a "source_line" against the parser; fix what is clearly wrong.

    Changes the items in place and takes "source_line" off them. Returns the differences.
    """
    found = []
    for group in groups:
        for item in group.get("items") or []:
            # captions start lines with emoji and bullets: "🧄 3 teentjes knoflook"
            line = _LEAD.sub("", parser.plain_fractions(str(item.pop("source_line", None) or ""))).strip()
            if not line:
                continue
            kind, read = compare(item, line)
            if kind is None or read is None:
                continue
            was = _fmt(item.get("qty") or None, item.get("qty_max"), item.get("unit"))
            if kind in (FIXED, SPOONS):
                item.update(qty=read["qty"], qty_max=read.get("qty_max"), unit=read.get("unit"),
                            original=read.get("original"))
            found.append({
                "kind": kind,
                "group": group.get("name"),
                "name": item.get("name"),
                "line": line[:200],
                "ai": was,
                "parser": _fmt(read.get("qty"), read.get("qty_max"), read.get("unit")),
            })
    return found


def flags(found: list[dict[str, Any]]) -> list[str]:
    """The "Check this" lines for a recipe."""
    out = []
    for entry in found:
        if entry["kind"] == FIXED:
            out.append(f"{entry['name']}: {entry['parser']} (AI read {entry['ai']})")
        elif entry["kind"] == NOT_IN_LINE:
            out.append(f"{entry['name']}: {entry['ai']} is not in “{entry['line'][:60]}”")
    return out
