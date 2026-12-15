"""The cooked log: the days a recipe was made.

Pure Python. ``recipe["cooked"]`` is a sorted list of dates ("2026-03-08"), at
most one per day, so a second tap or a second device does not count a dinner twice.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def parse_day(value: Any, today: date) -> date:
    """The day sent by the app (its own "today"), else today. ValueError if unreadable."""
    if value is None:
        return today
    if not isinstance(value, str):
        raise ValueError("date must be YYYY-MM-DD")
    return date.fromisoformat(value)


def set_cooked(recipe: dict[str, Any], on: bool, day: date, today: date) -> None:
    """Log that the recipe was made on a day, or take that day out again."""
    if on and day > today + timedelta(days=1):  # a phone may be a time zone ahead
        raise ValueError("date is in the future")
    days = set(recipe.get("cooked") or [])
    if on:
        days.add(day.isoformat())
    else:
        days.discard(day.isoformat())
    if days:
        recipe["cooked"] = sorted(days)
    else:
        recipe.pop("cooked", None)


def summary(recipe: dict[str, Any]) -> dict[str, Any]:
    """What the app shows: how often, and when last."""
    days = recipe.get("cooked") or []
    return {"times_cooked": len(days), "last_cooked": days[-1] if days else None}
