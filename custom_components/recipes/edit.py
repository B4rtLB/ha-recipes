"""Changing a recipe by hand: validation, typed ingredient lines, and keeping versions.

Pure Python like ``parser`` (no Home Assistant imports), so it is unit-tested on its own
(dev/test_parser.py).

The app sends ingredients it did not touch back as they were; only a changed or new one
comes as ``{"line": "200 g tofu, cubed", "was": <old item>}`` and is read by the parser.

Versions: ``recipe["versions"]`` can hold "original" (as read from the source, saved on the
first edit) and "mine" (your edited recipe, saved before reading again replaces it).
"""

from __future__ import annotations

import copy
import difflib
from typing import Any

from . import parser
from .const import TAG_GROUPS

# Changing one of these makes the recipe "edited" (your own tips do not).
CONTENT_KEYS = ("title", "servings", "total_min", "ingredient_groups", "steps", "source_notes")
SNAPSHOT_KEYS = (
    "title", "description", "servings", "servings_text", "prep_min", "cook_min", "total_min",
    "estimated", "tags", "ingredient_groups", "steps", "source_notes", "prep",
)

MAX_GROUPS = 40
MAX_ITEMS = 300
MAX_STEPS = 100
MAX_TIMERS = 20  # generous: whatever the AI read must be savable again
MAX_SECONDS = 14 * 24 * 3600


def _text(value: Any, limit: int, what: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{what} must be text")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{what} is too long")
    return value


def _number(value: Any, what: str) -> float | int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value < 1_000_000:
        raise ValueError(f"{what} must be a number")
    return int(value) if float(value).is_integer() else float(value)  # never rounded: untouched stays untouched


def _list(value: Any, limit: int, what: str) -> list:
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f"{what} must be a list of at most {limit}")
    return value


def _as_typed(part: str, line: str) -> str:
    """The parser lowercases a leading capital; keep the words as they were typed."""
    at = line.casefold().find(part.casefold())
    return line[at: at + len(part)] if at >= 0 and len(line) == len(line.casefold()) else part


def parse_line(line: str, was: dict[str, Any] | None = None) -> dict[str, Any]:
    """One typed ingredient line as an item.

    ``was`` is the item before the edit: when the amount is unchanged, the amount as the
    source wrote it ("1½ cups") is kept.
    """
    item = parser.parse_ingredient(line)
    item["name"] = _as_typed(item["name"], line)
    if isinstance(was, dict) and not item["original"] and was.get("original"):
        same = all((item.get(k) or None) == (was.get(k) or None) for k in ("qty", "qty_max", "unit"))
        if same:
            item["original"] = str(was["original"])[:100]
    return item


def clean_item(item: Any) -> dict[str, Any] | None:
    """One ingredient from the app; None when it is empty."""
    if not isinstance(item, dict):
        raise ValueError("Each ingredient must be an object")
    if "line" in item:
        line = _text(item["line"], 500, "An ingredient")
        return parse_line(line, item.get("was")) if line else None
    name = _text(item.get("name"), 500, "An ingredient")
    if not name:
        return None
    return {
        "qty": _number(item.get("qty"), "qty"),
        "qty_max": _number(item.get("qty_max"), "qty_max"),
        "unit": _text(item.get("unit"), 30, "unit") or None,
        "name": name,
        "note": _text(item.get("note"), 500, "note") or None,
        "original": _text(item.get("original"), 100, "original") or None,
    }


def clean_groups(value: Any) -> list[dict[str, Any]]:
    """Ingredient sections; empty lines and empty sections are dropped."""
    groups = []
    count = 0
    for group in _list(value, MAX_GROUPS, "ingredient_groups"):
        if not isinstance(group, dict):
            raise ValueError("Each section must be an object")
        items = [i for i in map(clean_item, _list(group.get("items") or [], MAX_ITEMS, "items")) if i]
        count += len(items)
        if items:
            groups.append({"name": _text(group.get("name"), 100, "A section name") or None, "items": items})
    if count > MAX_ITEMS:
        raise ValueError("Too many ingredients")
    return groups


