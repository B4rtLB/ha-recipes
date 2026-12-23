"""Albert Heijn's products: reading the downloaded list, pack sizes, and the search.

Pure Python (tested in dev/test_parser.py). The list is the public one of the Checkjebon project
(MIT): names, sizes and prices, no categories. So whether a product is the plain ingredient has
to come from its name. The lesson of the old weekly offers: a product that merely contains the
ingredient's word is often something else (knoflooksaus is not knoflook).
"""

from __future__ import annotations

import json
import re
from typing import Any
import unicodedata

MIN_PRODUCTS = 5000  # fewer than this is a broken download
SHORTLIST = 12

# ------------------------------------------------------------------ the download

_ID = re.compile(r"^wi(\d{1,9})(?:/|$)")


def read_products(raw: bytes, minimum: int = MIN_PRODUCTS) -> list[list[Any]]:
    """[[id, name, size, price], ...] of Albert Heijn; ValueError when the file can't be right."""
    try:
        shops = json.loads(raw)
    except ValueError as err:
        raise ValueError("The product list is not valid JSON") from err
    shop = next((s for s in shops if isinstance(s, dict) and s.get("n") == "ah"), None) if isinstance(shops, list) else None
    if shop is None or not isinstance(shop.get("d"), list):
        raise ValueError("The product list has no Albert Heijn")
    found: dict[int, list[Any]] = {}
    for row in shop["d"]:
        if not isinstance(row, dict):
            continue
        name, link, price = row.get("n"), row.get("l"), row.get("p")
        match = _ID.match(link) if isinstance(link, str) else None
        if not match or not isinstance(name, str) or not name.strip():
            continue
        price = float(price) if isinstance(price, (int, float)) and not isinstance(price, bool) and price > 0 else None
        found[int(match.group(1))] = [int(match.group(1)), " ".join(name.split()), str(row.get("s") or "").strip(), price]
    if len(found) < minimum:
        raise ValueError(f"The product list has only {len(found)} Albert Heijn products")
    return list(found.values())


# ------------------------------------------------------------------ pack sizes

# unit word -> (kind, factor to g, ml or pieces)
_SIZE_UNITS = {
    "mg": ("g", 0.001), "g": ("g", 1), "gr": ("g", 1), "gram": ("g", 1),
    "kg": ("g", 1000), "kilo": ("g", 1000), "kilogram": ("g", 1000),
    "ml": ("ml", 1), "cl": ("ml", 10), "dl": ("ml", 100),
    "l": ("ml", 1000), "lt": ("ml", 1000), "ltr": ("ml", 1000), "liter": ("ml", 1000),
    "st": ("count", 1), "stuk": ("count", 1), "stuks": ("count", 1),
    "bos": ("count", 1), "bosje": ("count", 1), "bosjes": ("count", 1), "krop": ("count", 1),
}
_WORDS = "|".join(sorted(_SIZE_UNITS, key=len, reverse=True))
_N = r"\d+(?:[.,]\d+)?"
_SIZE = re.compile(
    rf"(?P<ca>ca\.?\s*)?(?:(?P<n>\d+)\s*[x×]\s*)?(?P<q>{_N})\s*(?P<u>{_WORDS})\.?", re.IGNORECASE
)
_PER = re.compile(rf"(?P<loose>los\s+)?per\s+(?:(?P<q>{_N})\s*)?(?P<u>{_WORDS})", re.IGNORECASE)


def parse_size(text: str | None) -> dict[str, Any] | None:
    """What one pack holds: {"kind": "g" | "ml" | "count", "amount", "packs", "about", "loose"}.

    "6 x 0,33 l" is 1980 ml in 6 packs. "about": the size says "ca.". "loose": sold by weight, so
    how the shop counts "1" is unknown. None when the size is not understood (wash loads, meal
    kits for 2 persons, rolls).
    """
    text = " ".join(str(text or "").split())
    if match := _SIZE.fullmatch(text):
        packs = int(match.group("n") or 1)
        about, loose = bool(match.group("ca")), False
    elif match := _PER.fullmatch(text):
        packs, about = 1, False
        loose = bool(match.group("loose")) or _SIZE_UNITS[match.group("u").lower()][0] != "count"
    else:
        return None
    kind, factor = _SIZE_UNITS[match.group("u").lower()]
    amount = round(float((match.group("q") or "1").replace(",", ".")) * factor * packs, 3)
    if amount <= 0:
        return None
    return {"kind": kind, "amount": amount, "packs": packs, "about": about, "loose": loose}


# ------------------------------------------------------------------ words

_IRREGULAR = {"eieren": "ei", "eier": "ei", "eitje": "ei", "eitjes": "ei", "uitje": "ui", "uitjes": "ui"}


def words(text: str) -> list[str]:
    """Lower-case words without accents; "paprika's" is one word."""
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    plain = re.sub(r"(?<=[a-z]{3})(?:eieren|eitjes)\b", " eieren", re.sub(r"['’`]", "", plain))  # scharreleieren
    return re.findall(r"[a-z0-9%]+", plain)


def stem(word: str) -> str:
    """A rough Dutch stem, only for comparing words with each other: tomaten / tomaat, uien / ui."""
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    was = None
    while word != was and len(word) > 3:
        was = word
        word = re.sub(r"(?<=[a-z]{3})(?:tjes|tje|jes|je)$", "", word)
        word = re.sub(r"(?<=[a-z]{3})(?<![aeou][aeiou])(?<!ij)(?<!s)s$", "", word)
        word = re.sub(r"(?<=[a-z]{2})en$|(?<=[a-z]{3})e$", "", word)
    word = re.sub(r"([bcdfgklmnprst])\1$", r"\1", word)
    word = re.sub(r"([aeou])\1", r"\1", word)
    return re.sub(r"z$", "s", re.sub(r"v$", "f", word))


