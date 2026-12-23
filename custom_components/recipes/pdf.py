"""A recipe as a PDF in the style of the app, to share with others.

Pure Python plus Pillow (for the picture), no Home Assistant imports. The PDF is
written by hand with the built-in Helvetica fonts, so there is no PDF library
and no font file to ship; text stays selectable and links stay tappable.
Personal things (rating, own notes, developer data) are never included.
"""

from __future__ import annotations

import colorsys
import io
import math
import re
import unicodedata
import zlib
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from PIL import Image, ImageOps

# a phone-shaped page, so it reads like the app without zooming
W, H, M = 390.0, 844.0, 22.0
CW = W - 2 * M
HERO_H = 430.0
TOP, BOTTOM = 40.0, 36.0

WHITE = (1, 1, 1)
GREY = (0.60, 0.60, 0.63)
DIM = (0.40, 0.40, 0.42)
ACCENT = (0.98, 0.176, 0.282)
ELEV = (0.11, 0.11, 0.118)
ELEV2 = (0.173, 0.173, 0.18)
SEP = (0.20, 0.20, 0.21)

PLATFORM = {"tiktok": "TikTok", "instagram": "Instagram", "youtube": "YouTube"}
PLURAL = {u: u + "s" for u in ("clove", "can", "slice", "sprig", "stalk", "piece", "handful", "cup", "sheet", "packet", "jar", "tin")}
PLURAL.update({"bunch": "bunches", "pinch": "pinches", "leaf": "leaves"})
FRACTIONS = [(0.125, "⅛"), (0.25, "¼"), (0.333, "⅓"), (0.5, "½"), (0.667, "⅔"), (0.75, "¾")]

# ------------------------------------------------------------------ text

# Helvetica advance widths (1/1000 em) for ASCII 32..126
_REGULAR = [int(x) for x in (
    "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 "
    "1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 "
    "333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584").split()]
_BOLD = [int(x) for x in (
    "278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 "
    "975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 "
    "333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584").split()]
_SPECIAL = {"€": (556, 556), "–": (556, 556), "—": (1000, 1000), "•": (350, 350), "·": (278, 278), "°": (400, 400),
            "½": (834, 834), "¼": (834, 834), "¾": (834, 834), "‘": (222, 278), "’": (222, 278), "“": (333, 500),
            "”": (333, 500), "…": (1000, 1000), "×": (584, 584), "ß": (611, 611), "æ": (889, 889), "ø": (611, 611)}
_REPLACE = {"⅓": "1/3", "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8", "⅕": "1/5", "→": "->", "≈": "~",
            "−": "-", "‐": "-", "‑": "-", "⁄": "/"}


def clean(text: Any) -> str:
    """Only characters the built-in fonts can show (Windows-1252); emoji and the like are dropped."""
    s = unicodedata.normalize("NFC", str(text or ""))
    s = re.sub(r"(?<=\d)(?=[⅓⅔⅛⅜⅝⅞⅕])", " ", s)
    out = []
    for c in s:
        c = _REPLACE.get(c, c)
        if c.isspace():
            out.append(" ")
            continue
        try:
            c.encode("cp1252")
        except UnicodeEncodeError:
            c = "".join(x for x in unicodedata.normalize("NFKD", c) if x.isascii() and x.isprintable())
        if c and ord(c[0]) >= 32:
            out.append(c)
    return re.sub(r" {2,}", " ", "".join(out)).strip()


def width(text: str, size: float, bold: bool = False) -> float:
    """Width of cleaned text in points."""
    table, total = (_BOLD if bold else _REGULAR), 0
    for c in text:
        if 32 <= ord(c) <= 126:
            total += table[ord(c) - 32]
        elif c in _SPECIAL:
            total += _SPECIAL[c][bold]
        else:
            base = unicodedata.normalize("NFKD", c)[0]
            total += table[ord(base) - 32] if 32 <= ord(base) <= 126 else 556
    return total * size / 1000