def _timers(value: Any) -> list[dict[str, Any]]:
    timers = []
    for timer in _list(value, MAX_TIMERS, "timers"):
        seconds = _number(timer.get("seconds") if isinstance(timer, dict) else None, "seconds")
        if not seconds or seconds > MAX_SECONDS:
            raise ValueError("A timer is between 1 second and 14 days")
        label = timer.get("label")
        timers.append({"seconds": int(seconds), "label": label.strip()[:60] or None if isinstance(label, str) else None})
    return timers


def clean_uses(value: Any) -> list[dict[str, Any]]:
    """Which words in a step stand for which ingredient, so the app can show the amount.

    ``as`` is the wording in the step, ``group`` and ``name`` point at the ingredient.
    Anything that is not complete is dropped: without a link no amount is shown.
    """
    uses = []
    for use in value if isinstance(value, list) else []:
        if not isinstance(use, dict):
            continue
        words, name, group = use.get("as"), use.get("name"), use.get("group")
        if not (isinstance(words, str) and words.strip() and isinstance(name, str) and name.strip()):
            continue
        group = group.strip()[:100] if isinstance(group, str) and group.strip() else None
        uses.append({"as": words.strip()[:100], "group": group, "name": name.strip()[:500]})
    return uses[:30]


def clean_clip(value: Any) -> dict[str, float] | None:
    """The part of the video that shows a step ({"start", "end"} in seconds), or None."""
    if not isinstance(value, dict):
        return None
    start, end = value.get("start"), value.get("end")
    if any(isinstance(v, bool) or not isinstance(v, int | float) for v in (start, end)) or not 0 <= start < end < 1_000_000:
        return None
    return {"start": start, "end": end}


