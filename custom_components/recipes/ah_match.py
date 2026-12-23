"""Ingredients to Albert Heijn products: saved matches, what the AI is asked, how many packs.

Pure Python (tested in dev/test_parser.py); ah.py downloads, stores and calls the AI. The AI only
gives search words and picks from a shortlist found here; it never sees a pack count. A choice you
made always wins and the AI never overwrites it.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from . import amounts, parser
from .ah_products import Index, parse_size

YOU, AI = "you", "ai"
# why an ingredient has no product
NOT_AT_AH, NONE, CHOOSE = "not_at_ah", "none", "choose"
MAX_WORDS = 3


class RecipeChanged(ValueError):
    """The app's positions are from another version of the recipe."""

    def __init__(self) -> None:
        super().__init__("The recipe was changed in the meantime. Open it again.")


# ------------------------------------------------------------------ the ingredient's name as a key

# How it is cut or how big it is does not change which product you buy. "fresh", "dried",
# "ground" and "smoked" do.
_KEY_IGNORE = frozenset(
    "a an the of large medium small big finely roughly coarsely thinly freshly chopped sliced diced minced cubed "
    "crushed peeled halved quartered een de het van grote groot middelgrote kleine klein fijngehakte fijngehakt "
    "fijngesneden gesneden gesnipperde gesnipperd geperste geperst gehakte in blokjes ringen stukjes plakjes".split()
)


