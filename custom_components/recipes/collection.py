"""Your own collections: named groups of recipes.

Pure Python. The collections are a list of ``{"id", "name"}`` in the order they
were made; which ones a recipe is in is kept on the recipe (``collections`` =
list of ids), so a deleted recipe takes its memberships with it. A collection
never owns its recipes: removing one only removes the id from them.
"""

from __future__ import annotations

from collections.abc import Iterable
import secrets
from typing import Any

MAX_NAME = 40
MAX_COLLECTIONS = 50


def clean_name(value: Any, collections: list[dict[str, str]], own: str | None = None) -> str:
    """The name as it is stored; ValueError when it is empty, too long or taken."""
    if not isinstance(value, str):
        raise ValueError("Give the collection a name")
    name = " ".join(value.split())
    if not name:
        raise ValueError("Give the collection a name")
    if len(name) > MAX_NAME:
        raise ValueError(f"A name can have {MAX_NAME} characters at most")
    if any(c["id"] != own and c["name"].casefold() == name.casefold() for c in collections):
        raise ValueError(f"You already have a collection called {name}")
    return name


def find(collections: list[dict[str, str]], cid: str) -> dict[str, str]:
    """The collection with this id; KeyError when it is gone."""
    for item in collections:
        if item["id"] == cid:
            return item
    raise KeyError(cid)


def create(collections: list[dict[str, str]], name: Any) -> dict[str, str]:
    """Add a new, empty collection at the end."""
    if len(collections) >= MAX_COLLECTIONS:
        raise ValueError(f"You can have {MAX_COLLECTIONS} collections at most")
    item = {"id": "c-" + secrets.token_hex(4), "name": clean_name(name, collections)}
    collections.append(item)
    return item


def rename(collections: list[dict[str, str]], cid: str, name: Any) -> None:
    """Give a collection another name."""
    find(collections, cid)["name"] = clean_name(name, collections, own=cid)


def delete(collections: list[dict[str, str]], recipes: Iterable[dict[str, Any]], cid: str) -> None:
    """Remove a collection. Its recipes stay, they are only taken out of it."""
    collections.remove(find(collections, cid))
    for recipe in recipes:
        set_member(recipe, cid, False)


def set_member(recipe: dict[str, Any], cid: str, on: bool) -> None:
    """Put a recipe in a collection or take it out."""
    ids = [x for x in recipe.get("collections") or [] if x != cid]
    if on:
        ids.append(cid)
    if ids:
        recipe["collections"] = ids
    else:
        recipe.pop("collections", None)
