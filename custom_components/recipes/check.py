"""The "Check this" flag: a recipe that was probably read incompletely.

Pure Python (tested in dev/test_parser.py). Nothing is stored for the flag itself, it is
worked out when the recipe is shown, so it covers old recipes too. "It's fine" stores the keys
of what was flagged then (``recipe["check_ok"]``); those never come back, a new problem does.
``crosscheck.py`` holds the steps against the ingredient list and against themselves.
``suggest.py`` works out what each problem could be instead, for the guided fixing.
``recipe["source_check"]`` is what the reading of a JSON-LD page still had different from
the page after a second try (faithful.py); it shows as "Differs from the source".
``recipe["amount_check"]`` is where the parser read an ingredient line differently from the AI
and its amount was used instead (amounts.py); it shows as "Amount read again".
``recipe["steps_check"]`` is set when a video post never said how to cook it (method.py).
``recipe["unheard"]`` is the parts of a video the speech-to-text gave no text for (pipeline._listen).
"""

from __future__ import annotations

import re
from typing import Any

from . import crosscheck, pantry

# Things nobody writes an amount for, on top of the pantry staples.
_NO_AMOUNT = [
    "ice", "ice cubes", "crushed ice", "cooking spray", "oil spray", "baking spray",
    "ijs", "ijsblokjes", "bakspray",
]
# In the name, the note or the section name: an amount is not expected.
_EXCUSE = re.compile(
    r"\b(?:to taste|as needed|if needed|as desired|as required|optional|"
    r"for (?:serving|garnish\w*|frying|cooking|greasing|dusting|brushing|drizzling|sprinkling|decoration|topping|the pan)|"
    r"to (?:serve|garnish|decorate|finish|sprinkle|top)|garnish\w*|toppings?|serving|"
    r"naar (?:smaak|wens|keuze|behoefte)|optioneel|eventueel|voor (?:erbij|garnering|de garnering|het bakken|serveren)|"
    r"ter (?:garnering|versiering|decoratie)|om (?:te (?:bakken|serveren|garneren|invetten|bestuiven)|in te bakken)|"
    r"garnering|serveren)\b",
    re.IGNORECASE,
)
# An amount that is in the words instead: "juice of 1 lemon", "a handful of spinach".
_IN_WORDS = re.compile(
    r"\d|[½⅓⅔¼¾⅛]|\b(?:half|one|two|three|a few|a little|a bit|some|handfuls?|pinch|splash|drizzle|dash|knob|"
    r"beetje|snuf\w*|scheut\w*|handje\w*|handvol|paar|halve|klontje)\b",
    re.IGNORECASE,
)


MAX_OK = 500  # problems remembered as fine


def _missing_amounts(recipe: dict[str, Any], staples: list[str]) -> list[dict[str, Any]]:
    known = [*pantry.DEFAULT_STAPLES, *staples, *_NO_AMOUNT]
    out = []
    for g, group in enumerate(recipe.get("ingredient_groups") or []):
        if _EXCUSE.search(group.get("name") or ""):
            continue
        for i, item in enumerate(group.get("items") or []):
            name = item.get("name") or ""
            if item.get("qty") is not None or item.get("unit") or item.get("original"):
                continue
            words = f"{name} {item.get('note') or ''}"
            if _EXCUSE.search(words) or _IN_WORDS.search(words) or pantry.is_staple(name, known):
                continue
            out.append({"key": f"amount:{name.lower()}", "kind": "amount", "name": name, "text": name, "group": g, "item": i})
    return out


# The cross-check of each recipe, until its content or the staples change: the library asks for all of them at once.
_FOUND: dict[str, tuple[int, list[dict[str, Any]]]] = {}


def _crosscheck(recipe: dict[str, Any], staples: list[str]) -> list[dict[str, Any]]:
    rid = recipe.get("id")
    if not rid:
        return crosscheck.findings(recipe, staples, _EXCUSE)
    content = hash(repr([staples, *(recipe.get(k) for k in ("title", "servings", "total_min", "ingredient_groups", "steps", "prep"))]))
    if (_FOUND.get(rid) or (None,))[0] != content:
        if len(_FOUND) > 5000:
            _FOUND.clear()  # deleted recipes stay in it: start again now and then
        _FOUND[rid] = (content, crosscheck.findings(recipe, staples, _EXCUSE))
    return _FOUND[rid][1]