def wrap(runs: list[tuple[str, float, bool, tuple]], max_w: float) -> list[list[tuple]]:
    """Wrap styled runs (text, size, bold, colour) into lines of (x, text, size, bold, colour)."""
    lines: list[list[tuple]] = [[]]
    x, space = 0.0, 0.0
    for text, size, bold, colour in runs:
        text = str(text or "")
        glued = bool(text) and text[0] in ",.;:"
        for i, word in enumerate(clean(text).split(" ")):
            if not word:
                continue
            gap = 0.0 if (glued and i == 0) or not lines[-1] else space
            w = width(word, size, bold)
            if lines[-1] and x + gap + w > max_w:
                lines.append([])
                x, gap = 0.0, 0.0
            while w > max_w and len(word) > 1:  # a single very long word
                cut = len(word) - 1
                while cut > 1 and width(word[:cut], size, bold) > max_w:
                    cut -= 1
                lines[-1].append((0.0, word[:cut], size, bold, colour))
                lines.append([])
                word = word[cut:]
                w, x, gap = width(word, size, bold), 0.0, 0.0
            lines[-1].append((x + gap, word, size, bold, colour))
            x += gap + w
            space = width(" ", size, bold)
    return [line for line in lines if line]


# ------------------------------------------------------------------ amounts (same rules as the app)


def js_round(x: float) -> int:
    """Math.round in JavaScript: halves go up (Python's round() goes to the even number)."""
    whole = math.floor(x)
    return whole + 1 if x - whole >= 0.5 else whole


def format_qty(q: float | None, unit: str | None) -> str:
    """Same rule as formatQty in app.js; dev/golden/amounts.json is run against both."""
    if q is None:
        return ""
    u = (unit or "").lower()

    def num(value: float) -> str:
        return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")

    if u in ("g", "ml"):
        if q >= 100:
            return str(js_round(q / 5) * 5)
        if q >= 10:
            return str(js_round(q))
        return num(js_round(q * 10) / 10)
    if u in ("kg", "l"):
        return num(js_round(q * 100) / 100)
    whole = math.floor(q)
    frac = q - whole
    if frac < 0.06:
        return str(whole) if whole else (num(js_round(q * 100) / 100) if q > 0 else "0")
    if frac > 0.94:
        return str(whole + 1)
    best = min(FRACTIONS, key=lambda f: abs(f[0] - frac))
    if abs(best[0] - frac) < 0.06:
        return f"{whole or ''}{best[1]}"
    return num(js_round(q * 10) / 10)


def minutes_label(minutes: Any) -> str:
    if not minutes:
        return ""
    minutes = int(minutes)
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    return f"{h} h {m} min" if m else f"{h} h"


def seconds_label(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} sec"
    if seconds % 60:
        return f"{seconds // 60} min {seconds % 60} sec"
    return minutes_label(seconds // 60)


def source_url(recipe: dict[str, Any]) -> str | None:
    """The link to the original, without the sharer's tracking parameters."""
    src = recipe.get("source") or {}
    url = str(src.get("url_canonical") or src.get("url") or "")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    if src.get("platform") in ("tiktok", "instagram"):
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    elif parts.query:
        keep = [p for p in parts.query.split("&") if not re.match(r"(?i)(utm_[a-z]+|fbclid|gclid|igsh|igshid|si)=", p)]
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, "&".join(keep), parts.fragment))
    return url


# ------------------------------------------------------------------ picture


