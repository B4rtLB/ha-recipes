"""Do the steps and the ingredient list fit together? Pure Python (tested in dev/test_parser.py).

Part of "Check this" (check.py), worked out when a recipe is shown, so old recipes are covered
without reading them again. Every rule prefers silence to a doubtful flag: a flag that is often
wrong makes all of them worthless. ``findings`` returns

    {"key", "kind", "text", and where it is: "group" + "item" or "step" (indexes), "name"}

Kinds: ``unused`` (listed, no step uses it), ``unlisted`` (a step uses it, not in the list),
``step_amount`` (a step uses more than the list has), ``odd_amount`` (nobody uses that much),
``temperature``, ``timer``, ``cut_off``, ``double`` and ``total_time``.
"""

from __future__ import annotations

import difflib
from functools import lru_cache
import re
from typing import Any

from . import faithful, pantry, parser

# ------------------------------------------------------------------ names

# In a name but not what it is: how it is cut, its size, colour or state, its packaging.
_NOT_A_NAME = {
    "chopped", "sliced", "diced", "minced", "grated", "crushed", "toasted", "roasted", "dried", "cooked", "frozen",
    "canned", "raw", "ripe", "warm", "cold", "hot", "good", "quality", "style", "homemade", "plain", "powder", "ground",
    "red", "green", "yellow", "white", "black", "brown", "dark", "light", "sweet", "spicy", "firm", "baby", "leaves",
    "leaf", "seeds", "seed", "piece", "pieces", "sauce", "paste", "juice", "reserved", "extra", "vegan", "plant",
    "based", "boneless", "skinless", "unsalted", "salted", "low", "free", "optional", "choice", "such", "store", "bought",
    "rode", "rood", "groene", "groen", "gele", "witte", "wit", "zwarte", "zwart", "bruine", "donkere", "lichte", "zoete",
    "gedroogde", "gerookte", "gesneden", "geraspte", "geraspt", "gehakte", "geroosterde", "poeder", "saus", "blaadjes",
    "zaad", "zaadjes", "stevige", "ongezouten", "rijpe", "beetje", "handje",
}
# The same thing under another name, in either language.
_SAME = [
    set(words.split())
    for words in (
        "stock broth bouillon fond", "scallion scallions spring bosui bosuitjes", "cilantro coriander koriander",
        "aubergine aubergines eggplant eggplants", "courgette courgettes zucchini", "prawn prawns shrimp shrimps garnalen",
        "pepper peppers capsicum capsicums paprika", "yogurt yoghurt curd", "chickpea chickpeas chick", "soy soya soja shoyu tamari",
        "chili chilli chile chiles chillies chilies chilis jalapeño jalapeno serrano", "tortilla tortillas wrap wraps",
        "pasta spaghetti rigatoni macaroni orecchiette penne tagliatelle pappardelle fettuccine linguine fusilli",
        "noodle noodles udon ramen soba noedels", "beef meat steak mince", "lamb meat", "pork meat", "flour cornflour bloem",
        "cornstarch cornflour maizena maïszetmeel", "cheese paneer feta mozzarella cheddar parmesan gruyère gruyere kaas",
        "broccoli florets", "cauliflower florets", "cavolo kale greens", "spinach greens", "lard fat", "steak fries chips potatoes",
        "nuggets chicken", "lettuce wedges salad", "bread flatbread flatbreads naan pita roti lavash", "clove cloves kruidnagel",
        "peren peer", "tomato tomatoes passata", "groundnuts peanuts",
    )
]
_SPICES = re.compile(
    r"\b(?:cumin|coriander|turmeric|paprika|cayenne|oregano|thyme|cinnamon|cardamom|nutmeg|masala|allspice|fenugreek|"
    r"chill?i powder|curry powder|spices?|cloves|sumac|(?:onion|garlic|coriander|jeera|pepper) powder|ground ginger|sage|dried (?:herbs|basil|dill|parsley)|"
    r"komijn|kurkuma|kaneel|kardemom|nootmuskaat|ketoembar|piment|knoflookpoeder|uienpoeder|chilipoeder|kerriepoeder|tijm)\b",
    re.IGNORECASE,
)
_HERBS = re.compile(r"\b(?:basil|parsley|cilantro|coriander|dill|mint|chives|rosemary|thyme|basilicum|peterselie|koriander|munt|bieslook|tijm|rozemarijn)\b", re.IGNORECASE)

