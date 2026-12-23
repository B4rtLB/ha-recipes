"""Fetching and parsing of recipe sources (web pages, Instagram fallbacks)."""

from __future__ import annotations

from dataclasses import dataclass
import html as html_lib
import json
import logging
import re
from typing import Any
from urllib.parse import urljoin, urlsplit

import aiohttp

from .const import DESKTOP_USER_AGENT, USER_AGENT

_LOGGER = logging.getLogger(__name__)

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


SOCIAL = ("tiktok", "instagram", "youtube")


def detect_platform(url: str) -> str:
    """Return tiktok, instagram, youtube or web."""
    host = urlsplit(url).netloc.lower()
    if "tiktok.com" in host:
        return "tiktok"
    if "instagram.com" in host or host.endswith("instagr.am"):
        return "instagram"
    if "youtube.com" in host or "youtu.be" in host:
        return "youtube"
    return "web"


ASSET_EXT = (
    ".js", ".mjs", ".css", ".map", ".json", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
    ".ico", ".woff", ".woff2", ".ttf", ".otf", ".wasm", ".xml",
)
ASSET_HOSTS = (
    "tiktokcdn", "ttwstatic", "byteimg", "ibytedtos", "byteoversea", "tiktokv.", "fbcdn.net",
    "cdninstagram.com", "akamaized.net", "fonts.googleapis.com", "fonts.gstatic.com",
    "googletagmanager.com", "google-analytics.com", "doubleclick.net", "ytimg.com", "ggpht.com",
    "schema.org",  # the "@context" of every JSON-LD block
)


