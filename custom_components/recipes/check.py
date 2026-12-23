"""The "Check this" flag: a recipe that was probably read incompletely.

Pure Python (tested in dev/test_parser.py). Nothing is stored for the flag itself, it is
worked out when the recipe is shown, so it covers old recipes too. "It's fine" stores what
was flagged then (``recipe["check_ok"]``); only a new problem brings the flag back.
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

from . import pantry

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


def _missing_amounts(recipe: dict[str, Any], staples: list[str]) -> list[str]:
    known = [*pantry.DEFAULT_STAPLES, *staples, *_NO_AMOUNT]
    names = []
    for group in recipe.get("ingredient_groups") or []:
        if _EXCUSE.search(group.get("name") or ""):
            continue
        for item in group.get("items") or []:
            name = item.get("name") or ""
            if item.get("qty") is not None or item.get("unit") or item.get("original"):
                continue
            words = f"{name} {item.get('note') or ''}"
            if _EXCUSE.search(words) or _IN_WORDS.search(words) or pantry.is_staple(name, known):
                continue
            names.append(name)
    return names


def problems(recipe: dict[str, Any], staples: list[str]) -> list[tuple[str, str]]:
    """What looks wrong with a ready recipe, as (key, text). The key is what "It's fine" remembers."""
    if recipe.get("status") != "ready":
        return []
    out: list[tuple[str, str]] = []
    if not any(g.get("items") for g in recipe.get("ingredient_groups") or []):
        out.append(("ingredients", "No ingredients"))
    missing = _missing_amounts(recipe, staples)
    if missing:
        shown = ", ".join(missing[:4]) + (f" and {len(missing) - 4} more" if len(missing) > 4 else "")
        out += [(f"amount:{n.lower()}", "") for n in missing]
        out.append(("amounts", f"No amount for {shown}"))
    if not recipe.get("steps"):
        out.append(("steps", "No steps"))
    elif recipe.get("steps_check"):
        out.append(("steps_made_up", "The post doesn't say how to cook it: the AI wrote these steps itself"))
    unheard = [str(part) for part in recipe.get("unheard") or [] if part]
    if unheard:
        out.append((f"unheard:{','.join(unheard)}", f"No speech heard at {', '.join(unheard)} in the video: something may be missing"))
    if not recipe.get("servings") and not recipe.get("servings_text"):
        out.append(("servings", "No number of servings"))
    differs = [str(text) for text in recipe.get("source_check") or [] if text]
    if differs:
        out += [(f"source:{text.lower()}", "") for text in differs]
        out.append(("source", "Differs from the source: " + "; ".join(differs[:3]) + (f" and {len(differs) - 3} more" if len(differs) > 3 else "")))
    reread = [str(text) for text in recipe.get("amount_check") or [] if text]
    if reread:
        out += [(f"reread:{text.lower()}", "") for text in reread]
        label = "Amount read again" if len(reread) == 1 else "Amounts read again"
        out.append(("reread", f"{label} from the source line: " + "; ".join(reread[:3]) + (f" and {len(reread) - 3} more" if len(reread) > 3 else "")))
    return out


# One line that sums up several problems; "It's fine" remembers the problems themselves.
_SUMMARY = ("amounts", "source", "reread")


def open_problems(recipe: dict[str, Any], staples: list[str]) -> list[str]:
    """The texts to show; empty when there is nothing new since "It's fine"."""
    found = problems(recipe, staples)
    seen = set(recipe.get("check_ok") or [])
    if all(key in seen for key, _ in found if key not in _SUMMARY):
        return []
    return [text for _, text in found if text]


def dismiss(recipe: dict[str, Any], staples: list[str]) -> None:
    """Remember that what is flagged now is fine."""
    recipe["check_ok"] = [key for key, _ in problems(recipe, staples) if key not in _SUMMARY]
