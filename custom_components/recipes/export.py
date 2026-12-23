"""What ``recipes.get`` returns of a recipe: the ingredients and steps as they are stored.

Pure Python (tested in dev/test_parser.py). Every field is named here, so a new field on a
recipe stays private until it is added on purpose. Amounts are not scaled, rounded or
converted, and everything returned is a copy: the caller can't change the store.
"""

from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
from datetime import datetime
from typing import Any

from . import check, pantry
from .week import week_until

_ITEM = ("qty", "qty_max", "unit", "name", "note", "original")
_STEP = ("text", "timers", "tip", "label", "alt", "uses")
_PREP = ("text", "uses")


def _stored(rows: list[dict[str, Any]] | None, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    """Copies of steps or prep lines with only these fields; one that isn't stored is left out."""
    return [{key: deepcopy(row[key]) for key in fields if key in row} for row in rows or []]


def recipe_data(
    recipe: dict[str, Any], staples: list[str], *, include_steps: bool = True, now: datetime | None = None
) -> dict[str, Any]:
    """One recipe for the response. Missing values are None, missing lists are empty."""
    out: dict[str, Any] = {
        "id": recipe["id"],
        "title": recipe.get("title"),
        "status": recipe.get("status"),
        "updated": recipe.get("updated"),
        "servings": recipe.get("servings"),
        "servings_text": recipe.get("servings_text"),
        "total_min": recipe.get("total_min"),
        "tags": list(recipe.get("tags") or []),
        "source_url": (recipe.get("source") or {}).get("url"),
        "week_until": week_until(recipe, now),
        "check": check.open_problems(recipe, staples),
        "ingredient_groups": [
            {
                "name": group.get("name"),
                "items": [
                    {**{key: item.get(key) for key in _ITEM}, "staple": pantry.staple_item(item, staples)}
                    for item in group.get("items") or []
                ],
            }
            for group in recipe.get("ingredient_groups") or []
        ],
    }
    if include_steps:
        out["steps"] = _stored(recipe.get("steps"), _STEP)
        out["prep"] = _stored(recipe.get("prep"), _PREP)
    return out


def by_ids(recipes: dict[str, dict[str, Any]], ids: Iterable[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """The recipes with these ids and the unknown ids, both in the order given, without doubles."""
    unique = list(dict.fromkeys(ids))
    return [recipes[rid] for rid in unique if rid in recipes], [rid for rid in unique if rid not in recipes]


def on_this_week(recipes: Iterable[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    """The recipes now on the This week list, the one that drops off first in front (as in the app)."""
    listed = [(until, recipe) for recipe in recipes if (until := week_until(recipe, now))]
    return [recipe for _, recipe in sorted(listed, key=lambda pair: pair[0])]