def is_asset_url(url: str) -> bool:
    """A script/style/image/CDN link that can never be the recipe itself.

    Some apps share a whole web page with the share sheet; "Get URLs from Input"
    then also returns the page's script and image links.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return True
    host, path = parts.netloc.lower(), parts.path.lower()
    if not host:
        return True
    return path.endswith(ASSET_EXT) or any(h in host for h in ASSET_HOSTS)


def is_post_url(url: str) -> bool:
    """A link to a single TikTok / Instagram / YouTube post."""
    parts = urlsplit(url)
    host, path = parts.netloc.lower(), parts.path.lower()
    if host.endswith("tiktok.com"):
        return host.split(".")[0] in ("vm", "vt") or "/video/" in path or "/photo/" in path or path.startswith("/t/")
    if "instagram.com" in host:
        return any(f"/{k}/" in path for k in ("p", "reel", "reels", "tv"))
    if "youtu.be" in host:
        return len(path) > 1
    if "youtube.com" in host:
        return path.startswith(("/shorts/", "/watch"))
    return False


def is_html(text: str | None) -> bool:
    """Is this a whole web page (as some apps and older shortcuts share it) rather than text?"""
    head = (text or "")[:3000].lower()
    return "<html" in head or "<!doctype" in head or "<head" in head or "<script" in head


def page_url(text: str | None) -> str | None:
    """The address of a shared web page, read from the page itself.

    Safari can share the whole page instead of its link. The page names itself in its canonical
    link or og:url; failing that, its own address is the link that comes back most often (the
    recipe card links to "#step" anchors of itself). Script, style and ad links are ignored.
    """
    text = (text or "").replace('\\"', '"')
    if not is_html(text):
        return None
    for pattern in (
        r"<link[^>]+rel=[\"']canonical[\"'][^>]*href=[\"']([^\"']+)",
        r"<link[^>]+href=[\"']([^\"']+)[\"'][^>]*rel=[\"']canonical[\"']",
        r"<meta[^>]+property=[\"']og:url[\"'][^>]*content=[\"']([^\"']+)",
        r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]*property=[\"']og:url[\"']",
    ):
        if (m := re.search(pattern, text, re.IGNORECASE)) and m.group(1).startswith("http") and not is_asset_url(m.group(1)):
            return html_lib.unescape(m.group(1))
    body = re.sub(r"<(?:script|link|img|source|iframe)\b[^>]*>", " ", text, flags=re.IGNORECASE)
    counts: dict[str, int] = {}
    for url in all_urls(body):
        key = url.split("#", 1)[0]
        counts[key] = counts.get(key, 0) + 1
    ranked = [u for u, n in sorted(counts.items(), key=lambda x: -x[1]) if urlsplit(u).path.strip("/")]
    return ranked[0] if ranked and counts[ranked[0]] >= 3 else None


def best_url(*texts: str | None) -> str | None:
    """Pick the recipe link out of everything that was shared.

    A whole shared web page names itself (`page_url`). Otherwise script/image/CDN links are
    skipped, a TikTok/Instagram/YouTube post wins over other links, and the first remaining link is used.
    """
    for text in texts:
        if own := page_url(text):
            return own
    found = all_urls(*texts)
    posts = [u for u in found if is_post_url(u)]
    if posts:
        return posts[0]
    return found[0] if found else None


def all_urls(*texts: str | None) -> list[str]:
    """Every non-asset link in the texts, in order (handles links inside shared HTML/JSON)."""
    found: list[str] = []
    for text in texts:
        text = (text or "").replace("\\u002F", "/").replace("\\u002f", "/").replace("\\/", "/")
        text = html_lib.unescape(text)
        for match in URL_RE.finditer(text):
            url = match.group(0).rstrip(").,;!?]")
            if url not in found and not is_asset_url(url):
                found.append(url)
    return found


@dataclass
class SourceContent:
    """What we found at the source, ready for the AI step."""

    text: str = ""
    image_url: str | None = None
    title: str | None = None
    canonical_url: str | None = None
    jsonld: dict[str, Any] | None = None
    # The readable page next to its JSON-LD: the JSON-LD can be incomplete (steps split per
    # sentence without the amounts in them, no prep/oven/waiting times, no tips, no groups).
    page_text: str | None = None


async def fetch_html(
    session: aiohttp.ClientSession, url: str, *, desktop: bool = False
) -> tuple[str, str]:
    """Fetch a page, return (final_url, html)."""
    headers = {
        "User-Agent": DESKTOP_USER_AGENT if desktop else USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,nl;q=0.8",
    }
    async with session.get(
        url, headers=headers, timeout=aiohttp.ClientTimeout(total=30), allow_redirects=True
    ) as resp:
        resp.raise_for_status()
        raw = await resp.read()
        charset = resp.charset or "utf-8"
        return str(resp.url), raw.decode(charset, errors="replace")


# ---------------------------------------------------------------- JSON-LD


def _iter_jsonld(html: str):
    for match in re.finditer(
        r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        html,
        re.IGNORECASE | re.DOTALL,
    ):
        raw = match.group(1).strip()
        try:
            yield json.loads(raw)
        except ValueError:
            # Some sites put invalid control characters in JSON-LD.
            try:
                yield json.loads(re.sub(r"[\x00-\x1f]", " ", raw))
            except ValueError:
                continue


def _walk(node: Any):
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                yield from _walk(node[key])


def _is_recipe(node: dict[str, Any]) -> bool:
    kind = node.get("@type")
    if isinstance(kind, list):
        return any(str(k).lower() == "recipe" for k in kind)
    return str(kind).lower() == "recipe"


def find_jsonld_recipe(html: str) -> dict[str, Any] | None:
    """Return the schema.org Recipe object from a page, if any."""
    for doc in _iter_jsonld(html):
        for node in _walk(doc):
            if _is_recipe(node):
                return node
    return None


def jsonld_image(recipe: dict[str, Any]) -> str | None:
    """Pick the best image URL from a JSON-LD recipe."""
    image = recipe.get("image")
    candidates: list[str] = []
    for item in image if isinstance(image, list) else [image]:
        if isinstance(item, str):
            candidates.append(item)
        elif isinstance(item, dict) and item.get("url"):
            candidates.append(item["url"])
    return candidates[-1] if candidates else None  # last is usually largest


_JSONLD_KEEP = (
    "name", "description", "recipeYield", "prepTime", "cookTime", "totalTime",
    "recipeIngredient", "recipeInstructions", "recipeCategory", "recipeCuisine",
    "keywords", "author",
)


def slim_jsonld(recipe: dict[str, Any]) -> dict[str, Any]:
    """The keys of a JSON-LD recipe that matter for reading it."""
    return {k: v for k, v in recipe.items() if k in _JSONLD_KEEP}


def compact_jsonld(recipe: dict[str, Any]) -> str:
    """Strip noisy keys from a JSON-LD recipe for the AI prompt."""
    return json.dumps(slim_jsonld(recipe), ensure_ascii=False)[:30000]


def jsonld_block(recipe: dict[str, Any]) -> str:
    """The material block for a page's JSON-LD (the same from the full or the slim JSON-LD)."""
    return "SCHEMA.ORG RECIPE (JSON-LD):\n" + compact_jsonld(recipe)


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))).strip()


