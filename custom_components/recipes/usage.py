"""Which functions of the app are used, how often and when last: only counts, never what or who.

Pure Python. The app counts taps, gestures and screens (frontend/usage.js) and sends them in
batches; the Home Assistant side is ``UsageLog`` in store.py. Only the names in FEATURES are
accepted, so nothing else (a title, a search text) can end up in the counts.

A new function: add its name here, and use it in the app (dev/test_parser.py checks both ways).
"""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any

# Screen -> {name: what the overview calls it}. A renamed name starts again at 0.
FEATURES: dict[str, dict[str, str]] = {
    "Library": {
        "app.open": "Open the app",
        "library.open-recipe": "Open a recipe from the library",
        "library.favourites": "Favourites tab",
        "library.all": "Library tab",
        "library.filter-course": "Filter: course",
        "library.filter-protein": "Filter: protein",
        "library.filter-cuisine": "Filter: cuisine",
        "library.filter-extra": "Filter: extra (quick, video…)",
        "library.filter-all": "Filter: All (clear)",
        "library.add": "+ button",
        "library.settings": "••• button (Settings)",
    },
    "Search": {
        "search.open": "Search button",
        "search.type": "Search for something",
        "search.several": "Search several ingredients (commas)",
        "search.open-recipe": "Open a recipe from the results",
        "search.close": "Close search",
    },
    "Playlists": {
        "playlist.shuffle": "Shuffle",
        "playlist.week": "This week",
        "playlist.untried": "Not tried yet",
        "playlist.awhile": "Been a while",
        "playlist.own": "Your own collections",
        "playlist.open-recipe": "Open a recipe from a playlist",
        "playlist.back": "Back button",
    },
    "Shuffle": {
        "shuffle.next": "Swipe to the next recipe",
        "shuffle.back": "Swipe back to the one before",
        "shuffle.delete": "Trash button",
        "shuffle.undo": "Undo a delete",
    },
    "Collections": {
        "collection.open": "Add to collection button",
        "collection.tick": "Put a recipe in or take it out",
        "collection.new": "Make a collection",
        "collection.menu": "••• on a collection",
        "collection.rename": "Rename a collection",
        "collection.delete": "Delete a collection",
    },
    "Add a recipe": {
        "add.paste": "Paste button",
        "add.link": "Save a link",
        "add.text": "Save typed text",
        "add.file": "Save a photo or PDF",
    },
    "Recipe page": {
        "recipe.open": "Open a recipe (any way but Shuffle)",
        "recipe.back": "Back button",
        "recipe.week": "This week button",
        "recipe.favourite": "Heart",
        "recipe.more": "••• button",
        "recipe.rating": "Stars",
        "recipe.tag-top": "Tag above the title",
        "recipe.tag": "Tag at the bottom",
        "recipe.source": "Link to the source",
        "recipe.photo-add": "Add photo",
        "recipe.photo-swipe": "Swipe through the photos",
        "recipe.photo-remove": "Remove a photo",
        "recipe.check-fix": "Check this: Fix",
        "recipe.check-ok": "Check this: It's fine",
        "recipe.edit": "Edit, next to Ingredients",
        "recipe.servings": "Change the servings",
        "recipe.units": "Metric / Original",
        "recipe.ingredient": "Tick an ingredient",
        "recipe.shopping": "Add to shopping list button",
        "recipe.jump": "Ingredients button (landscape)",
        "recipe.prep": "Get ready first",
        "recipe.prep-tick": "Tick in Get ready first",
        "recipe.wake": "Keep screen on",
        "recipe.tips": "Add or change my tips",
        "recipe.tips-save": "Save my tips",
        "recipe.cooked": "Cooked it",
        "recipe.cooked-undo": "Cooked it: Undo",
        "recipe.again": "Couldn't read: Try again",
        "recipe.delete": "Couldn't read: Delete",
    },
    "Fixing what is flagged": {
        "check.accept": "Use a suggestion",
        "check.type": "Type it yourself",
        "check.fine": "It's fine, for one thing",
        "check.skip": "Skip",
        "check.estimate": "Estimate with AI",
        "check.full": "Full editor",
        "check.save": "Save the changes",
        "check.discard": "Discard the changes",
        "check.close": "Close",
    },
    "Steps": {
        "step.swipe": "Swipe a step to cross it off",
        "step.number": "Tap the number to cross it off",
        "step.reopen": "Tap a crossed-off step to open it",
        "step.play": "Tap a step to play its part",
        "step.timer": "Start a timer",
        "step.switch": "Choose another way (5A / 5B)",
        "timer.remove": "Remove a running timer",
    },
    "Video": {
        "video.play": "Tap to play",
        "video.pull": "Pull down for full screen, or back",
        "video.full": "Full screen button",
        "video.forward": "Hold the right side: 2x",
        "video.rewind": "Hold the left side: rewind",
        "video.scrub": "Drag the time bar",
        "video.mute": "Sound on / off",
    },
    "••• on a recipe": {
        "menu.original": "Open original",
        "menu.pdf": "Share as PDF",
        "menu.share": "Share link",
        "menu.edit": "Edit recipe",
        "menu.copy": "Copy from another recipe",
        "menu.photo": "Add photo",
        "menu.restore": "Restore original / my version",
        "menu.uncheck": "Uncheck ingredients and steps",
        "menu.again": "Read recipe again",
        "menu.developer": "Developer",
        "menu.delete": "Delete recipe",
    },
    "Shopping": {
        "shop.tick": "Tick an ingredient in the list",
        "shop.list": "Add to Home Assistant list",
        "shop.ah": "Choose AH products",
    },
    "Albert Heijn": {
        "ah.open": "Open in Albert Heijn",
        "ah.copy": "Copy link",
        "ah.packs": "More or fewer packs",
        "ah.change": "Tap a product to change it",
        "ah.find": "Tap an ingredient without a product",
        "ah.search": "Search for a product",
        "ah.choose": "Choose a product",
        "ah.not-at-ah": "Not at AH",
        "ah.which": "Change it for one of two ingredients",
        "ah.rest": "Add the rest to the Home Assistant list",
        "ah.back": "Back button",
    },
    "Editor": {
        "edit.done": "Done (save)",
        "edit.cancel": "Cancel",
        "edit.title": "Changed: title",
        "edit.ingredients": "Changed: ingredients",
        "edit.steps": "Changed: steps",
        "edit.my-tips": "Changed: my tips",
        "edit.source-tips": "Changed: tips from the source",
        "edit.servings": "Amounts are for… servings",
        "edit.add-ingredient": "Add ingredient",
        "edit.next-ingredient": "Return for the next ingredient",
        "edit.remove-ingredient": "Remove an ingredient",
        "edit.move-ingredient": "Drag an ingredient",
        "edit.add-step": "Add step",
        "edit.remove-step": "Remove a step",
        "edit.move-step": "Drag a step",
        "edit.undo": "Undo a removal",
        "edit.add-tip": "+ Tip on a step",
        "edit.add-alternative": "+ Alternative",
        "edit.timer-add": "+ Timer",
        "edit.timer-change": "Change a timer",
        "edit.timer-remove": "Remove a timer",
        "edit.add-section": "Add section",
        "edit.section-menu": "••• on a section",
        "edit.section-copy": "Copy section",
        "edit.section-paste": "Paste section",
        "edit.section-move": "Move section up / down",
        "edit.section-delete": "Delete section",
        "edit.steps-copy": "Copy steps",
        "edit.steps-paste": "Paste steps",
        "edit.copy-from": "Copy from another recipe: button",
        "edit.copy-from-done": "Copy from another recipe: done",
        "edit.scale": "Scale copied amounts",
        "edit.keep-amounts": "Keep copied amounts as written",
    },
    "Settings": {
        "settings.timer-mode": "Where timers start",
        "settings.timer-name": "Name of the timer shortcut",
        "settings.ai-task": "AI Task",
        "settings.language": "Recipe language",
        "settings.listen": "Listen to videos",
        "settings.speech": "Speech-to-text",
        "settings.todo": "To-do list for shopping",
        "settings.notify": "Notify when a recipe is saved",
        "settings.instagram": "Instagram cookies",
        "settings.staples": "Pantry staples: save",
        "settings.staples-reset": "Pantry staples: starting list",
        "settings.webhook": "Copy webhook URL",
        "settings.usage": "What gets used",
        "settings.sign-out": "Sign out",
    },
    "Developer view": {
        "dev.text": "Open a text",
        "dev.prompt": "Edit the full prompt",
        "dev.run": "Re-run AI only",
        "dev.save": "Save new version",
        "dev.discard": "Discard",
        "dev.again": "Read recipe again",
        "dev.close": "Close",
    },
    "Sheets": {
        "sheet.drag": "Drag a sheet down to close it",
        "sheet.outside": "Tap next to a sheet to close it",
    },
}
NAMES = frozenset(name for group in FEATURES.values() for name in group)