def key_of(name: Any) -> str:
    """The name a match is saved under: "Large Onions, chopped" and "onion" are the same."""
    words = re.findall(r"[^\W_]+", re.sub(r"['’`]", "", str(name or "").lower()))
    kept = [w for w in words if w not in _KEY_IGNORE] or words
    return " ".join(_singular(w) for w in kept)[:80]


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("oes"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is", "aas", "ijs")):
        return word[:-1]
    return word


# ------------------------------------------------------------------ the chosen lines of a recipe

_PER_PORTION = re.compile(
    r"\bper\s+(?:bowl|kom(?:metje)?|person|persoon|portion|portie|serving|plate|bord)\b", re.IGNORECASE
)


def lines(recipe: dict[str, Any], wanted: Any, servings: Any, updated: Any) -> list[dict[str, Any]]:
    """The ticked ingredients with their amount for the chosen servings.

    ``wanted`` is [{"i": place in the whole list, "name"}] of the recipe as it was at ``updated``;
    RecipeChanged when that is not the recipe we have, ValueError for a bad request. Amounts "per bowl" (the group's name or the
    ingredient's note) count once per serving, instead of the normal
    servings factor.
    """
    flat = [(g.get("name"), item) for g in recipe.get("ingredient_groups") or [] for item in g.get("items") or []]
    if not isinstance(wanted, list) or not wanted or len(wanted) > 200:
        raise ValueError("Send the ingredients")
    if not isinstance(updated, str) or not all(
        isinstance(w, dict) and type(w.get("i")) is int and isinstance(w.get("name"), str) for w in wanted
    ):
        raise ValueError("Send the recipe's updated, and i and name per ingredient")
    if updated != recipe.get("updated"):
        raise RecipeChanged
    base = recipe.get("servings") or None
    chosen = servings if isinstance(servings, (int, float)) and not isinstance(servings, bool) and 0 < servings <= 999 else base
    out = []
    for want in wanted:
        i = want["i"]
        if not 0 <= i < len(flat):
            raise ValueError("No such ingredient")
        if flat[i][1].get("name") != want["name"]:
            raise RecipeChanged
        group, item = flat[i]
        per_portion = any(_PER_PORTION.search(text or "") for text in (group, item.get("note")))
        factor = (chosen or 1) if per_portion else (chosen / base if base else 1)
        qty = item.get("qty_max") or item.get("qty") or None
        out.append({
            "i": i, "key": key_of(item.get("name")), "name": item["name"], "note": item.get("note"), "group": group,
            "original": item.get("original"), "unit": item.get("unit"), "qty": qty * factor if qty else None,
            "per_portion": chosen if per_portion and base else None,
            "warn": _contradiction(item) or ("Amount is per portion, and the recipe has no servings" if per_portion and not base else None),
        })
    if len({line["i"] for line in out}) != len(out):
        raise ValueError("An ingredient was sent twice")
    return out


def _contradiction(item: dict[str, Any]) -> str | None:
    """The stored amount against the one the source wrote, when they clearly disagree."""
    qty, original = item.get("qty"), item.get("original")
    if not qty or not original:
        return None
    read = parser.parse_ingredient(f"{original} {item.get('name') or ''}")
    if not read.get("qty"):
        return None
    a_kind, a = amounts._measure(float(qty), amounts._canon(item.get("unit")))  # noqa: SLF001 (same package)
    b_kind, b = amounts._measure(float(read["qty"]), amounts._canon(read.get("unit")))  # noqa: SLF001
    ratio = a / b if b else 0
    kinds = {a_kind, b_kind}
    if a_kind == b_kind or kinds == {"spoon", "volume"}:
        wrong = not 0.75 <= ratio <= 1.34
    elif "mass" in kinds and kinds <= {"mass", "spoon", "volume"}:
        wrong = not 0.08 <= (ratio if a_kind == "mass" else 1 / ratio) <= 1.8  # grams per ml: leaves to syrup
    else:
        return None  # a can against a weight: nothing to compare
    return f"The recipe has {_amount(qty, item.get('unit'))}, its source {original}" if wrong else None


def _amount(qty: float | None, unit: str | None) -> str:
    if qty is None:
        return ""
    many = {"leaf": "leaves", "bunch": "bunches", "pinch": "pinches", "dash": "dashes"}
    if unit and qty > 1 and parser._UNIT_DEFS.get(unit, ("",))[0] == "count":  # noqa: SLF001
        unit = many.get(unit, unit + "s")
    return f"{parser._fmt(round(qty, 2))} {unit or ''}".strip()  # noqa: SLF001


# ------------------------------------------------------------------ saved matches

# {key: {"product": id or None (not at AH), "by": "you" | "ai", "sure": bool, "words": [...]}}


def saved(matches: dict[str, dict[str, Any]], key: str, index: Index) -> dict[str, Any] | None:
    """The saved match, unless its product is no longer in the list."""
    match = matches.get(key)
    if match is None or (match["product"] is not None and index.get(match["product"]) is None):
        return None
    return match


def remember(matches: dict[str, dict[str, Any]], key: str, product: int | None, by: str,
             sure: bool = True, words: list[str] | None = None) -> bool:
    """Save a match. The AI never replaces your choice, also not one whose product is gone."""
    old = matches.get(key)
    if not key or (by == AI and (product is None or (old and old["by"] == YOU))):
        return False
    matches[key] = {"product": product, "by": by, "sure": bool(sure), "words": words or (old or {}).get("words") or []}
    return True


# ------------------------------------------------------------------ the two questions for the AI

WORDS_PROMPT = """You prepare a search in the product list of the Dutch supermarket Albert Heijn (AH).
For every numbered ingredient give 1 to {max_words} Dutch search words: what the product is called on the shelf in the Netherlands, the best one first.
- Each is one product name of one to three words, lower case: "kipdijfilet", "rode ui", "kokosmelk", "rode paprika". No amounts, no brands.
- The ingredient itself, not a dish, sauce or snack made with it.
- Use the note, amount and group to tell what is meant: 1 tsp coriander is ground ("ketoembar"), a bunch is fresh ("koriander").
- A second or third entry is another name for the same thing ("lente-ui" for "bosui") or, if AH probably doesn't sell it, the nearest substitute.
- Nothing you would buy (water, ice): an empty list.
Answer with only compact JSON on one line, no explanation: {{"1":["kipdijfilet"],"2":["bosui","lente-ui"]}}

INGREDIENTS (number | name | note | amount | group):
{rows}"""

PICK_PROMPT = """Choose the product to buy at the Dutch supermarket Albert Heijn for each numbered ingredient of a recipe.
Under every ingredient are the only products you may choose from: ID | name | pack size | price in euro.
- The plain product goes before a flavoured, seasoned or prepared one. A product that only contains the ingredient (garlic sauce for garlic, soup, crisps, ready meals, tea) is wrong.
- Then a sensible pack size for the amount needed, then the lower price.
- No fitting product: null. Never invent an ID.
- After the ID: 1 if you are sure it is this ingredient, 0 if it is a substitute (parsley for Thai basil), another form (dried for fresh), or you doubt it.
Answer with only compact JSON on one line, no names, no explanation: {{"1":[123456,1],"2":null,"3":[98765,0]}}

{rows}"""


def _describe(line: dict[str, Any]) -> list[str]:
    """Name, note, amount and group, each on one line and not endless."""
    amount = _amount(line["qty"], line["unit"])
    if line["original"]:
        amount = f"{amount} ({line['original']})" if amount else line["original"]
    return [" ".join(str(x or "").replace("|", "/").split())[:120] for x in (line["name"], line["note"], amount, line["group"])]


def words_prompt(asked: list[dict[str, Any]]) -> str:
    """The first question: Dutch search words for these ingredients."""
    rows = "\n".join(" | ".join([str(n), *_describe(line)]) for n, line in enumerate(asked, 1))
    return WORDS_PROMPT.format(max_words=MAX_WORDS, rows=rows)


def pick_prompt(asked: list[dict[str, Any]], shortlists: list[list[int]], index: Index) -> str:
    """The second question: one product from each ingredient's own shortlist."""
    rows = []
    for n, (line, shortlist) in enumerate(zip(asked, shortlists, strict=True), 1):
        rows.append(f"{n}. " + " | ".join(x for x in _describe(line) if x))
        for pid in shortlist:
            _, name, size, price = index.get(pid)
            rows.append(f"{pid} | {name} | {size} | {'' if price is None else price}")
    return PICK_PROMPT.format(rows="\n".join(rows))


def read_words(answer: dict[str, Any], count: int) -> list[list[str] | None]:
    """Search words per ingredient; None where the answer has nothing usable."""
    out: list[list[str] | None] = []
    for n in range(1, count + 1):
        value = answer.get(str(n))
        if isinstance(value, str):
            value = [value]
        out.append([" ".join(w.split())[:60] for w in value if isinstance(w, str) and w.strip()][:MAX_WORDS]
                   if isinstance(value, list) else None)
    return out


def read_picks(answer: dict[str, Any], shortlists: list[list[int]]) -> list[tuple[int, bool] | None]:
    """(product, sure) per ingredient; an ID that is not in that ingredient's shortlist is refused."""
    out: list[tuple[int, bool] | None] = []
    for n, shortlist in enumerate(shortlists, 1):
        value = answer.get(str(n))
        pid, sure = (value[0], value[1] if len(value) > 1 else 0) if isinstance(value, list) and value else (value, 0)
        if isinstance(pid, str) and pid.isdecimal():
            pid = int(pid)
        good = isinstance(pid, int) and not isinstance(pid, bool) and pid in shortlist
        out.append((pid, sure in (1, True)) if good else None)
    return out


def parse_answer(text: str) -> dict[str, Any]:
    """The JSON object in the AI's answer; ValueError when there is none."""
    start, end = text.find("{"), text.rfind("}")
    data = json.loads(text[start:end + 1]) if 0 <= start < end else None
    if not isinstance(data, dict):
        raise ValueError("The AI did not answer with JSON")
    return data


# ------------------------------------------------------------------ how many packs

_COUNTED = {"", "piece", "head", "bunch"}
_CONTAINERS = {"can", "jar", "package", "bag"}
_TINY = {"pinch", "dash", "drop"}
_TO_TASTE = re.compile(r"\b(?:to taste|naar smaak|pinch|snuf\w*)\b", re.IGNORECASE)
_KIND = {"mass": "g", "volume": "ml"}


def _need(line: dict[str, Any]) -> tuple[str, float]:
    """("g" | "ml" | "count" | "pack" | "spoon" (in ml) | "none" | "other", amount)."""
    qty, unit = line["qty"], amounts._canon(line["unit"])  # noqa: SLF001
    if unit in _TINY or (qty is None and _TO_TASTE.search(f"{line['note'] or ''} {line['name']}")):
        return "spoon", 0
    if qty is None:
        return "none", 0
    if unit in _COUNTED:
        return "count", qty
    if unit in _CONTAINERS:
        return "pack", qty
    kind, value = amounts._measure(qty, unit)  # noqa: SLF001
    return (_KIND.get(kind) or ("spoon" if kind == "spoon" else "other")), value


def packs(used: list[dict[str, Any]], size_text: str) -> tuple[int, list[str]]:
    """Whole packs of one product for all lines that use it, and why the number needs a look.

    Lines are added up before rounding. Only a weight against a weight, a volume against a volume
    and a count against a count can be worked out; anything else is one pack.
    """
    size = parse_size(size_text)
    share, spoons, why = 0.0, 0.0, []
    for line in used:
        kind, amount = _need(line)
        text = _amount(line["qty"], line["unit"])
        if line["warn"]:
            why.append(line["warn"])
        if kind == "none":
            why.append(f"No amount for {line['name']}")
        elif kind == "pack":
            share += amount / (size["packs"] if size else 1)
            why.append(f"{text} counted as packs")
        elif size is None:
            continue
        elif kind == size["kind"]:
            share += amount / size["amount"]
        elif kind == "spoon" and size["kind"] != "count":
            spoons += amount / size["amount"]  # a ml of anything in a jar is about a gram
        else:
            why.append(f"{text} can't be compared with {size_text}")
    count = max(1, math.ceil(round(share, 4)))
    if size is None:
        why.append("Pack size unknown")
    elif size["loose"]:
        why.append(f"Sold loose ({size_text})")
    if spoons > 0.5 and not share:
        why.append("May need more than one pack")
    elif share and share + spoons > count:
        why.append("The spoons on top may need another pack")
    if count > 1 and 0 < share - (count - 1) <= 0.1:
        why.append(f"Just over {count - 1} pack{'s' if count > 2 else ''}")
    return count, list(dict.fromkeys(why))


def plan(chosen: list[dict[str, Any]], picks: dict[int, dict[str, Any]], index: Index) -> dict[str, Any]:
    """The second screen: products with their packs and lines, and the ingredients without one.

    ``picks`` is {line's i: {"product", "sure", "by", "why"}}.
    """
    by_product: dict[int, list[dict[str, Any]]] = {}
    missing = []
    for line in chosen:
        pick = picks.get(line["i"]) or {}
        if index.get(pick.get("product")) is None:
            missing.append({"i": line["i"], "why": pick.get("why") or NONE})
        else:
            by_product.setdefault(pick["product"], []).append(line)
    products = []
    for pid, used in by_product.items():
        _, name, size, price = index.get(pid)
        count, why = packs(used, size)
        products.append({
            "id": pid, "name": name, "size": size, "price": price, "packs": count, "lines": [x["i"] for x in used],
            "unsure": any(not picks[x["i"]].get("sure") for x in used), "check": why,
        })
    return {"products": products, "missing": missing}