# "all the ingredients", "the remaining ingredients", "everything": what goes in is not named.
_EVERYTHING = re.compile(
    r"\b(?:ingredients|ingredi[eë]nten|everything|alles|seasonings|smaakmakers)\b",
    re.IGNORECASE,
)
_GENERIC_GROUP = {"sauce", "saus", "main", "base", "other", "overig", "extras", "serve", "serveren"}
_SERVE = re.compile(r"\b(?:serv\w+|top(?:ped|ping)? with|garnish\w*|alongside|accompan\w+|over rice|geserveerd|garneer|eat with)\b", re.IGNORECASE)
_NOT_NEEDED = re.compile(
    r"\b(?:if (?:using|you like|you have|desired|liked|needed|necessary)|optional(?:ly)?|e\.g\.|such as|for example|like|favou?rite|"
    r"or|and/or|eventueel|desgewenst|bijvoorbeeld|zoals|instead|alternatively|without|zonder|other|"
    r"thickness|consistency|texture|size|dikte)\b",
    re.IGNORECASE,
)
_DUTCH = re.compile(r"\b(?:de|het|een|en|met|voeg|tot)\b", re.IGNORECASE)
_DUTCH_OR = re.compile(r"\bof\b", re.IGNORECASE)  # "of" is Dutch for "or"


def _names(text: Any) -> set[str]:
    return {w for w in faithful._words(text) if w not in _NOT_A_NAME}  # noqa: SLF001 (same package)


@lru_cache(maxsize=50000)
def _alike(a: str, b: str) -> bool:
    if faithful._same_word(a, b) or f"{a}s" == b or f"{b}s" == a:  # noqa: SLF001 ("egg" / "eggs" is too short for it)
        return True
    stem_a, stem_b = (w[:-3] + "y" if w.endswith("ies") else w for w in (a, b))
    if len(stem_a) >= 4 and len(stem_b) >= 4 and (stem_a.startswith(stem_b) or stem_b.startswith(stem_a)):
        return True
    return any(a in words and b in words for words in _SAME)


def _mentions(names: set[str], text_words: set[str]) -> bool:
    return any(_alike(a, b) for a in names for b in text_words)


# ------------------------------------------------------------------ the list against the steps


def _items(recipe: dict[str, Any]):
    for g, group in enumerate(recipe.get("ingredient_groups") or []):
        for i, item in enumerate(group.get("items") or []):
            yield g, i, group.get("name") or "", item