def iso_minutes(value: Any) -> int | None:
    """ISO 8601 duration ("PT1H15M") in minutes."""
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", str(value or "").strip(), re.IGNORECASE
    )
    if not match:
        return None
    days, hours, minutes, seconds = (int(g or 0) for g in match.groups())
    total = days * 1440 + hours * 60 + minutes + (1 if seconds >= 30 else 0)
    return total or None


def _instruction_steps(node: Any) -> list[str]:
    """Flatten recipeInstructions (text, HowToStep, HowToSection) into step strings."""
    if isinstance(node, str):
        parts = [p for p in re.split(r"\n+|\r+", node) if p.strip()]
        return [_clean(p) for p in parts if _clean(p)]
    if isinstance(node, list):
        return [step for item in node for step in _instruction_steps(item)]
    if isinstance(node, dict):
        if node.get("itemListElement"):
            return _instruction_steps(node["itemListElement"])
        return _instruction_steps(node.get("text") or node.get("name") or "")
    return []


def jsonld_to_data(recipe: dict[str, Any]) -> dict[str, Any] | None:
    """What a schema.org Recipe says, without any AI: the reference the source check
    (``faithful.reference``) holds the AI's reading against.

    None when the JSON-LD has no usable ingredients and steps. Title, times, servings,
    raw ingredient lines and step texts come from the page.
    """
    ingredients = recipe.get("recipeIngredient")
    if isinstance(ingredients, str):
        ingredients = [ingredients]
    lines = [_clean(i) for i in ingredients or [] if _clean(i)]
    steps = _instruction_steps(recipe.get("recipeInstructions"))
    if len(lines) < 2 or not steps:
        return None
    servings_text = recipe.get("recipeYield")
    if isinstance(servings_text, list):
        servings_text = next((s for s in servings_text if s), None)
    servings_text = _clean(servings_text) or None
    servings = re.search(r"\d+", servings_text or "")
    hints = []
    for key in ("recipeCategory", "recipeCuisine", "keywords"):
        value = recipe.get(key)
        hints += [_clean(v) for v in (value if isinstance(value, list) else [value]) if _clean(v)]
    prep, cook, total = (iso_minutes(recipe.get(k)) for k in ("prepTime", "cookTime", "totalTime"))
    return {
        "recipe_found": True,
        "title": _clean(recipe.get("name")) or "Untitled recipe",
        "description": _clean(recipe.get("description")) or None,
        "servings": int(servings.group(0)) if servings else None,
        "servings_text": servings_text,
        "prep_min": prep,
        "cook_min": cook,
        "total_min": total,
        "estimated": False,
        "ingredient_groups": [{"name": None, "items": lines}],
        "steps": steps,
        "tags": [],
        "source_notes": None,
        "_hints": ", ".join(hints)[:300],
    }


# ---------------------------------------------------------------- meta tags


def meta_content(html: str, *names: str) -> str | None:
    """Return the content of the first matching <meta property/name>."""
    for name in names:
        for pattern in (
            rf"<meta[^>]+(?:property|name)=[\"']{re.escape(name)}[\"'][^>]*content=[\"']([^\"']*)[\"']",
            rf"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]*(?:property|name)=[\"']{re.escape(name)}[\"']",
        ):
            match = re.search(pattern, html, re.IGNORECASE)
            if match:
                return html_lib.unescape(match.group(1)).strip()
    return None


# Where the recipe card of the common recipe plugins starts (everything before it is the blog post).
_CARD_START = re.compile(
    r"""<[a-z0-9]+[^>]*\s(?:class|id)=["'][^"']*(?:wprm-recipe-container|tasty-recipes|mv-create-wrapper|recipe-card|"""
    r"""easyrecipe|jetpack-recipe|recipe-callout|innerrecipe)[^"']*["']""",
    re.IGNORECASE,
)
_ITEMPROP_RECIPE = re.compile(r"itemtype=[\"'][^\"']*schema.org/Recipe", re.IGNORECASE)
# Lines that are page furniture, not recipe.
_NOISE_LINE = re.compile(
    r"^(?:(?:print|pin|share|save|email|rate|jump to|recipe|video|this)(?: (?:print|pin|share|save|email|rate|to|recipe|video|this|on|it))*|print recipe|pin(?: recipe)?|share|save|jump to (?:recipe|video)|skip to (?:content|recipe)|"
    r"subscribe|sign up|newsletter|rate(?: this recipe)?|tap to rate|cookies?|accept|menu|search|home|"
    r"follow us|facebook|instagram|pinterest|twitter|x|tiktok|youtube|email|reply|log in|leave a (?:comment|reply)|"
    r"\d+ ratings?|\(?\d+(?:\.\d+)?\)?|[-•·|/]+)$",
    re.IGNORECASE,
)
# Below these the page is comments, related posts and the footer.
_TAIL = re.compile(
    r"^(?:\d+ comments?|comments?|leave a (?:comment|reply)|related (?:recipes|posts)|you (?:may|might) also (?:like|love)|"
    r"more (?:recipes|from)|recommended|popular (?:recipes|posts)|about (?:me|the author)|subscribe to|"
    r"\d+ reacties?|reacties?|gerelateerde recepten|meer recepten|bekijk ook|lees ook)\b",
    re.IGNORECASE,
)