SIDES = ("phone", "wide")  # a count is [phone, wide]: upright, or the app's landscape layout
KEEP_DAYS = 92  # older days are added up into their month
OLDEST = 60  # days: a phone that was offline longer than this is not counted any more
MAX_DAYS = OLDEST + 2
MAX_COUNT = 5000  # of one function, in one batch
MAX_BATCHES = 300  # ids of batches already counted, so one that is sent twice counts once
MAX_BYTES = 64 * 1024
PERIODS = {"7": 7, "30": 30, "all": None}
_ID = re.compile(r"[a-z0-9]{8,40}")

type Counts = dict[str, list[int]]


def load(data: dict[str, Any] | None, today: date) -> dict[str, Any]:
    """What was stored, or a new start. A function that is new in the list counts from today."""
    data = data or {}
    out = {key: data.get(key) or {} for key in ("days", "months", "last", "since")}
    out["batches"] = data.get("batches") or []
    out["since"] = {name: out["since"].get(name) or today.isoformat() for name in sorted(NAMES)}
    return out


def read_batch(body: Any, today: date) -> tuple[str, dict[str, Counts], int]:
    """A batch from the app: its id, the counts per day, and how many names were refused.

    {"id": "k3…", "days": {"2026-03-08": {"phone": {"recipe.week": 2}, "wide": {…}}}}. ValueError
    when it is not that. Unknown names (an older or newer app) and days outside the window are left
    out, so they don't hold up the rest.
    """
    if not isinstance(body, dict) or set(body) != {"id", "days"}:
        raise ValueError("Send id and days")
    if not isinstance(body["id"], str) or not _ID.fullmatch(body["id"]):
        raise ValueError("Bad id")
    if not isinstance(body["days"], dict) or len(body["days"]) > MAX_DAYS:
        raise ValueError("Bad days")
    days: dict[str, Counts] = {}
    refused = 0
    for text, sides in body["days"].items():
        day = date.fromisoformat(text)  # a ValueError of its own
        if day.isoformat() != text or not isinstance(sides, dict) or set(sides) - set(SIDES):
            raise ValueError("Bad day")
        # a phone may be a time zone ahead
        in_window = today - timedelta(days=OLDEST) <= day <= today + timedelta(days=1)
        for side, counts in sides.items():
            if not isinstance(counts, dict):
                raise ValueError("Bad counts")
            for name, n in counts.items():
                if type(n) is not int or not 1 <= n <= MAX_COUNT:
                    raise ValueError("Bad count")
                if name not in NAMES:
                    refused += 1
                elif in_window:
                    days.setdefault(text, {}).setdefault(name, [0, 0])[SIDES.index(side)] += n
    return body["id"], days, refused