def issues(recipe: dict[str, Any], staples: list[str]) -> list[dict[str, Any]]:
    """What looks wrong with a ready recipe: {"key", "kind", "text", and where it is}. The key is what "It's fine" remembers."""
    if recipe.get("status") != "ready":
        return []
    out: list[dict[str, Any]] = []

    def add(key: str, kind: str, text: str) -> None:
        out.append({"key": key, "kind": kind, "text": text})

    if not any(g.get("items") for g in recipe.get("ingredient_groups") or []):
        add("ingredients", "ingredients", "No ingredients")
    out += _missing_amounts(recipe, staples)
    if not recipe.get("steps"):
        add("steps", "steps", "No steps")
    elif recipe.get("steps_check"):
        add("steps_made_up", "steps_made_up", "The post doesn't say how to cook it: the AI wrote these steps itself")
    unheard = ", ".join(str(part) for part in recipe.get("unheard") or [] if part)
    if unheard:
        add(f"unheard:{unheard.replace(', ', ',')}", "unheard", f"No speech heard at {unheard} in the video: something may be missing")
    if not recipe.get("servings") and not recipe.get("servings_text"):
        add("servings", "servings", "No number of servings")
    for text in recipe.get("source_check") or []:
        if text:
            add(f"source:{str(text).lower()}", "source", str(text))
    for text in recipe.get("amount_check") or []:
        if text:
            add(f"reread:{str(text).lower()}", "reread", str(text))
    return out + _crosscheck(recipe, staples)


def open_issues(recipe: dict[str, Any], staples: list[str]) -> list[dict[str, Any]]:
    """The issues that were not marked as fine."""
    seen = set(recipe.get("check_ok") or [])
    return [issue for issue in issues(recipe, staples) if issue["key"] not in seen]


# Kinds that share one line: (start, start when there are several, between, how many are named).
_TOGETHER = {
    "amount": ("No amount for ", None, ", ", 4),
    "unused": ("No step uses ", None, ", ", 4),
    "source": ("Differs from the source: ", None, "; ", 3),
    "reread": ("Amount read again from the source line: ", "Amounts read again from the source line: ", "; ", 3),
}


def open_problems(recipe: dict[str, Any], staples: list[str]) -> list[str]:
    """The lines to show; empty when there is nothing new since "It's fine"."""
    found = open_issues(recipe, staples)
    lines = []
    done = set()
    for issue in found:
        kind = issue["kind"]
        if kind not in _TOGETHER:
            lines.append(issue["text"])
        elif kind not in done:
            done.add(kind)
            one, several, between, most = _TOGETHER[kind]
            texts = [i["name"] if kind == "unused" else i["text"] for i in found if i["kind"] == kind]
            lines.append(((several or one) if len(texts) > 1 else one) + between.join(texts[:most])
                         + (f" and {len(texts) - most} more" if len(texts) > most else ""))
    return lines


def to_fix(recipe: dict[str, Any], staples: list[str]) -> list[dict[str, Any]]:
    """The open issues as the guided fixing shows them, one after the other, each with "keys".

    Ingredients no step uses go together: they are nearly always one missing piece of the steps.
    """
    out: list[dict[str, Any]] = []
    unused = None
    for issue in open_issues(recipe, staples):
        if issue["kind"] == "unused" and unused:
            unused["keys"].append(issue["key"])
            unused["names"].append(issue["name"])
            continue
        entry = {**issue, "keys": [issue["key"]]}
        if issue["kind"] == "unused":
            unused = entry
            entry["names"] = [issue["name"]]
        out.append(entry)
    return out


def dismiss(recipe: dict[str, Any], staples: list[str], keys: list[str] | None = None) -> None:
    """Remember that these problems (without ``keys``: everything flagged now) are fine."""
    if keys is None:
        recipe["check_ok"] = [issue["key"] for issue in issues(recipe, staples)]
    else:
        recipe["check_ok"] = list(dict.fromkeys([*(recipe.get("check_ok") or []), *keys]))[-MAX_OK:]


def clean_keys(value: Any) -> list[str]:
    """The keys in a request. ValueError when it is not a list of texts."""
    if not isinstance(value, list) or len(value) > MAX_OK or not all(isinstance(k, str) and 0 < len(k) <= 1000 for k in value):
        raise ValueError("check_ok must be true, or a list of problems")
    return value
