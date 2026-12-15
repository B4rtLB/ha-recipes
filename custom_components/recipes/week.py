"""The "This week" list: each recipe stays on it for 7 days, then drops off by itself.

Pure Python. A recipe on the list has ``week_added``; nothing has to run for it
to drop off, the age is checked whenever the list is read.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

WEEK = timedelta(days=7)


def week_until(recipe: dict[str, Any], now: datetime | None = None) -> str | None:
    """When the recipe drops off the list, or None if it is not (or no longer) on it."""
    try:
        until = datetime.fromisoformat(recipe["week_added"]) + WEEK
    except (KeyError, TypeError, ValueError):
        return None
    return until.isoformat(timespec="seconds") if (now or datetime.now(UTC)) < until else None


def set_week(recipe: dict[str, Any], on: bool, now: datetime | None = None) -> None:
    """Add the recipe to the list or take it off.

    Adding a recipe that is already on it keeps its date, so a second device
    cannot restart the count by accident; remove and add again does.
    """
    now = now or datetime.now(UTC)
    if not on:
        recipe.pop("week_added", None)
    elif not week_until(recipe, now):
        recipe["week_added"] = now.isoformat(timespec="seconds")
