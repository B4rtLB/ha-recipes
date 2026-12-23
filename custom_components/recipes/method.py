"""Does a text say how to cook it, or only what goes in? Pure Python (tested in dev/test_parser.py).

A caption can list every amount and leave the method to the video. The recipe then depends on what is
said (`needs_listening`: a part without speech is worth a warning), and when nothing the pipeline read
says how to cook the dish while the recipe has steps, those steps are the AI's own: "Check this" says
so (`steps_made_up`).

It counts different cooking verbs as an instruction writes them ("add", "stir", "voeg", "bak").
"Chopped" and "gesneden" describe an ingredient and don't count. Not in the list on purpose:
"serve", "put" and "top" (in every caption), words that are food too ("brown" sugar, a "dip",
"mince", "toast", a "wrap"; Dutch "sla", "leg", "fruit").
"""

from __future__ import annotations

import re
from typing import Any

_VERBS = (
    # English
    "add arrange assemble bake beat blanch blend blitz boil braise bring brush char chop coat combine cook "
    "cover crush cut deglaze dice dissolve drain drizzle flip fold fry garnish grate grill heat knead ladle layer "
    "marinate mash massage melt mix place poach pour preheat press reduce remove rinse roast roll saute "
    "sauté scatter sear season shred sift simmer slice smash soak spread sprinkle squeeze steam stir strain stuff "
    "sweat thicken toss transfer whisk "
    # Dutch
    "bak bakken bedek bestrijk bestrooi besmeer blancheer breng dek doe draai frituur garneer giet haal hak hakken "
    "halveer kneed kneden klop kloppen kook koken laat marineer meng mengen pel pers plet pocheer pureer rasp raspen "
    "reduceer roer roeren rol rooster roosteren schenk schep schil smelt smelten smoor snij snijd snijden "
    "snipper spoel stamp stoof stoom strooi toevoegen verdeel verhit verkruimel verwarm voeg vouw vul zeef zet"
).split()
_VERB = re.compile(r"\b(?:" + "|".join(sorted(_VERBS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
# Names of dishes and ingredients that look like instructions.
_NAMES = re.compile(
    r"\bstir[- ]?(?:fry|fries)\b|\b(?:spice|seasoning|cake|salad|nut) (?:mix|blend)\b|\bcook(?:ing)? time\b",
    re.IGNORECASE,
)

_AMOUNT = re.compile(
    r"\b\d+(?:[.,/]\d+)?\s*(?:g|kg|ml|l|tbsp|tsp|el|tl|cups?|oz|lbs?|gram|grams|cloves?|teen|tenen)\b", re.IGNORECASE
)

CAPTION_IS_ENOUGH = 350  # characters; the video of a shorter caption is always listened to
ENOUGH = 3  # different verbs: this text explains the cooking


def verbs(text: str | None) -> set[str]:
    """The different cooking verbs in a text."""
    return {v.lower() for v in _VERB.findall(_NAMES.sub(" ", text or ""))}


def explains(*texts: str | None) -> bool:
    """Do these texts together say how to cook it?"""
    return len(verbs("\n".join(t for t in texts if t))) >= ENOUGH


def needs_listening(caption: str | None, note: str | None = None) -> bool:
    """Does the recipe depend on the video's speech, next to its caption and the user's own text?

    Not when the caption is long, one of the two lists the amounts, and together they explain the cooking.
    """
    amounts = any(len(_AMOUNT.findall(text or "")) >= 3 for text in (caption, note))
    return len(caption or "") < CAPTION_IS_ENOUGH or not amounts or not explains(caption, note)


def steps_made_up(source: str, steps: list[dict[str, Any]]) -> bool:
    """The recipe explains the cooking while its source hardly has a single instruction.

    Only when the steps are in a language this list knows (a French recipe keeps French steps,
    so it is never flagged), and with room for doubt: two verbs in the source are enough.
    """
    return explains(*(str(s.get("text") or "") for s in steps)) and len(verbs(source)) < 2