def html_to_text(html: str, limit: int = 12000) -> str:
    """The readable recipe text of a page, small enough to be cheap for the AI.

    Drops scripts, styles, menus, forms and comments; starts at the recipe card of the common
    plugins when there is one (the blog story above it is not needed); removes buttons,
    share links, repeated lines and everything from "Comments" / "Related recipes" on.
    """
    body = re.sub(r"(?s)<!--.*?-->", " ", html)
    body = re.sub(
        r"(?is)<(script|style|noscript|svg|nav|footer|header|aside|form|iframe|button|select|template|dialog|picture)\b[^>]*>.*?</\1>",
        " ",
        body,
    )
    start = _CARD_START.search(body) or _ITEMPROP_RECIPE.search(body)
    title = ""
    if start and start.start() > 0:
        if m := re.search(r"(?is)<h1\b[^>]*>(.*?)</h1>", body[: start.start()]):
            title = re.sub(r"<[^>]+>", " ", m.group(1))
        body = body[start.start():]
    body = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|section|ul|ol)>", "\n", body)
    body = re.sub(r"(?i)<li[^>]*>", "\n- ", body)
    body = re.sub(r"<[^>]+>", " ", body)
    body = html_lib.unescape(body)
    lines: list[str] = []
    seen: set[str] = set()
    for raw in ([title] if title.strip() else []) + body.splitlines():
        line = re.sub(r"[ \t\xa0]+", " ", raw).strip()
        if not line or _NOISE_LINE.match(line):
            continue
        if lines and _TAIL.match(line):
            break
        key = line.lower()
        if key in seen and len(line) > 3:
            continue
        seen.add(key)
        lines.append(line)
    return "\n".join(lines)[:limit]


# The page text next to JSON-LD is a second opinion, not the main source: kept shorter.
PAGE_NEXT_TO_JSONLD = 8000


def page_block(text: str) -> str:
    """The material block for the readable page next to its JSON-LD ("" when there is none)."""
    return (
        "WEB PAGE TEXT (the same page as the JSON-LD; it can have amounts, times and tips the JSON-LD lacks):\n" + text
        if text.strip()
        else ""
    )


async def fetch_web(session: aiohttp.ClientSession, url: str) -> SourceContent:
    """Fetch a regular recipe web page."""
    final_url, html = await fetch_html(session, url)
    content = SourceContent(canonical_url=final_url)
    recipe = find_jsonld_recipe(html)
    if recipe is None:
        # Some sites only render JSON-LD for desktop user agents.
        try:
            _, desktop_html = await fetch_html(session, url, desktop=True)
            recipe = find_jsonld_recipe(desktop_html)
            if recipe is not None:
                html = desktop_html
        except aiohttp.ClientError:
            pass
    return content_from_html(html, final_url, content, recipe)


def content_from_html(
    html: str, final_url: str, content: SourceContent | None = None, recipe: dict[str, Any] | None = None
) -> SourceContent:
    """Title, photo and the recipe text (JSON-LD if the page has it) of a page's HTML."""
    content = content or SourceContent(canonical_url=final_url)
    if recipe is None:
        recipe = find_jsonld_recipe(html)
    content.title = meta_content(html, "og:title", "twitter:title")
    content.image_url = meta_content(html, "og:image", "twitter:image")
    if recipe is not None:
        content.jsonld = recipe
        content.text = jsonld_block(recipe)
        content.image_url = jsonld_image(recipe) or content.image_url
        content.title = recipe.get("name") or content.title
        content.page_text = page_block(html_to_text(html, PAGE_NEXT_TO_JSONLD)) or None
    else:
        content.text = "WEB PAGE TEXT:\n" + (f"Title: {content.title}\n" if content.title else "") + html_to_text(html)
    if content.image_url:
        content.image_url = urljoin(final_url, content.image_url)
    return content