def _hero(image: bytes | None, title: str) -> tuple[bytes, int, int]:
    """The top picture as JPEG, cropped like the app and faded into the black page."""
    size = (int(W * 2.5), int(HERO_H * 2.5))
    pic = None
    if image:
        try:
            pic = ImageOps.exif_transpose(Image.open(io.BytesIO(image))).convert("RGB")
            pic = ImageOps.fit(pic, size, Image.Resampling.LANCZOS)
        except (OSError, ValueError, Image.DecompressionBombError):
            pic = None
    if pic is None:  # generated artwork, coloured by the title like in the app
        h = 2166136261
        for c in title or "?":
            h = ((h ^ ord(c)) * 16777619) & 0xFFFFFFFF
        a = h % 360
        b = (a + 35 + (h >> 9) % 60) % 360
        colours = [tuple(int(v * 255) for v in colorsys.hls_to_rgb(hue / 360, light, 0.75)) for hue, light in ((a, 0.55), (b, 0.28))]
        # a diagonal ramp: rotate a big one and cut out the middle, so no empty corners show
        mask = Image.linear_gradient("L").resize((512, 512)).rotate(35).crop((106, 106, 406, 406)).resize(size)
        pic = Image.composite(Image.new("RGB", size, colours[1]), Image.new("RGB", size, colours[0]), mask)
    # dark enough behind the title and tags (about three quarters down) on any picture
    start, end = int(size[1] * 0.42), size[1] - 4
    ramp = bytes(0 if y < start else int(255 * min(1.0, (y - start) / (end - start)) ** 0.9) for y in range(size[1]))
    fade = Image.frombytes("L", (1, size[1]), ramp).resize(size)
    pic = Image.composite(Image.new("RGB", size, (0, 0, 0)), pic, fade)
    out = io.BytesIO()
    pic.save(out, "JPEG", quality=84, optimize=True)
    return out.getvalue(), size[0], size[1]


# ------------------------------------------------------------------ drawing


def _n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".") or "0"


def _string(text: str) -> bytes:
    return b"(" + text.encode("cp1252", "ignore").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