# ------------------------------------------------------------------ search

# Words that don't make a product something else.
_PLAIN = frozenset(stem(w) for w in (
    "ah biologisch bio biologische vers verse los losse scharrel naturel fijn fijne grof grove hele heel "
    "gemalen gesneden grootverpakking houdbaar houdbare klein kleine groot grote mild milde extra nederlandse "
    "hollandse huismerk vrije uitloop ongezouten gezouten blik pot diepvries basic voordeel voordeelverpakking fairtrade original stuk stuks zak net tros bos"
).split())
# What comes after these is an addition: "gehakt met ui", "mix voor nasi".
_ADDITION = {"met", "voor", "in", "op", "zonder", "a"}
# The product is a dish, a snack, a drink or not food at all, unless you searched for it.
_MADE = frozenset(stem(w) for w in (
    "saus soep chips snack snacks maaltijd maaltijdsalade salade pizza quiche lasagne burger burgers wrap wraps "
    "broodje brood bagel croissant koek koeken koekjes cake taart gebak ijs sorbetijs pudding vla toetje dessert "
    "jam fruitspread spritsen kanos bruiswater mineraalwater water aroma smaakmaker "
    "popcorn sticks stengels hagelslag biscuit roomijs eiwitreep mueslireep lays pringles croky tuc doritos rauwkost "
    "drop snoep chocolade reep repen thee koffie limonade siroop frisdrank drink sap smoothie shot shots shake "
    "energy cola bier wijn likeur cocktail mocktail radler babyvoeding knijpfruit ontbijtpap fruithapje olvarit "
    "kruidenmix mix maaltijdmix pakket verspakket kant spread dip dressing crackers toast melbatoast croutons "
    "noten borrelnoten nootjes kroket kroketten balletjes gyoza loempia bitterballen shampoo douche zeep creme "
    "wasmiddel wasverzachter wasparfum reiniger allesreiniger schuurmiddel afwasmiddel luchtverfrisser geurkaars "
    "kaars hondenvoer kattenvoer hond kat brokjes tandpasta deodorant mes pers schaal pan bakje capsules tabletten"
).split())
_NOT_FOOD_SIZE = re.compile(r"wasbeurten|rollen|meter|tabletten|\bpers", re.IGNORECASE)


class Index:
    """Search over the products: made once per download (blocking, about half a second)."""

    def __init__(self, products: list[list[Any]]) -> None:
        self.products = {p[0]: p for p in products}
        self._stems: dict[int, list[str]] = {}
        self._where: dict[str, set[int]] = {}
        for pid, name, _size, _price in products:
            stems = [stem(w) for w in words(name)]
            self._stems[pid] = stems
            # "basmati rijst" also as one word, for the search word "basmatirijst"
            for word in {*stems, *(a + b for a, b in zip(stems, stems[1:], strict=False))}:
                self._where.setdefault(word, set()).add(pid)

    def get(self, pid: Any) -> list[Any] | None:
        """[id, name, size, price] or None."""
        return self.products.get(pid)

    def _matches(self, word: str) -> dict[int, float]:
        """Products having this word, and how well: as a word, as the last part of a longer one
        (basmatirijst is rijst), or as its first part (knoflooksaus is not knoflook)."""
        out: dict[int, float] = {}
        for known, pids in self._where.items():
            if known == word:
                score = 10.0
            elif len(word) >= 4 and known.endswith(word):
                score = 7.0
            elif len(word) >= 3 and known.startswith(word):
                score = 2.0
            else:
                continue
            for pid in pids:
                out[pid] = max(out.get(pid, 0), score)
        return out

    def _plainness(self, pid: int, term: list[str]) -> float:
        """Points off for everything in the name besides the search word."""
        stems = self._stems[pid]
        at = [i for i, w in enumerate(stems) if any(w == t or w.endswith(t) or t.endswith(w) for t in term)]
        first, last = (at[0], at[-1]) if at else (0, 0)
        off = 0.0
        for i, word in enumerate(stems):
            if i in at or word in _PLAIN:
                continue
            if word in _MADE or any(len(m) > 3 and word.endswith(m) for m in _MADE):
                off += 6
            elif i > last:
                off += 2  # after it: a flavour or a form ("kipdij doner")
            else:
                off += 1  # before it: mostly the brand
        raw = words(self.products[pid][1])
        if any(w in _ADDITION for w in raw[:first]):
            off += 6
        if _NOT_FOOD_SIZE.search(self.products[pid][2]):
            off += 8
        return off

    def search(self, terms: list[str], limit: int = SHORTLIST) -> list[int]:
        """Product IDs for these search words, the plainest first. A product has to have every
        word of a term; the terms are tried in order, an earlier one counts for more."""
        best: dict[int, float] = {}
        for rank, term in enumerate(terms):
            stems = [stem(w) for w in words(term)]
            if not stems:
                continue
            tries = [stems] if len(stems) == 1 else [stems, ["".join(stems)]]
            for parts in tries:
                found = [self._matches(p) for p in parts]
                for pid in set.intersection(*(set(f) for f in found)):
                    score = sum(f[pid] for f in found) / len(found) - self._plainness(pid, parts) - 1.5 * rank
                    best[pid] = max(best.get(pid, -99), score)
        order = sorted(best, key=lambda pid: (-best[pid], len(self.products[pid][1]), self.products[pid][3] or 1e9))
        # a few sizes of the same product are enough
        out: list[int] = []
        same: dict[str, int] = {}
        for pid in order:
            name = self.products[pid][1].lower()
            same[name] = same.get(name, 0) + 1
            if same[name] <= 4:
                out.append(pid)
            if len(out) == limit:
                break
        return out