def _unused(recipe: dict[str, Any], staples: list[str], excuse: re.Pattern[str]) -> list[dict[str, Any]]:
    steps = recipe.get("steps") or []
    text = " ".join(f"{s.get('text') or ''} {s.get('tip') or ''}" for s in steps)
    prep = " ".join(p.get("text") or "" for p in recipe.get("prep") or [])  # "Get ready first"
    words = set(re.findall(r"[a-zà-ÿ]+", f"{text} {prep}".lower()))
    linked = {(u.get("name") or "").lower() for s in steps for u in s.get("uses") or []}
    everything = bool(_EVERYTHING.search(text))
    out = []
    used = 0
    for g, i, group, item in _items(recipe):
        name = item.get("name") or ""
        note = item.get("note") or ""
        used += name.lower() in linked or _mentions(_names(name), words)
        if everything or name.lower() in linked or excuse.search(f"{group} {name} {note}"):
            continue
        if pantry.is_staple(name, [*pantry.DEFAULT_STAPLES, *staples]) or item.get("qty") is None:
            continue  # without an amount it is something on the side
        if re.search(r"\b(?:spices|specerijen|kruiden)\b", text, re.IGNORECASE) and _SPICES.search(name):
            continue
        if re.search(r"\b(?:herbs|kruiden|bundle)\b", text, re.IGNORECASE) and _HERBS.search(name):
            continue
        if group and re.search(rf"\b{re.escape(re.sub(r'^(?:for )?the ', '', group.lower()))}\b", text.lower()):
            continue  # "make the spice mix"
        own = {w for w in _names(group) if w not in _GENERIC_GROUP}
        if own and _mentions(own, words) and not any(_alike(w, x) for w in own for x in _names(recipe.get("title"))):
            continue  # "a classic white sauce": the section is used as a whole
        names = _names(name) | _names(note) or faithful._words(name)  # noqa: SLF001
        if not names or _mentions(names, words):
            continue
        if any(re.search(rf"\b(?:the|de|het)\s+{w}\b", text, re.IGNORECASE) for w in faithful._words(name) & _NOT_A_NAME):  # noqa: SLF001
            continue  # "add the seeds": the sesame seeds
        out.append({"key": f"unused:{name.lower()}", "kind": "unused", "group": g, "item": i, "name": name,
                    "text": f"{name} is in the list, but no step uses it"})
    return out if used > len(out) else []  # steps that hardly name anything ("Mix.") say nothing about the list


# What a step can ask for: (words in the step, words in the list that cover it). Only things that are
# clear in one or two words; "beans", "meat", "greens" or "cheese" are left out on purpose.
_FOODS = [(re.compile(rf"\b(?:{step})\b", re.IGNORECASE), re.compile(rf"(?:{listed})", re.IGNORECASE)) for step, listed in (
    ("tomato (?:paste|pur[ée]e|puree)|tomatenpuree", "tomato (?:paste|pur|conc)|concentrate|tomatenpuree"),
    ("(?:icing|powdered|confectioners.?) sugar|poedersuiker", "icing|powdered|confectioner|poedersuiker"),
    ("kidney beans?|kidneybonen", "kidney|rajma|bean|bonen"),
    ("sour cream|zure room", "sour cream|zure room|cream|yog"),
    ("coconut milk|kokosmelk", "coconut|kokos"),
    ("lemon juice|lemons?|citroen(?:sap|en)?", "lemon|citroen|citrus"),
    ("lime juice|limes?|limoen(?:sap|en)?", "lime|limoen"),
    ("eggs?|egg (?:yolks?|whites?)|eieren|ei|eidooiers?|eiwit(?:ten)?", r"egg|\bei|ei\b|eieren"),
    ("butter|roomboter", "butter|boter|ghee|margarine"),
    ("garlic|knoflook", "garlic|knoflook|knof"),
    ("ginger|gember", "ginger|gember"),
    ("onions?|ui(?:en)?", r"onion|\bui|ui(?:en)?\b|shallot|sjalot|scallion"),
    ("carrots?|wortel(?:s|en|tjes)?", "carrot|wortel|peen|vegetable"),
    ("celery|bleekselderij|selderij", "celery|selder|vegetable"),
    ("feta", "feta|cheese"),
    ("parmesan|parmezaan(?:se kaas)?", "parme|parmi|cheese|kaas|pecorino"),
    ("mozzarella", "mozzarella|cheese|kaas"),
    ("honey|honing", "honey|honing|syrup|agave"),
    ("dill|dille", "dill|herb|kruiden"),
    ("parsley|peterselie", "parsley|peterselie|herb|kruiden"),
    ("basil|basilicum", "basil|herb|kruiden"),
    ("mustard|mosterd", "mustard|mosterd"),
    ("soy sauce|sojasaus", "soy|soja|shoyu|tamari|ketjap"),
    ("fish sauce|vissaus", "fish sauce|vissaus|nam pla"),
    ("vinegar|azijn", "vinegar|azijn"),
    ("(?:chicken|vegetable|beef) (?:stock|broth)|bouillon", "stock|broth|bouillon|fond"),
    ("milk|melk", "milk|melk"),
    ("flour|bloem", "flour|bloem|meel"),
    ("cornstarch|corn ?flour|maizena", "corn|starch|ma[iï]z|zetmeel|flour"),
    ("rice|rijst", "rice|rijst"),
    ("potato(?:es)?|aardappel(?:s|en)?", "potato|aardappel|fries|chips"),
    ("spinach|spinazie", "spinach|spinazie|greens"),
    ("mushrooms?|champignons?", "mushroom|champignon|shiitake|paddenstoel|oyster"),
    ("chickpeas|kikkererwten", "chick|kikker|chana"),
    ("tahini?", "tahin|sesam"),
    ("peanut butter|pindakaas", "peanut|pinda"),
)]


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;])\s+", text or "") if s.strip()]