class Canvas:
    """Pages with a top-left origin; ``y`` is the cursor on the current page."""

    def __init__(self) -> None:
        self.pages: list[tuple[list[bytes], list[tuple]]] = []
        self.new_page()

    def new_page(self) -> None:
        self.pages.append(([], []))
        self.y = TOP
        self.rect(0, 0, W, H, (0, 0, 0))

    def ensure(self, height: float) -> None:
        if self.y + height > H - BOTTOM:
            self.new_page()

    def op(self, code: str | bytes) -> None:
        self.pages[-1][0].append(code.encode() if isinstance(code, str) else code)

    def link(self, x: float, y: float, w: float, h: float, url: str) -> None:
        self.pages[-1][1].append((x, H - y - h, x + w, H - y, url))

    def _paint(self, path: str, fill: tuple | None, stroke: tuple | None, line: float) -> None:
        code = ""
        if fill:
            code += " ".join(map(_n, fill)) + " rg "
        if stroke:
            code += " ".join(map(_n, stroke)) + f" RG {_n(line)} w "
        self.op(code + path + (" B" if fill and stroke else " f" if fill else " S"))

    def rect(self, x, y, w, h, fill=None, stroke=None, radius: float = 0, line: float = 0.7) -> None:
        y0, y1, x1, r = H - y - h, H - y, x + w, min(radius, w / 2, h / 2)
        if not r:
            path = f"{_n(x)} {_n(y0)} {_n(w)} {_n(h)} re"
        else:
            k = r * 0.4477
            path = " ".join([
                f"{_n(x + r)} {_n(y0)} m {_n(x1 - r)} {_n(y0)} l",
                f"{_n(x1 - k)} {_n(y0)} {_n(x1)} {_n(y0 + k)} {_n(x1)} {_n(y0 + r)} c {_n(x1)} {_n(y1 - r)} l",
                f"{_n(x1)} {_n(y1 - k)} {_n(x1 - k)} {_n(y1)} {_n(x1 - r)} {_n(y1)} c {_n(x + r)} {_n(y1)} l",
                f"{_n(x + k)} {_n(y1)} {_n(x)} {_n(y1 - k)} {_n(x)} {_n(y1 - r)} c {_n(x)} {_n(y0 + r)} l",
                f"{_n(x)} {_n(y0 + k)} {_n(x + k)} {_n(y0)} {_n(x + r)} {_n(y0)} c h",
            ])
        self._paint(path, fill, stroke, line)

    def triangle(self, x: float, y: float, size: float, colour: tuple) -> None:
        """A play symbol with its left edge at x, centred on y."""
        self._paint(f"{_n(x)} {_n(H - y + size / 2)} m {_n(x + size * 0.87)} {_n(H - y)} l {_n(x)} {_n(H - y - size / 2)} l h", colour, None, 0)

    def text(self, x: float, baseline: float, text: str, size: float, bold=False, colour=WHITE) -> None:
        self.op(b"BT /F%d %s Tf %s rg %s %s Td %s Tj ET" % (
            2 if bold else 1, _n(size).encode(), " ".join(map(_n, colour)).encode(),
            _n(x).encode(), _n(H - baseline).encode(), _string(text)))

    def line(self, x: float, baseline: float, parts: list[tuple]) -> None:
        for dx, word, size, bold, colour in parts:
            self.text(x + dx, baseline, word, size, bold, colour)

    def paragraph(self, runs, x: float, max_w: float, leading: float) -> None:
        """Wrapped text from the cursor down, continuing on a new page when needed."""
        for parts in wrap(runs, max_w):
            self.ensure(leading)
            self.line(x, self.y + leading * 0.74, parts)
            self.y += leading

    def build(self, title: str, jpeg: tuple[bytes, int, int]) -> bytes:
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        def stream(head: str, data: bytes) -> bytes:
            return f"<< {head} /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"

        add(b"<< /Type /Catalog /Pages 2 0 R >>")
        add(b"")  # the page tree, filled in below
        fonts = [add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{n} /Encoding /WinAnsiEncoding >>".encode())
                 for n in ("Helvetica", "Helvetica-Bold")]
        image = add(stream(f"/Type /XObject /Subtype /Image /Width {jpeg[1]} /Height {jpeg[2]} /ColorSpace /DeviceRGB "
                           "/BitsPerComponent 8 /Filter /DCTDecode", jpeg[0]))
        # see-through black for the play button on the picture
        alpha = add(b"<< /Type /ExtGState /ca 0.5 >>")
        resources = f"<< /Font << /F1 {fonts[0]} 0 R /F2 {fonts[1]} 0 R >> /XObject << /Hero {image} 0 R >> /ExtGState << /Half {alpha} 0 R >> >>"
        kids = []
        for ops, links in self.pages:
            content = add(stream("/Filter /FlateDecode", zlib.compress(b"\n".join(ops))))
            annots = []
            for x0, y0, x1, y1, url in links:
                uri = url.encode("ascii", "backslashreplace").replace(b"\\", b"%5C").replace(b"(", b"%28").replace(b")", b"%29")
                annots.append(add(b"<< /Type /Annot /Subtype /Link /Rect [%s] /Border [0 0 0] /A << /S /URI /URI (%s) >> >>" % (
                    " ".join(map(_n, (x0, y0, x1, y1))).encode(), uri)))
            kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_n(W)} {_n(H)}] /Resources {resources} "
                            f"/Contents {content} 0 R /Annots [{' '.join(f'{a} 0 R' for a in annots)}] >>".encode()))
        objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>".encode()
        info = add(b"<< /Title <FEFF" + title.encode("utf-16-be").hex().encode() + b"> >>")
        out = io.BytesIO()
        out.write(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, 1):
            offsets.append(out.tell())
            out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
        xref = out.tell()
        out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
        out.write("".join(f"{o:010d} 00000 n \n" for o in offsets).encode())
        out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
        return out.getvalue()


# ------------------------------------------------------------------ the recipe