def own_clips(steps: list[dict[str, Any]], current: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The steps, with only clips this recipe already has: a step from another recipe is about another video."""
    known = [step["clip"] for step in current if step.get("clip")]
    return [{k: v for k, v in step.items() if k != "clip" or v in known} for step in steps]


def clean_steps(value: Any) -> list[dict[str, Any]]:
    """Steps. Without "timers" the timers come from the text.

    ``alt`` marks a step as another way of doing the step before it (5A / 5B).
    """
    steps: list[dict[str, Any]] = []
    for raw in _list(value, MAX_STEPS, "steps"):
        if not isinstance(raw, dict):
            raise ValueError("Each step must be an object")
        text = _text(raw.get("text"), 10000, "A step")
        if not text:
            continue
        given = raw.get("timers")
        step: dict[str, Any] = {"text": text, "timers": parser.find_timers(text, 2) if given is None else _timers(given)}
        if raw.get("manual_timers") and given is not None:
            step["manual_timers"] = True
        if tip := _text(raw.get("tip"), 1000, "A tip"):
            step["tip"] = tip
        if label := _text(raw.get("label"), 40, "A name"):
            step["label"] = label
        if raw.get("alt") and steps:
            step["alt"] = True
        if uses := clean_uses(raw.get("uses")):
            step["uses"] = uses
        if clip := clean_clip(raw.get("clip")):
            step["clip"] = clip
        steps.append(step)
    return steps


def clean_tags(value: Any) -> list[str]:
    """Tags for a recipe: known ones, at most one per group, in the order of the filter chips."""
    tags = _list(value, len(TAG_GROUPS), "tags")
    if not all(isinstance(t, str) for t in tags):
        raise ValueError("A tag is text")
    known = [t for values in TAG_GROUPS.values() for t in values]
    if unknown := [t for t in tags if t not in known]:
        raise ValueError(f"Unknown tag: {unknown[0]}")
    for group, values in TAG_GROUPS.items():
        if len({t for t in tags if t in values}) > 1:
            raise ValueError(f"Only one {group} tag")
    return [t for t in known if t in tags]


def clean_changes(body: dict[str, Any]) -> dict[str, Any]:
    """The editable recipe fields in a request body, validated. ValueError when one is not valid."""
    changes: dict[str, Any] = {}
    if "title" in body:
        changes["title"] = _text(body["title"], 200, "The title")
        if not changes["title"]:
            raise ValueError("A recipe needs a title")
    if "servings" in body:
        servings = _number(body["servings"], "servings")
        if servings is not None and not 0 < servings <= 99:
            raise ValueError("servings must be 1 to 99")
        changes["servings"] = servings
    if "total_min" in body:  # only the guided fixing changes it
        total = _number(body["total_min"], "total_min")
        if total is not None and not 0 < total <= MAX_SECONDS / 60:
            raise ValueError("total_min must be 1 minute to 14 days")
        changes["total_min"] = round(total) if total else None
    if "ingredient_groups" in body:
        changes["ingredient_groups"] = clean_groups(body["ingredient_groups"])
    if "steps" in body:
        changes["steps"] = clean_steps(body["steps"])
    for key in ("source_notes", "my_notes"):
        if key in body:
            changes[key] = _text(body[key], 20000, "Tips") or None
    return changes


# ------------------------------------------------------------------ versions


def snapshot(recipe: dict[str, Any]) -> dict[str, Any]:
    return {k: copy.deepcopy(recipe.get(k)) for k in SNAPSHOT_KEYS}


def mark_edit(recipe: dict[str, Any], changes: dict[str, Any], now: str, *, guided: bool = False) -> dict[str, Any]:
    """Add the version bookkeeping to an edit: the first real change keeps the original.

    ``guided``: made from "Check this", one problem at a time, so what the reading reported
    stays open until that problem itself is dealt with.
    """
    if "steps" in changes:
        changes = {**changes, "steps": own_clips(changes["steps"], recipe.get("steps") or [])}
    if all(k not in changes or (changes[k] or None) == (recipe.get(k) or None) for k in CONTENT_KEYS):
        return changes
    out = {**changes, "edited": now}
    if not guided and any(k in changes and changes[k] != recipe.get(k) for k in ("ingredient_groups", "steps")):
        out["source_check"] = []  # you have been through it: "Differs from the source" is about the read
        out["amount_check"] = []
        out["unheard"] = []
        if "steps" in changes and changes["steps"] != recipe.get("steps"):
            out["steps_check"] = False
    if "servings" in changes and changes["servings"] != recipe.get("servings"):
        out["servings_text"] = None  # "makes 12 cookies" no longer says what the amounts are for
    if (changes.get("total_min") or 0) > 30 and "Quick" in (recipe.get("tags") or []):
        out["tags"] = [t for t in changes.get("tags", recipe["tags"]) if t != "Quick"]  # Quick is 30 minutes at most
    if not recipe.get("edited"):
        out["versions"] = {**(recipe.get("versions") or {}), "original": snapshot(recipe)}
    return out


def carry_tips(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Move step tips to the matching new steps; returns the steps and the tips without a match."""
    new = copy.deepcopy(new)
    lost = []
    for step in old or []:
        if not (tip := step.get("tip")):
            continue
        scored = [
            (difflib.SequenceMatcher(None, step.get("text", "").casefold(), s.get("text", "").casefold()).ratio(), i)
            for i, s in enumerate(new) if s.get("tip") in (None, "", tip)
        ]
        score, index = max(scored, default=(0, 0))
        if score >= 0.6:
            new[index]["tip"] = tip
        else:
            lost.append(tip)
    return new, lost


def before_reread(recipe: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    """The fields of a new read, without losing anything you did yourself.

    An edited recipe is kept as "mine" and tips on steps move along (or, when no step
    matches, to "My tips"). The new read is the new original.
    """
    if not recipe.get("edited"):
        return fields
    steps, lost = carry_tips(recipe.get("steps") or [], fields.get("steps") or [])
    out = {**fields, "steps": steps, "edited": None, "versions": {"mine": snapshot(recipe)}}
    if lost:
        notes = recipe.get("my_notes") or ""
        out["my_notes"] = "\n".join(filter(None, [notes, *(t for t in lost if t not in notes)]))
    return out


def restorable(recipe: dict[str, Any]) -> str | None:
    """Which earlier version can be put back: "original", "mine" or None."""
    which = "original" if recipe.get("edited") else "mine"
    return which if (recipe.get("versions") or {}).get(which) else None


def restore(recipe: dict[str, Any], which: str, now: str) -> dict[str, Any]:
    """Put a saved version back and keep the current one, so it can be undone."""
    if which not in ("original", "mine") or which != restorable(recipe):
        raise ValueError("There is no such version to restore")
    saved = copy.deepcopy(recipe["versions"][which])
    other = "mine" if which == "original" else "original"
    out = {**saved, "versions": {**recipe["versions"], other: snapshot(recipe)}}
    out["edited"] = now if which == "mine" else None
    if which == "original":
        out["steps"], _ = carry_tips(recipe.get("steps") or [], out.get("steps") or [])
    return out