# ---------------------------------------------------------------- a page kept with the recipe

PAGE_FIELDS = ("page_text", "page_image", "page_jsonld", "page_body")


def page_fields(html: str, url: str | None) -> dict[str, Any]:
    """What a recipe keeps of a page the phone sent with the share (blocking: regular expressions
    over up to a megabyte, so run it in an executor).

    With JSON-LD: the slim JSON-LD (`page_jsonld`) and the readable page next to it (`page_body`);
    its "SCHEMA.ORG RECIPE" block is rebuilt from the JSON-LD when it is read (`stored_page`).
    Without: the page text (`page_text`). Plus the photo (`page_image`). Nothing for
    TikTok/Instagram/YouTube links: their caption and video come from the post itself.
    """
    if url and detect_platform(url) in SOCIAL:
        return {}
    content = content_from_html(html, url or "")
    fields: dict[str, Any] = {"page_image": content.image_url}
    if content.jsonld:
        fields.update(page_jsonld=slim_jsonld(content.jsonld), page_body=content.page_text)
    else:
        fields["page_text"] = content.text
    return {k: v for k, v in fields.items() if v}


def stored_page(recipe: dict[str, Any]) -> SourceContent | None:
    """The page kept with a recipe (`page_fields`), as the pipeline reads it; None when there is none."""
    jsonld = recipe.get("page_jsonld") or None
    text = jsonld_block(jsonld) if jsonld else recipe.get("page_text")
    if not text:
        return None
    return SourceContent(
        text=text, canonical_url=(recipe.get("source") or {}).get("url"), image_url=recipe.get("page_image"),
        jsonld=jsonld, page_text=recipe.get("page_body"),
    )


def slim_stored_page(recipe: dict[str, Any]) -> bool:
    """One-off for records saved before `page_fields`: the full JSON-LD and its text block were
    kept next to each other, also for social posts. Changes the record in place; True if it changed."""
    before = {k: recipe.get(k) for k in PAGE_FIELDS}
    if ((recipe.get("source") or {}).get("platform")) in SOCIAL:
        for key in PAGE_FIELDS:
            recipe.pop(key, None)
    elif isinstance(recipe.get("page_jsonld"), dict):
        recipe["page_jsonld"] = slim_jsonld(recipe["page_jsonld"])
        if str(recipe.get("page_text") or "").startswith("SCHEMA.ORG"):
            recipe.pop("page_text")
    return before != {k: recipe.get(k) for k in PAGE_FIELDS}


# ---------------------------------------------------------------- social posts


def _json_unescape(value: str) -> str:
    try:
        return json.loads(f'"{value}"')
    except ValueError:
        return value.replace("\\/", "/").replace("\\u0026", "&")


async def fetch_social_meta(session: aiohttp.ClientSession, url: str) -> SourceContent | None:
    """Last resort: og:description / og:image like the old shortcut did."""
    try:
        final_url, html = await fetch_html(session, url)
    except aiohttp.ClientError:
        return None
    content = SourceContent(canonical_url=final_url)
    content.text = meta_content(html, "og:description", "description") or ""
    content.image_url = meta_content(html, "og:image", "twitter:image")
    content.title = meta_content(html, "og:title")
    # Instagram: '304 likes, 24 comments - user on October 2, 2026: "CAPTION"'
    ig = re.match(r'^[\d.,KkMm]+ likes?, [\d.,KkMm]+ comments? - ([\w.]+) on [^:]+:\s*["“](.*)["”]\.?\s*$',
                  content.text, re.DOTALL)
    if ig:
        content.text = ig.group(2).strip()
    # TikTok web pages embed the full description as JSON.
    desc = re.search(r'"desc":"(.*?)","createTime"', html)
    if desc:
        content.text = _json_unescape(desc.group(1))
    if not (content.text or content.image_url):
        return None
    return content


async def download_file(
    session: aiohttp.ClientSession, url: str, max_bytes: int, *, referer: str | None = None
) -> tuple[bytes, str]:
    """Download a binary file into memory (images, small videos)."""
    headers = {"User-Agent": DESKTOP_USER_AGENT}
    if referer:
        headers["Referer"] = referer
    async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=120)) as resp:
        resp.raise_for_status()
        chunks = []
        size = 0
        async for chunk in resp.content.iter_chunked(1 << 16):
            size += len(chunk)
            if size > max_bytes:
                raise ValueError("file too large")
            chunks.append(chunk)
        return b"".join(chunks), resp.headers.get("Content-Type", "")