_VULGAR = {"½": 1 / 2, "⅓": 1 / 3, "⅔": 2 / 3, "¼": 1 / 4, "¾": 3 / 4, "⅕": 1 / 5, "⅖": 2 / 5, "⅗": 3 / 5,
           "⅘": 4 / 5, "⅙": 1 / 6, "⅚": 5 / 6, "⅛": 1 / 8, "⅜": 3 / 8, "⅝": 5 / 8, "⅞": 7 / 8}
_V = "".join(_VULGAR)
_NUMBER = re.compile(rf"(?:\d+\s+)?\d+\s*/\s*\d+|\d*\s?[{_V}]|\d+(?:[.,]\d+)?")


def _value(token: str) -> float:
    """Value of "1½", "1 1/2", "3/4" or "1,5"."""
    token = token.strip()
    if token[-1] in _VULGAR:
        return float(token[:-1].strip() or 0) + _VULGAR[token[-1]]
    if "/" in token:
        head, _, bottom = token.partition("/")
        *whole, top = head.split()
        return float(whole[0] if whole else 0) + float(top) / max(float(bottom), 1)
    return float(token.replace(",", "."))


def scale_original(text: str, factor: float) -> str:
    """The amount as the source wrote it ("1½ cups"), scaled; same rule as scaleOriginal in app.js."""
    if factor == 1:
        return text

    def scaled(match: re.Match[str]) -> str:
        space = " " if match.group(0)[:1].isspace() else ""
        return space + format_qty(_value(match.group(0)) * factor, None)

    return _NUMBER.sub(scaled, text)


_PART_BEFORE = re.compile(
    r"(?:\b(?:half|rest|remaining|remainder|some|part|quarter|third|helft|overige|resterende|deel|kwart|derde|beetje|wat)"
    r"(?:\s+(?:of|van))?(?:\s+(?:the|de|het))?"
    r"|\d\s*(?:g|kg|ml|l|tsp|tbsp|el|tl)?(?:\s+(?:of|van))?(?:\s+(?:the|de|het))?)\s*$",
    re.IGNORECASE,
)


# "into each bowl": the listed total is not what goes into one
_PER_PORTION = re.compile(
    r"\b(?:each|every|per|divide\w*|elke?|iedere?)\b(?:\s+[\w-]+){0,2}?\s+"
    r"(?:bowls?|plates?|servings?|persons?|portions?|glass(?:es)?|kom(?:men|metjes?)?|bord(?:en|jes?)?|glaz(?:en)|glas|porties?|personen|persoon)\b"
    r"|\bdivid(?:e|ed|ing)\b|\bverde(?:el|eld|len)\b",
    re.IGNORECASE,
)


def _sentence_at(text: str, at: int) -> str:
    start = max(0, *(text.rfind(mark, 0, at + len(mark)) + 1 for mark in (". ", "! ", "? ")))
    stop = re.search(r"[.!?](?:\s|$)", text[at:])
    return text[start : at + stop.start() if stop else len(text)]


def _low(value: Any) -> str:
    return str(value or "").strip().lower()


def amount_text(item: dict[str, Any], factor: float, units: str) -> str:
    """"4 tbsp", as in the ingredient list."""
    if units == "original" and item.get("original"):
        return scale_original(item["original"], factor)
    if item.get("qty") is None:
        return ""
    unit = item.get("unit")
    qty = format_qty(item["qty"] * factor, unit)
    if item.get("qty_max") is not None:
        qty += "–" + format_qty(item["qty_max"] * factor, unit)
    if unit:
        amount = (item.get("qty_max") or item["qty"]) * factor
        qty += " " + (PLURAL.get(unit, unit) if amount > 1 else unit)
    return qty


def _linked_item(recipe: dict[str, Any], use: dict[str, Any]) -> dict[str, Any] | None:
    found = [
        (group, item)
        for group in recipe.get("ingredient_groups") or []
        for item in group.get("items") or []
        if _low(item.get("name")) == _low(use.get("name"))
    ]
    in_group = [pair for pair in found if _low(pair[0].get("name")) == _low(use.get("group"))]
    found = in_group or found
    return found[0][1] if len(found) == 1 else None