def _unlisted(recipe: dict[str, Any], staples: list[str]) -> list[dict[str, Any]]:
    listed = " | ".join(f"{name} {item.get('name') or ''} {item.get('note') or ''}" for _, _, name, item in _items(recipe))
    if not listed:
        return []
    out, seen = [], set()
    for n, step in enumerate(recipe.get("steps") or []):
        for sentence in _sentences(step.get("text") or ""):
            if serve := _SERVE.search(sentence):
                sentence = sentence[: serve.start()]  # "serve with rice": a suggestion, not an ingredient
            dutch = bool(_DUTCH.search(sentence))
            for food, covers in _FOODS:
                for match in food.finditer(sentence):
                    word = match.group(0).lower()
                    near = sentence[max(0, match.start() - 22): match.end() + 14]
                    after = sentence[match.end():]
                    if covers.search(listed) or word in seen or pantry.is_staple(word, staples) or _NOT_NEEDED.search(near) or dutch and _DUTCH_OR.search(near):
                        continue
                    if re.match(r"[ -](?:mix\w*|noodles?|cookers?|bowl|oil|bread|sauce|powder|paper|pan|wine|vinegar|paste)\b", after, re.IGNORECASE):
                        continue  # "rice cooker", "ginger bread": another thing
                    seen.add(word)
                    out.append({"key": f"unlisted:{word}", "kind": "unlisted", "step": n, "name": word,
                                "text": f"Step {n + 1} uses {word}, which is not in the list"})
    return out


# ------------------------------------------------------------------ amounts

_SPOON = {"tsp": 5.0, "tbsp": 15.0}


def measure(qty: float, unit: Any) -> tuple[str, float] | None:
    """("mass", g) or ("volume", ml), spoons as volume; None for pieces, cloves, pinches."""
    unit = faithful.canon_unit(unit)
    if unit in _SPOON:
        return "volume", qty * _SPOON[unit]
    kind, value = faithful._base(qty, unit)  # noqa: SLF001
    return (kind, value) if kind in ("mass", "volume") else None


def step_amounts(text: str) -> list[dict[str, Any]]:
    """Amounts with a unit in a step: {"qty", "unit", "said", "after" (the words that follow), "start"}."""
    out = []
    for match in faithful._STEP_AMOUNT.finditer(text):  # noqa: SLF001
        number = re.match(parser._NUM, match.group(0)).group(0)  # noqa: SLF001
        after = re.split(r"[.,;:()]|\b(?:and|en|with|met|to|in|into|over|plus|for|until|tot)\b", text[match.end():], maxsplit=1)[0]
        out.append({"qty": parser._value(number), "unit": faithful.canon_unit(match.group("unit")),  # noqa: SLF001
                    "said": match.group(0).strip(), "after": after.strip(), "start": match.start()})
    return out


