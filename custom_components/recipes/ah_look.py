"""How an Albert Heijn product looks in the app: your picture of it, or a line icon.

Pure Python (tested in dev/test_parser.py). The pictures are links: the ones you imported with
``recipes.set_ah_pictures``, else the ones ah.py asked Albert Heijn for. A product without one
gets an icon chosen from its Dutch name (drawn in app.js, ``AH_ICONS``). In doubt it is the
general one: a wrong icon is worse than a plain one.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote

from .ah_products import stem, words

MAX_PICTURES = 500  # per call
GENERAL = "general"

_ID = re.compile(r"wi([1-9]\d{0,8})")
_URL = re.compile(r"https://static\.ah\.nl/dam/product/[A-Za-z0-9][\w.~%/-]*(?:\?[\w.~%=&,+-]*)?", re.ASCII)


def clean_pictures(value: Any) -> dict[str, str | None]:
    """{"wi123": link or None} as {"123": link or None}; ValueError naming the first problem."""
    if not isinstance(value, dict):
        raise ValueError("pictures must be an object of product ID to link")
    if len(value) > MAX_PICTURES:
        raise ValueError(f"At most {MAX_PICTURES} pictures at a time, got {len(value)}")
    out: dict[str, str | None] = {}
    for key, url in value.items():
        match = _ID.fullmatch(key) if isinstance(key, str) else None
        if match is None:
            raise ValueError(f"Not a product ID like wi123: {str(key)[:60]!r}")
        if url is not None and not _good_url(url):
            raise ValueError(f"{key}: not a link that starts with https://static.ah.nl/dam/product/: {str(url)[:120]!r}")
        out[match.group(1)] = url
    return out


def _good_url(url: Any) -> bool:
    if not isinstance(url, str) or len(url) > 500 or not _URL.fullmatch(url):
        return False
    path = unquote(unquote(url.split("?")[0]))
    return ".." not in path and "\\" not in path


def merge(saved: dict[str, str], changes: dict[str, str | None]) -> tuple[dict[str, str], dict[str, int]]:
    """The saved pictures with the changes added, and {"saved", "removed", "total"}."""
    gone = [key for key, url in changes.items() if url is None and key in saved]
    new = {key: url for key, url in changes.items() if url is not None}
    out = {key: url for key, url in {**saved, **new}.items() if key not in gone}
    return out, {"saved": len(new), "removed": len(gone), "total": len(out)}


# ------------------------------------------------------------------ links from Albert Heijn's answer

WIDTH = 200  # sharp enough for a 60px tile on a phone


def read_pictures(answer: Any, asked: list[int]) -> dict[int, str | None]:
    """{product: link, or None when it has no picture} of the products asked for that are in the
    answer. ValueError when the answer looks different from what we know. Every link has to pass
    the same check as an imported one."""
    rows = answer.get("products") if isinstance(answer, dict) else answer
    if not isinstance(rows, list):
        raise ValueError("no list of products in the answer")
    out: dict[int, str | None] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        pid = next((row[k] for k in ("webshopId", "id", "productId") if row.get(k)), None)
        pid = str(pid).removeprefix("wi")
        if not re.fullmatch(r"[0-9]{1,9}", pid) or int(pid) not in asked:
            continue
        images = [i for i in row.get("images") or [] if isinstance(i, dict) and _good_url(i.get("url"))]
        width = lambda i: i["width"] if isinstance(i.get("width"), (int, float)) else 0  # noqa: E731
        big = [i for i in images if width(i) >= WIDTH]
        best = min(big, key=width) if big else max(images, key=width, default=None)
        out[int(pid)] = best["url"] if best else None
    if rows and not out:
        fields = sorted(rows[0]) if isinstance(rows[0], dict) else type(rows[0]).__name__
        raise ValueError(f"none of the products asked for in the answer, its fields: {str(fields)[:300]}")
    return out


# ------------------------------------------------------------------ icons

# What the product is made into says more than what is in it: "tomatensoep", "chips paprika".
_FORMS = {
    "soup": "soep bouillon bouillonblokjes maaltijd stamppot nasi bami lasagne ovenschotel curry verspakket maaltijdpakket",
    "jar": "saus pastasaus roomsaus tomatensaus sojasaus vissaus ketchup mayonaise mosterd pesto sambal jam honing pindakaas "
           "stroop hummus hoemoes currypasta kruidenpasta tomatenpuree dressing appelmoes kappertjes augurken tahin tahini "
           "kokosmelk tomatenblokjes sriracha tzatziki trassie harissa",
    "bottle": "olie olijfolie azijn siroop syrup melasse ketjap mirin",
    "drink": "thee koffie koffiebonen koffiepads oploskoffie sap wijn bier limonade cola frisdrank mineraalwater bruiswater water smoothie "
             "pilsener rum wodka likeur sherry port radler pilsner",
    "sweet": "chocolade melkchocolade hagelslag koek koekjes cake taart ijs roomijs snoep drop chocoladereep vla pudding suiker poedersuiker "
             "basterdsuiker biscuit",
    "bag": "chips lays croky pringles doritos crackers popcorn nootjes meel bloem tarwebloem maizena bakpoeder zuiveringszout bladerdeeg gist paneermeel panko muesli granola havermout",
    "spice": "paprikapoeder korianderpoeder kerriepoeder currypoeder chilipoeder gemberpoeder knoflookpoeder uienpoeder kruidenmix gemalen strooier peperkorrels zout zeezout zaad kaneel komijn ketoembar kurkuma nootmuskaat cajun "
             "chilivlokken oregano tijm laurier vriesdroog",
}
_THINGS = {
    "carrot": "wortel wortelen worteltjes winterpeen peen groente roerbakgroente wokgroente pastinaak biet bieten knolselderij radijs courgette aubergine komkommer pompoen venkel mais maiskorrels "
              "champignon champignons paddenstoelen shiitake oesterzwam kastanjechampignons",
    "leaf": "sla kropsla tauge spinazie paksoi andijvie rucola veldsla boerenkool kool spitskool ijsbergsla witlof prei broccoli bloemkool bleekselderij "
            "basilicum peterselie koriander munt bieslook dille rozemarijn salie citroengras bosui",
    "onion": "ui uien sjalot sjalotten knoflook",
    "pepper": "paprika peper pepers rawit jalapeno puntpaprika chilipeper",
    "tomato": "tomaat tomaten trostomaten cherrytomaten",
    "potato": "aardappel aardappelen krieltjes friet",
    "apple": "appel appels peer peren mango banaan bananen aardbei aardbeien druiven framboos frambozen perzik ananas kiwi bessen fruit avocado elstar conference granaatappel dadels rozijnen vijgen",
    "citrus": "citroen citroenen limoen limoenen sinaasappel sinaasappels mandarijn mandarijnen grapefruit",
    "meat": "gehakt rundergehakt biefstuk rundvlees runderlappen bacon pancetta varkenshaas varkensvlees spek spekblokjes ham worst rookworst salami "
            "chorizo entrecote lamsvlees shoarma",
    "chicken": "kip kipfilet kipdijfilet kipdij kippendij kippenbouten kalkoen kalkoenfilet eendenbout eendenborst",
    "fish": "vis zalm zalmfilet tonijn kabeljauw haring makreel garnalen garnaal mosselen forel pangasius",
    "egg": "ei eieren",
    "cheese": "kaas mozzarella parmigiano feta geitenkaas roomkaas mascarpone ricotta burrata halloumi gruyere cheddar",
    "milk": "melk karnemelk kookroom slagroom room yoghurt kwark roomboter boter margarine skyr fraiche",
    "bread": "brood broodje broodjes stokbrood wrap wraps tortilla tortillas naan naanbrood pita bagel croissant ciabatta focaccia",
    "bowl": "rijst basmatirijst risotto couscous quinoa bulgur noedels noodles mie pasta spaghetti macaroni penne tagliatelle gnocchi fusilli orecchiette rigatoni",
    "beans": "bonen kikkererwten linzen erwten doperwten sperziebonen peultjes edamame noten amandelen walnoten cashewnoten pindas pistaches pijnboompitten pompoenpitten kidneybonen",
    "block": "tofu tempeh seitan",
}
ICONS = (GENERAL, *_FORMS, *_THINGS)

_LOOKUP = {stem(words(w)[0]): icon for table in (_THINGS, _FORMS) for icon, names in table.items() for w in names.split()}
_CUTS = frozenset(stem(w) for w in "reepjes blokjes filet plakjes plakken schijfjes partjes stukjes puree gesneden".split())
# not food, or food nobody cooks with: no icon that suggests otherwise
_OTHER = frozenset(stem(w) for w in (
    "wasmiddel wasverzachter afwasmiddel allesreiniger schoonmaakazijn schuurmiddel vaatwaszout zeep handzeep douchegel douche "
    "shampoo conditioner tandpasta deodorant luiers luierbroekjes kaars toiletblok toiletpapier luchtverfrisser pers mes pan "
    "schaal stamper hond kat hondenvoer kattenvoer whiskas sheba felix olvarit knijpfruit neusspray tabletten vitamine pampers"
).split())
_NOT_FOOD_SIZE = re.compile(r"wasbeurten|rollen|meter|tabletten", re.IGNORECASE)
_ADDITION = {"met", "voor", "in", "op", "zonder", "van"}
_SAYS_NOTHING = {stem("gezouten"), stem("ongezouten")}
_FAT = re.compile(r"\b[2-7]\d\+")  # "jong 48+": cheese, also when it says komijn
_BABY = re.compile(r"\b\d+m\+?", re.IGNORECASE)  # "8m+"


def _word_icon(word: str) -> str | None:
    """The icon of a word, or of the known word it ends in ("basmatirijst"); or starts with, when
    only a cut follows ("kipdijfiletreepjes")."""
    if word in _LOOKUP:
        return _LOOKUP[word]
    for at in range(1, len(word) - 2):
        if word[at:] in _LOOKUP and len(word) - at > 3:
            return _LOOKUP[word[at:]]
        if word[at:] in _CUTS and word[:at] in _LOOKUP:
            return _LOOKUP[word[:at]]
    return None


def icon_of(name: str, size: str = "") -> str:
    """One of ICONS for a product name."""
    if _BABY.search(name):
        return GENERAL
    if _FAT.search(name):
        return "cheese"
    kept: list[str] = []
    drink = False
    for word in words(re.sub(r"\d+(?:[.,]\d+)?% \S+", " ", name)):  # "0% suiker"
        if word in _ADDITION and kept:
            break  # "gehakt met ui"
        kept.append(stem(word))
        drink = drink or word.endswith(("thee", "sap"))  # too short for _word_icon
    if _NOT_FOOD_SIZE.search(size) or any(w in _OTHER or any(len(o) > 3 and w.endswith(o) for o in _OTHER) for w in kept):
        return GENERAL
    if stem("peper") in kept and {stem("zwarte"), stem("witte"), stem("gemalen")} & set(kept):
        return "spice"
    if stem("tamarinde") in kept or stem("miso") in kept:
        return "jar"  # "miso pasta" is not pasta
    if drink:
        return "drink"
    hits = [icon for word in kept if word not in _SAYS_NOTHING and (icon := _word_icon(word))]
    return next((icon for icon in hits if icon in _FORMS), hits[0] if hits else GENERAL)