def step_texts(recipe: dict[str, Any], factor: float, units: str) -> list[str]:
    """Step texts with the amount behind each linked ingredient; same rules as stepTexts in app.js."""
    steps = recipe.get("steps") or []
    # an ingredient linked in two different steps would be counted twice: show it in neither
    seen: dict[int, int] = {}
    block = -1
    for step in steps:
        if not (step.get("alt") and block >= 0):
            block += 1
        for use in step.get("uses") or []:
            if (item := _linked_item(recipe, use)) is not None:
                seen[id(item)] = block if seen.get(id(item), block) == block else -1

    texts = []
    for step in steps:
        text = str(step.get("text") or "")
        found: list[tuple[int, int, str]] = []
        for use in step.get("uses") or []:
            item = _linked_item(recipe, use)
            if item is None or item.get("qty") is None or seen.get(id(item)) == -1:
                continue
            match = re.search(rf"(?<![^\W_]){re.escape(use['as'])}(?![^\W_])", text, re.IGNORECASE)
            if not match or _PART_BEFORE.search(text[: match.start()]) or _PER_PORTION.search(_sentence_at(text, match.start())):
                continue
            start, end = match.span()
            if text[end:].lstrip().startswith("(") or any(start < b and end > a for a, b, _ in found):
                continue
            found.append((start, end, amount_text(item, factor, units)))
        for _, end, amount in sorted(found, key=lambda f: f[1], reverse=True):
            text = f"{text[:end]} ({amount}){text[end:]}"
        texts.append(text)
    return texts


def step_numbers(steps: list[dict[str, Any]]) -> list[str]:
    """1, 2, 3A, 3B, 4: a step with "alt" is another way of doing the one before it."""
    blocks: list[list[dict[str, Any]]] = []
    for step in steps:
        if step.get("alt") and blocks:
            blocks[-1].append(step)
        else:
            blocks.append([step])
    return [
        f"{number}{'ABCDEFGH'[i % 8] if len(block) > 1 else ''}"
        for number, block in enumerate(blocks, 1)
        for i in range(len(block))
    ]