def _amount_owner(recipe: dict[str, Any], after: str) -> list[tuple[int, int, dict[str, Any]]]:
    """The items an amount in a step is about: every word after it must fit the item's name."""
    words = [w for w in re.findall(r"[a-zà-ÿ]+", after.lower()) if len(w) > 2 and w not in ("the", "van", "het", "more", "extra", "remaining", "reserved", "each")]
    if not words or len(words) > 4:
        return []
    found = []
    for g, i, _, item in _items(recipe):
        names = faithful._words(item.get("name")) | faithful._words(item.get("note"))  # noqa: SLF001
        if names and all(any(_alike(w, x) for x in names) for w in words if w not in _NOT_A_NAME) and any(w not in _NOT_A_NAME for w in words):
            found.append((g, i, item))
    return found


def step_amount_for(recipe: dict[str, Any], group: int, index: int) -> list[dict[str, Any]]:
    """The amounts the steps give for one ingredient (only when it can't be about another one)."""
    out = []
    for n, step in enumerate(recipe.get("steps") or []):
        for amount in step_amounts(step.get("text") or ""):
            owners = _amount_owner(recipe, amount["after"])
            if len(owners) == 1 and owners[0][:2] == (group, index):
                out.append({**amount, "step": n})
    return out


def _step_against_list(recipe: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for n, step in enumerate(recipe.get("steps") or []):
        for amount in step_amounts(step.get("text") or ""):
            owners = _amount_owner(recipe, amount["after"])
            if not owners or any(item.get("qty") is None for *_, item in owners):
                continue
            said = measure(amount["qty"], amount["unit"])
            have = [measure(item.get("qty_max") or item["qty"], item.get("unit")) for *_, item in owners]
            if not said or any(h is None or h[0] != said[0] for h in have):
                continue
            total = sum(h[1] for h in have)
            if said[1] > total * 1.25:
                g, i, item = owners[0]
                out.append({"key": f"step_amount:{amount['said'].lower()} {item['name'].lower()}", "kind": "step_amount",
                            "step": n, "group": g, "item": i, "name": item["name"], "said": amount["said"],
                            "qty": amount["qty"], "unit": amount["unit"],
                            "text": f"Step {n + 1} uses {amount['said']} {item['name']}, the list has {_amount(item)}"})
    return out


def _amount(item: dict[str, Any]) -> str:
    number = parser._fmt(item["qty"]) + (f"-{parser._fmt(item['qty_max'])}" if item.get("qty_max") else "")  # noqa: SLF001
    return f"{number} {item.get('unit') or ''}".strip()


_STRONG = re.compile(
    rf"{_SPICES.pattern}|\b(?:salt|pepper|baking (?:powder|soda)|yeast|zout|peper|bakpoeder|gist)\b", re.IGNORECASE)
_NOT_STRONG = re.compile(r"\b(?:bell|sweet|jar|fresh|paste|leaves|roasted|verse|puntpaprika)\b", re.IGNORECASE)
_SOUR = re.compile(r"\b(?:lemon|lime)(?: juice)?\b|\b(?:citroen|limoen)sap\b", re.IGNORECASE)


def _odd_amounts(recipe: dict[str, Any]) -> list[dict[str, Any]]:
    """Five or more teaspoons of a dry spice (½ read as 12, 1.5 as 15), a pint of lemon juice."""
    people = max(1.0, float(recipe.get("servings") or 4) / 4)
    out = []
    for g, i, _, item in _items(recipe):
        qty, unit, name = item.get("qty"), faithful.canon_unit(item.get("unit")), item.get("name") or ""
        if not qty:
            continue
        size = measure(float(qty), unit)
        strong = unit == "tsp" and qty >= 5 * people and _STRONG.search(name) and not _NOT_STRONG.search(name)
        sour = size and size[0] == "volume" and size[1] >= 250 * people and _SOUR.search(name)
        if strong or sour:
            out.append({"key": f"odd:{_amount(item)} {name.lower()}", "kind": "odd_amount", "group": g, "item": i, "name": name,
                        "text": f"{_amount(item)} {name} is a lot"})
    return out


# ------------------------------------------------------------------ the steps themselves

_BOTH = re.compile(r"(\d{2,3})\s*°\s*C\b[^\d]{0,12}?(\d{3})\s*°\s*F\b\)?")
_CELSIUS = re.compile(r"(?<![\d-])(\d{2,3})\s*°\s*C\b")
# A step that stops in the middle: it ends in a comma or in a word that needs another one.
_UNFINISHED = re.compile(r"(?:,|\b(?:and|or|the|a|an|with|of|to|for|until|then|into|en|de|het|een|met|van|tot|voor|dan)|\.\.\.|…)\s*$", re.IGNORECASE)


def _minutes(seconds: int) -> str:
    return faithful._fmt_seconds(seconds) if seconds >= 60 else f"{seconds} sec"  # noqa: SLF001


def _all_durations(text: str) -> set[int]:
    """Every time a text names, with both ends of a range ("8-10 min": 480 and 600)."""
    ends = re.sub(r"(\d+(?:[.,]\d+)?)\s*(?:-|–|to|tot)\s*(?=\d)", " ", text)
    return {*parser.find_durations(text), *parser.find_durations(ends)}


def _steps(recipe: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    steps = recipe.get("steps") or []

    def flag(kind: str, n: int, detail: str, text: str, **more: Any) -> None:
        out.append({"key": f"{kind}:{detail.lower()}", "kind": kind, "step": n, "text": f"Step {n + 1}{text}", **more})

    for n, step in enumerate(steps):
        text = (step.get("text") or "").strip()
        for match in _BOTH.finditer(text):
            c, f = int(match.group(1)), int(match.group(2))
            if abs((f - 32) / 1.8 - c) > 12:
                flag("temperature", n, match.group(0), f": {c} °C and {f} °F are not the same", said=match.group(0))
        for match in _CELSIUS.finditer(text):
            if int(match.group(1)) > 320:
                flag("temperature", n, match.group(0), f": {match.group(1)} °C is too hot for an oven", said=match.group(0))
        if _UNFINISHED.search(text):
            flag("cut_off", n, text[-40:], " stops in the middle")
        if step.get("timers") and not step.get("manual_timers"):
            known = _all_durations(text)
            for timer in step["timers"]:
                seconds = int(timer.get("seconds") or 0)
                if known and seconds not in known and seconds not in (sum(known), 2 * max(known)):
                    flag("timer", n, f"{seconds}:{text[:40]}", f" has a timer of {_minutes(seconds)}, the text says {_minutes(max(known))}", seconds=seconds)
        for m in range(n):
            other = (steps[m].get("text") or "").strip()
            if step.get("alt") or min(len(text), len(other)) < 40 or abs(len(text) - len(other)) > 0.16 * len(text):
                continue  # too short, or too different in length to be the same (and slow to compare)
            same = difflib.SequenceMatcher(None, text.lower(), other.lower(), autojunk=False)
            if same.quick_ratio() > 0.92 and same.ratio() > 0.92:
                flag("double", n, text[:60], f" says the same as step {m + 1}")
    total = recipe.get("total_min")
    # "overnight, or 4 hours at room temperature": the shortest way counts
    times = [(min(found), n) for n, s in enumerate(steps) if not s.get("alt") and (found := parser.find_durations(s.get("text") or ""))]
    long = [(seconds, n) for seconds, n in times if total and seconds > total * 60 * 1.1]
    if long:
        seconds, n = max(long)
        flag("total_time", n, str(total), f" alone takes {_minutes(seconds)}, the recipe says {_minutes(int(total) * 60)} in total",
             seconds=seconds, wait=sum(s for s, _ in long))
    return out


def findings(recipe: dict[str, Any], staples: list[str], excuse: re.Pattern[str]) -> list[dict[str, Any]]:
    """Everything that does not fit, in the order of the recipe. ``excuse``: check.py's "to serve", "optional"..."""
    if not recipe.get("steps") or not any(g.get("items") for g in recipe.get("ingredient_groups") or []):
        return []
    return [*_odd_amounts(recipe), *_unused(recipe, staples, excuse), *_unlisted(recipe, staples), *_step_against_list(recipe), *_steps(recipe)]