def _add(into: Counts, counts: Counts) -> None:
    for name, (phone, wide) in counts.items():
        have = into.setdefault(name, [0, 0])
        have[0] += phone
        have[1] += wide


def add(data: dict[str, Any], batch_id: str, days: dict[str, Counts], today: date) -> bool:
    """Count a batch. False when it was counted before (the app never got the answer)."""
    if batch_id in data["batches"]:
        return False
    data["batches"] = [*data["batches"], batch_id][-MAX_BATCHES:]
    for day, counts in days.items():
        _add(data["days"].setdefault(day, {}), counts)
        for name in counts:
            data["last"][name] = max(day, data["last"].get(name, ""))
    combine(data, today)
    return True


def combine(data: dict[str, Any], today: date) -> None:
    """Days older than KEEP_DAYS go into their month, so the file stays small over the years."""
    limit = (today - timedelta(days=KEEP_DAYS)).isoformat()
    for day in [d for d in data["days"] if d < limit]:
        _add(data["months"].setdefault(day[:7], {}), data["days"].pop(day))


def overview(data: dict[str, Any], today: date) -> dict[str, Any]:
    """For the app: every function in the list, also the unused ones, with its counts per period."""
    totals: dict[str, Counts] = {}
    for period, length in PERIODS.items():
        total = totals[period] = {}
        start = (today - timedelta(days=length - 1)).isoformat() if length else ""
        for day, counts in data["days"].items():
            if day >= start:
                _add(total, counts)
        if not length:
            for counts in data["months"].values():
                _add(total, counts)
    return {
        "since": min(data["since"].values()),
        "groups": [
            {
                "name": group,
                "functions": [
                    {
                        "id": name,
                        "label": label,
                        "since": data["since"][name],
                        "last": data["last"].get(name),
                        "counts": {period: total.get(name, [0, 0]) for period, total in totals.items()},
                    }
                    for name, label in names.items()
                ],
            }
            for group, names in FEATURES.items()
        ],
    }
