"""Pantry staples: what you already have at home, so the shopping list starts with it unticked.

Pure Python (tested in dev/test_parser.py). Matching is strict on purpose: the whole
ingredient name has to be a staple, apart from words that don't change what you buy. So
"freshly ground black pepper" matches "black pepper", but "bell pepper", "peppers" and
"sesame oil" match nothing.
"""

from __future__ import annotations

import re
from typing import Any

DEFAULT_STAPLES = [
    "salt", "pepper", "black pepper", "white pepper", "peppercorns", "water", "hot water",
    "oil", "olive oil", "vegetable oil", "sunflower oil", "rapeseed oil", "canola oil",
    "neutral oil", "cooking oil", "frying oil",
    "zout", "peper", "zwarte peper", "witte peper", "olie", "olijfolie", "zonnebloemolie",
    "plantaardige olie", "neutrale olie", "arachideolie", "bakolie",
]
MAX_STAPLES = 200

# Words that say how, not what. No colours, "hot" or "fresh": a hot or fresh pepper is a chili.
_QUALIFIERS = frozenset(
    "fine finely coarse coarsely flaky flaked freshly ground cracked sea kosher table rock "
    "himalayan iodized extra virgin extra-virgin good quality some a of pinch dash drizzle splash "
    "cold warm lukewarm boiling tap "
    "versgemalen vers gemalen fijn fijne grof grove beetje snuf snufje scheut scheutje van een "
    "koud koude lauw lauwe warm warme kokend kokende milde extra".split()
)
_PURPOSE = re.compile(
    r"\b(?:to taste|as needed|if needed|for (?:frying|cooking|greasing|drizzling|serving|the pan)|"
    r"naar smaak|om te bakken|om in te bakken|voor het bakken|optional|optioneel)\b"
)
_SPLIT = re.compile(r"\s*(?:&|\+|/|\band\b|\bor\b|\ben\b|\bof\b(?=\s+(?:peper|zout|olie|olijfolie|boter)\b))\s*")


def _plain(text: str) -> str:
    text = re.sub(r"\([^)]*\)", " ", str(text or "").lower()).split(",")[0]
    return " ".join(_PURPOSE.sub(" ", text).split()).strip(" .-:*")


def _bare(text: str) -> str:
    return " ".join(w for w in text.split() if w not in _QUALIFIERS)


def clean_list(value: Any) -> list[str]:
    """A typed staples list: lower case, no empty lines or doubles. ValueError when it is not one."""
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValueError("staples must be a list of words")
    out: list[str] = []
    for item in value:
        item = " ".join(item.lower().split())[:60]
        if item and item not in out:
            out.append(item)
    if len(out) > MAX_STAPLES:
        raise ValueError("Too many staples")
    return out


def is_staple(name: str, staples: list[str]) -> bool:
    """True when everything in this ingredient name is in the pantry ("salt and pepper": both)."""
    plain = _plain(name)
    if not plain:
        return False
    known = {_plain(s) for s in staples} - {""}

    def one(part: str) -> bool:
        return part in known or _bare(part) in known

    return one(plain) or all(one(p) for p in _SPLIT.split(plain))


def staple_item(item: dict[str, Any], staples: list[str]) -> bool:
    """Like is_staple, for an ingredient: "1 pepper" (a count, no unit) is the vegetable."""
    name = item.get("name") or ""
    if item.get("qty") is not None and not item.get("unit") and _bare(_plain(name)) in ("pepper", "peper"):
        return False
    return is_staple(name, staples)


def staple_names(recipe: dict[str, Any], staples: list[str]) -> list[str]:
    """The ingredient names of this recipe that are in the pantry."""
    return sorted({
        item["name"]
        for group in recipe.get("ingredient_groups") or []
        for item in group.get("items") or []
        if item.get("name") and staple_item(item, staples)
    })