def recipe_pdf(
    recipe: dict[str, Any], image: bytes | None = None, servings: int | None = None, units: str = "metric"
) -> bytes:
    """The recipe as PDF bytes; amounts are scaled to ``servings`` like in the app.

    ``units="original"`` writes the source's cups and ounces where there are any. Alternative
    steps are all printed (5A, 5B). Never your own tips, notes or rating.
    """
    title = str(recipe.get("title") or "Recipe")
    base = recipe.get("servings") or None
    wanted = servings if base and servings else base
    factor = wanted / base if base else 1
    shown = f"{wanted:g}" if wanted else ""  # stored as 4.0, shown as 4
    url = source_url(recipe)
    src = recipe.get("source") or {}
    has_video = bool((recipe.get("media") or {}).get("video")) or src.get("platform") in PLATFORM

    pdf = Canvas()
    hero = _hero(image, title)
    pdf.op(f"q {_n(W)} 0 0 {_n(HERO_H)} 0 {_n(H - HERO_H)} cm /Hero Do Q")
    if url:
        pdf.link(0, 0, W, HERO_H - 90, url)
        if has_video:
            cx, cy = W / 2, HERO_H * 0.42
            pdf.op("q /Half gs")
            pdf.rect(cx - 33, cy - 33, 66, 66, (0, 0, 0), radius=33)
            pdf.op("Q")
            pdf.triangle(cx - 9, cy, 26, WHITE)

    # title block, overlapping the faded bottom of the picture like in the app
    heading = wrap([(title, 28, True, WHITE)], CW)
    tags = clean("  ·  ".join({"MiddleEastern": "Middle Eastern", "MealPrep": "Meal Prep"}.get(t, t) for t in (recipe.get("tags") or [])[:3]).upper())
    pdf.y = HERO_H - 14 - 31 * len(heading) - (18 if tags else 0)
    if tags:
        pdf.text(M, pdf.y + 9, tags, 10.5, True, ACCENT)
        pdf.y += 18
    for parts in heading:
        pdf.line(M, pdf.y + 24, parts)
        pdf.y += 31
    pdf.y += 8
    if recipe.get("description"):
        pdf.paragraph([(recipe["description"], 13.5, False, GREY)], M, CW, 19)

    facts = []
    for label, key in (("Total", "total_min"), ("Prep", "prep_min"), ("Cook", "cook_min")):
        if recipe.get(key):
            facts.append((label, minutes_label(recipe[key]) + (" est." if label == "Total" and recipe.get("estimated") else "")))
    if recipe.get("servings_text") and factor == 1:
        facts.append(("Makes", clean(recipe["servings_text"])))
    elif wanted:
        facts.append(("Serves", shown))
    if facts:
        pdf.y += 12
        pdf.ensure(46)
        gap = 7.0
        tile = (CW - gap * (len(facts) - 1)) / len(facts)
        for i, (label, value) in enumerate(facts):
            x = M + i * (tile + gap)
            pdf.rect(x, pdf.y, tile, 44, ELEV, SEP, 13)
            pdf.text(x + 10, pdf.y + 17, label.upper(), 8, True, GREY)
            size = 12.5
            while size > 7 and width(value, size, True) > tile - 18:
                size -= 0.5
            pdf.text(x + 10, pdf.y + 34, value, size, True)
        pdf.y += 44

    if url:
        pdf.y += 14
        pdf.ensure(66)
        label = "Watch the video" if has_video else "Open the original recipe"
        pdf.rect(M, pdf.y, CW, 44, ACCENT, radius=14)
        lw = width(label, 15, True) + (20 if has_video else 0)
        x = (W - lw) / 2
        if has_video:
            pdf.triangle(x, pdf.y + 22, 12, WHITE)
            x += 20
        pdf.text(x, pdf.y + 27.5, label, 15, True)
        pdf.link(M, pdf.y, CW, 44, url)
        pdf.y += 44
        host = urlsplit(url).netloc.removeprefix("www.")
        who = clean(src.get("author"))
        if who and src.get("platform") in PLATFORM:
            who = "@" + who.lstrip("@")
        source = " · ".join(filter(None, [PLATFORM.get(src.get("platform"), host), who]))
        lines = wrap([(source, 11, False, GREY)], CW)[:1]
        if lines:
            end = lines[0][-1]
            sw = end[0] + width(end[1], 11)
            pdf.line((W - sw) / 2, pdf.y + 17, lines[0])
            pdf.link((W - sw) / 2, pdf.y + 6, sw, 16, url)
            pdf.y += 22

    def heading_block(name: str, aside: str = "") -> None:
        pdf.y += 22
        pdf.ensure(90)  # never a heading alone at the bottom of a page
        pdf.text(M, pdf.y + 18, name, 20, True)
        if aside:
            pdf.text(W - M - width(aside, 11.5), pdf.y + 18, aside, 11.5, False, GREY)
        pdf.y += 28

    groups = [g for g in recipe.get("ingredient_groups") or [] if g.get("items")]
    if groups:
        heading_block("Ingredients", f"{shown} serving{'' if wanted == 1 else 's'}" if wanted else "")
        for group in groups:
            if group.get("name"):
                pdf.ensure(50)
                pdf.text(M, pdf.y + 18, clean(group["name"]).upper(), 10, True, ACCENT)
                pdf.y += 24
            for item in group["items"]:
                runs = []
                source_amount = units == "original" and item.get("original")
                if source_amount:
                    runs.append((scale_original(item["original"], factor), 13.5, True, WHITE))
                elif item.get("qty") is not None:
                    unit = item.get("unit")
                    qty = format_qty(item["qty"] * factor, unit)
                    if item.get("qty_max") is not None:
                        qty += "–" + format_qty(item["qty_max"] * factor, unit)
                    if unit:
                        amount = (item.get("qty_max") or item["qty"]) * factor
                        qty += " " + (PLURAL.get(unit, unit) if amount > 1 else unit)
                    runs.append((qty, 13.5, True, WHITE))
                runs.append((item.get("name"), 13.5, False, WHITE))
                if item.get("note"):
                    runs.append((f", {item['note']}", 13.5, False, GREY))
                if source_amount and item.get("qty") is not None:
                    unit = item.get("unit")
                    runs.append((f"{format_qty(item['qty'] * factor, unit)} {unit or ''}".strip(), 10.5, False, DIM))
                elif item.get("original") and factor == 1:
                    runs.append((item["original"], 10.5, False, DIM))
                lines = wrap(runs, CW - 28)
                height = 18 * len(lines) + 14
                pdf.ensure(min(height, 200))
                pdf.rect(M, pdf.y + 8.5, 15, 15, stroke=DIM, radius=7.5, line=1)
                pdf.y += 7
                for parts in lines:
                    pdf.ensure(18)
                    pdf.line(M + 28, pdf.y + 13.5, parts)
                    pdf.y += 18
                pdf.y += 7
                pdf.rect(M + 28, pdf.y, CW - 28, 0.5, SEP)

    steps = recipe.get("steps") or []
    if steps:
        heading_block("Steps")
        numbers = step_numbers(steps)
        texts = step_texts(recipe, factor, units)
        for index, (number, step) in enumerate(zip(numbers, steps, strict=True), 1):
            lines = wrap([(texts[index - 1], 14, False, WHITE)], CW - 36)
            label = clean(step.get("label")).upper() if number[-1:].isalpha() else ""
            timers = [seconds_label(int(t["seconds"])) for t in step.get("timers") or [] if t.get("seconds")]
            pdf.ensure(min(21 * len(lines) + (28 if timers else 0) + (16 if label else 0) + 18, 300))
            pdf.y += 8
            pdf.rect(M, pdf.y, 24, 24, ELEV2, radius=12)
            pdf.text(M + 12 - width(number, 11.5, True) / 2, pdf.y + 16, number, 11.5, True)
            pdf.y += 2
            if label:
                pdf.text(M + 36, pdf.y + 12, label, 9.5, True, GREY)
                pdf.y += 16
            for parts in lines:
                pdf.ensure(21)
                pdf.line(M + 36, pdf.y + 14.5, parts)
                pdf.y += 21
            if timers:
                pdf.ensure(28)
                x = M + 36
                for label in timers:
                    w = width(label, 11, True) + 18
                    if x + w > W - M:
                        break
                    pdf.rect(x, pdf.y + 5, w, 20, ELEV, SEP, 10)
                    pdf.text(x + 9, pdf.y + 19, label, 11, True, ACCENT)
                    x += w + 6
                pdf.y += 28
            pdf.y += 8
            if index < len(steps):
                pdf.rect(M + 36, pdf.y, CW - 36, 0.5, SEP)

    if recipe.get("source_notes"):
        lines = wrap([(recipe["source_notes"], 12.5, False, GREY)], CW - 28)
        per_page = int((H - TOP - BOTTOM - 44) // 18)
        pdf.y += 18
        for start in range(0, len(lines), per_page):
            chunk = lines[start:start + per_page]
            height = 18 * len(chunk) + 40
            pdf.ensure(height)
            pdf.rect(M, pdf.y, CW, height, ELEV, radius=14)
            pdf.text(M + 14, pdf.y + 22, "TIPS", 10, True)
            for i, parts in enumerate(chunk):
                pdf.line(M + 14, pdf.y + 42 + 18 * i, parts)
            pdf.y += height

    return pdf.build(title, hero)
