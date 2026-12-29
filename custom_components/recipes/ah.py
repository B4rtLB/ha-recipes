"""Albert Heijn: keeps the product list and saved matches, and turns a recipe into products.

The rules are in ah_products.py, ah_match.py and ah_look.py (pure). The products come from the public
Checkjebon file, and the app opens the ah.nl link itself. Only AhPictures asks Albert Heijn
something: the links to pictures of products that are on the screen. No login, no account.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import json
import logging
import time
from typing import TYPE_CHECKING, Any

import aiohttp

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from . import ah_look, ah_match, ah_products, ai
from .const import CONF_AI_TASK_ENTITY

if TYPE_CHECKING:
    from .store import RecipeStore

_LOGGER = logging.getLogger(__name__)

PRODUCTS_URL = "https://raw.githubusercontent.com/supermarkt/checkjebon/main/data/supermarkets.json"
PRODUCTS_KEY = "recipes.ah_products"  # its own Store: a megabyte that can always be downloaded again
PICTURES_KEY = "recipes.ah_pictures"  # never touched by a product refresh

# The API of the AH app: undocumented, so it may change or stop at any time.
TOKEN_URL = "https://api.ah.nl/mobile-auth/v1/auth/token/anonymous"
PHOTOS_URL = "https://api.ah.nl/mobile-services/product/search/v2/products"
PHOTOS_PER_CALL = 25
PHOTOS_TIMEOUT = 15
PHOTOS_MAX_BYTES = 5 * 1024 * 1024
LINK_AGE = timedelta(days=180)  # then a link is asked again: packaging changes
NO_PICTURE_AGE = timedelta(days=7)
REFUSED_PAUSE = 24 * 3600
MAX_AGE = timedelta(days=7)
MAX_BYTES = 40 * 1024 * 1024
TIMEOUT = 90
RETRY_AFTER = 600  # seconds between tries while an old copy is in use
AI_TIMEOUT = 120
POLL = 4  # a request waits this long for the answer, then the app asks again
KEEP_RESULT = 60
MAX_PHOTOS = 60  # per request of the app


async def fetch(session: aiohttp.ClientSession, url: str, etag: str | None) -> tuple[bytes, str | None] | None:
    """The file and its ETag, or None when it did not change since ``etag``."""
    headers = {"If-None-Match": etag} if etag else {}
    async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as resp:
        if etag and resp.status == 304:
            return None
        if resp.status != 200:
            raise ValueError(f"The product list answered with status {resp.status}")
        raw = bytearray()
        async for chunk in resp.content.iter_chunked(256 * 1024):
            raw += chunk
            if len(raw) > MAX_BYTES:
                raise ValueError("The product list is too big")
        return bytes(raw), resp.headers.get("ETag")


class AhProducts:
    """The product list on disk and in memory. Loaded when the AH screen is first opened."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, PRODUCTS_KEY)
        self._data: dict[str, Any] | None = None
        self._index: ah_products.Index | None = None
        self._loaded = False
        self._lock = asyncio.Lock()
        self._refreshing: asyncio.Task[None] | None = None
        self._tried = -RETRY_AFTER * 1.0

    @property
    def fetched(self) -> str | None:
        """When the products in use were downloaded."""
        return (self._data or {}).get("fetched")

    def _old(self) -> bool:
        checked = datetime.fromisoformat(self._data["checked"])
        return datetime.now(UTC) - checked > MAX_AGE

    async def async_index(self) -> ah_products.Index:
        """The products to search in: at once when there is a copy, else after the download."""
        async with self._lock:
            if not self._loaded:
                data = await self._store.async_load()
                if data and data.get("products"):
                    self._index = await self.hass.async_add_executor_job(ah_products.Index, data["products"])
                    self._data = data
                self._loaded = True
            if self._index is None:
                try:
                    await self._download()
                except Exception as err:
                    _LOGGER.warning("Could not download the AH products: %s", err or type(err).__name__)
                    raise HomeAssistantError("Couldn't download the AH products. Try again later.") from err
        if self._old() and self._refreshing is None and time.monotonic() - self._tried > RETRY_AFTER:
            self._tried = time.monotonic()
            self._refreshing = self.hass.async_create_background_task(self._refresh(), "recipes AH products")
        assert self._index is not None
        return self._index

    async def _refresh(self) -> None:
        """Replace an old copy; it stays in use when anything goes wrong."""
        try:
            await self._download()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Kept the old AH products, the download failed: %s", err or type(err).__name__)
        finally:
            self._refreshing = None

    async def _download(self) -> None:
        old = self._data or {}
        got = await fetch(async_get_clientsession(self.hass), PRODUCTS_URL, old.get("etag"))
        now = datetime.now(UTC).isoformat(timespec="seconds")
        if got is None:
            self._data = {**old, "checked": now}
        else:
            raw, etag = got

            def read() -> tuple[list[list[Any]], ah_products.Index]:
                products = ah_products.read_products(raw, ah_products.MIN_PRODUCTS)
                return products, ah_products.Index(products)

            products, self._index = await self.hass.async_add_executor_job(read)
            self._data = {"etag": etag, "fetched": now, "checked": now, "products": products}
        await self._store.async_save(self._data)


class Refused(Exception):
    """Albert Heijn does not want these requests (403 or 429)."""


class AhPictures:
    """Links to product pictures: yours (imported), else what Albert Heijn answered. Only links are
    kept; the app loads the picture itself.

    The lookup is a favour, never needed: a few products at a time, only ones shown in the app,
    each asked once. When it fails it stays quiet for a while and the app shows icons.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, PICTURES_KEY)
        self._links: dict[str, str] | None = None
        self._found: dict[str, dict[str, Any]] = {}  # {"123": {"url": link or None, "at": when}}
        self._lock = asyncio.Lock()
        self._asking = asyncio.Lock()
        self._token: tuple[str, float] | None = None  # in memory only
        self._quiet_until = 0.0

    async def _load(self) -> dict[str, str]:
        if self._links is None:
            data = await self._store.async_load() or {}
            self._found = data.get("found", {})
            self._links = data.get("pictures", {})
        return self._links

    async def async_links(self) -> dict[str, str]:
        """All links by product ID; yours come first."""
        async with self._lock:
            yours = await self._load()
            return {**{key: f["url"] for key, f in self._found.items() if f["url"]}, **yours}

    async def async_set(self, pictures: Any) -> dict[str, int]:
        """Add links and remove the ones that are None. ValueError, and nothing saved, when one is wrong."""
        changes = ah_look.clean_pictures(pictures)
        async with self._lock:
            links, result = ah_look.merge(await self._load(), changes)
            await self._store.async_save({"pictures": links, "found": self._found})
            self._links = links
        return result

    def _due(self, pid: int) -> bool:
        """Not yours, and not asked (lately)."""
        found = self._found.get(str(pid))
        if str(pid) in (self._links or {}):
            return False
        if found is None:
            return True
        return datetime.now(UTC) - datetime.fromisoformat(found["at"]) > (LINK_AGE if found["url"] else NO_PICTURE_AGE)

    async def async_lookup(self, pids: list[int]) -> dict[str, str]:
        """The links of these products, after asking Albert Heijn for the ones we don't know yet."""
        async with self._asking:  # one question at a time, also with two phones
            await self.async_links()
            due = [pid for pid in dict.fromkeys(pids) if self._due(pid)]
            try:
                for at in range(0, len(due), PHOTOS_PER_CALL):
                    if time.monotonic() < self._quiet_until:
                        break
                    batch = due[at:at + PHOTOS_PER_CALL]
                    answer = ah_look.read_pictures(await self._ask(batch), batch)
                    await self._remember({pid: answer.get(pid) for pid in batch})
            except Refused as err:
                self._quiet_until = time.monotonic() + REFUSED_PAUSE
                _LOGGER.warning("Albert Heijn refused the question for product pictures (%s); not asking again for a day", err)
            except Exception as err:  # noqa: BLE001 - whatever it is, the app shows icons
                self._quiet_until = time.monotonic() + RETRY_AFTER
                _LOGGER.warning("No product pictures from Albert Heijn: %s", err or type(err).__name__)
        links = await self.async_links()
        return {str(pid): links[str(pid)] for pid in pids if str(pid) in links}

    async def _remember(self, answer: dict[int, str | None]) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        async with self._lock:
            for pid, url in answer.items():
                old = (self._found.get(str(pid)) or {}).get("url")
                self._found[str(pid)] = {"url": url or old, "at": now}  # an old link is better than none
            await self._store.async_save({"pictures": await self._load(), "found": self._found})

    async def _ask(self, pids: list[int]) -> Any:
        """One question to the API of the AH app, with an anonymous token (no account)."""
        for again in (True, False):
            headers = {"Authorization": f"Bearer {await self._async_token()}", "x-application": "AHWEBSHOP"}
            status, answer = await self._request("GET", PHOTOS_URL, headers=headers, params=[("ids", str(pid)) for pid in pids])
            if status != 401:
                return answer
            self._token = None  # expired early: one new one
            if not again:
                raise Refused("status 401")
        return None

    async def _async_token(self) -> str:
        if self._token is None or time.monotonic() > self._token[1]:
            status, answer = await self._request("POST", TOKEN_URL, json={"clientId": "appie-ios"})
            token = answer.get("access_token") if isinstance(answer, dict) else None
            if status == 401 or not isinstance(token, str) or not token:
                raise Refused("no token")
            seconds = answer.get("expires_in")
            seconds = seconds if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else 600
            self._token = (token, time.monotonic() + max(60, seconds - 60))
        return self._token[0]

    async def _request(self, method: str, url: str, **kwargs: Any) -> tuple[int, Any]:
        session = async_get_clientsession(self.hass)
        timeout = aiohttp.ClientTimeout(total=PHOTOS_TIMEOUT)
        async with session.request(method, url, timeout=timeout, allow_redirects=False, **kwargs) as resp:
            if resp.status in (403, 429):
                raise Refused(f"status {resp.status}")
            if resp.status == 401:
                return 401, None
            if resp.status != 200:
                raise ValueError(f"status {resp.status}")
            raw = await resp.content.read(PHOTOS_MAX_BYTES + 1)
            while len(raw) <= PHOTOS_MAX_BYTES and (more := await resp.content.read(PHOTOS_MAX_BYTES)):
                raw += more
            if len(raw) > PHOTOS_MAX_BYTES:
                raise ValueError("the answer is too big")
            return 200, json.loads(raw)


class AhShopping:
    """Finds the products for a recipe's ingredients."""

    def __init__(self, hass: HomeAssistant, store: RecipeStore, options: Callable[[], dict[str, Any]]) -> None:
        self.hass = hass
        self.store = store
        self.products = AhProducts(hass)
        self.pictures = AhPictures(hass)
        self._options = options
        self._jobs: dict[Any, dict[str, Any]] = {}

    async def async_match(self, recipe: dict[str, Any], wanted: Any, servings: Any, updated: Any) -> dict[str, Any]:
        """Products for these ingredients, or {"pending": true, "stage"} while it is still busy.

        The AI can take longer than a phone keeps a request open, so the work runs on its own and
        the app sends the same request again until it is there.
        """
        chosen = ah_match.lines(recipe, wanted, servings, updated)
        key = (recipe["id"], repr(servings), tuple((x["i"], x["name"], x["qty"], x["unit"]) for x in chosen))
        now = time.monotonic()
        self._jobs = {k: j for k, j in self._jobs.items() if not j["task"].done() or now - j["done"] < KEEP_RESULT}
        job = self._jobs.get(key)
        if job is None:
            job = {"stage": "products", "done": now}
            job["task"] = self.hass.async_create_background_task(self._match(chosen, job), "recipes AH match")
            job["task"].add_done_callback(lambda _: job.update(done=time.monotonic()))
            self._jobs[key] = job
        await asyncio.wait([job["task"]], timeout=POLL)
        if not job["task"].done():
            return {"pending": True, "stage": job["stage"]}
        self._jobs.pop(key, None)
        return job["task"].result()

    async def _match(self, chosen: list[dict[str, Any]], job: dict[str, Any]) -> dict[str, Any]:
        index = await self.products.async_index()
        matches = self.store.ah_matches
        first = {line["key"]: line for line in reversed(chosen)}  # one question per ingredient
        todo = [first[key] for key in dict.fromkeys(x["key"] for x in chosen) if not ah_match.saved(matches, key, index)]
        words: dict[str, list[str]] = {}
        found: dict[str, list[int]] = {}
        picks: dict[str, dict[str, Any]] = {}
        failed = False
        if todo:
            job["stage"] = "words"
            answer = await self._ask(ah_match.words_prompt(todo))
            failed = answer is None
            for line, given in zip(todo, ah_match.read_words(answer or {}, len(todo)), strict=True):
                if given is not None:
                    words[line["key"]] = given
            found = await self.hass.async_add_executor_job(self._shortlists, index, todo, words)
            asked = [line for line in todo if found[line["key"]]]
            if asked and not failed:
                job["stage"] = "choose"
                shortlists = [found[line["key"]] for line in asked]
                answer = await self._ask(ah_match.pick_prompt(asked, shortlists, index))
                failed = answer is None
                for line, pick in zip(asked, ah_match.read_picks(answer or {}, shortlists), strict=True):
                    if pick is None:
                        continue
                    # your own choice whose product is gone: the AI's is a stand-in until you choose
                    stands_in = line["key"] in matches and matches[line["key"]]["by"] == ah_match.YOU
                    picks[line["key"]] = {"product": pick[0], "sure": pick[1] and not stands_in, "by": ah_match.AI}
                self.store.async_remember_ah([
                    (key, p["product"], ah_match.AI, p["sure"], words.get(key)) for key, p in picks.items()
                ])
        by_line = {}
        for line in chosen:
            key = line["key"]
            # looked up again: someone may have chosen while the AI was busy
            if match := ah_match.saved(matches, key, index):
                why = ah_match.NOT_AT_AH if match["product"] is None else None
                by_line[line["i"]] = {"product": match["product"], "sure": match["sure"], "by": match["by"], "why": why}
            else:
                why = ah_match.CHOOSE if failed and found.get(key) else ah_match.NONE
                by_line[line["i"]] = {"product": None, "sure": False, "by": None, "why": why, **picks.get(key, {})}
        rest = [line for key, line in first.items() if key not in found]
        words.update({line["key"]: matches[line["key"]]["words"] for line in rest if line["key"] in matches})
        found.update(await self.hass.async_add_executor_job(self._shortlists, index, rest, words))
        links = await self.pictures.async_links()
        return {
            **self._answer(chosen, by_line, index, links),
            "ai": "failed" if failed else "ok",
            "shortlists": {str(x["i"]): [self._row(index, p, links) for p in found[x["key"]]] for x in chosen},
        }

    @staticmethod
    def _shortlists(index: ah_products.Index, asked: list[dict[str, Any]], words: dict[str, list[str]]) -> dict[str, list[int]]:
        """At most 12 products per ingredient (blocking). Its own name when there are no words that
        find something: enough for a Dutch recipe."""
        out = {}
        for line in asked:
            given = words.get(line["key"])
            if given == []:  # the AI says there is nothing to buy (water)
                out[line["key"]] = []
                continue
            tries = [given or [], [line["name"]], line["name"].split()[-1:]]  # "rijpe citroen": citroen
            out[line["key"]] = next((ids for words_ in tries if (ids := index.search(words_))), [])
        return out

    async def _ask(self, prompt: str) -> dict[str, Any] | None:
        """The AI's JSON answer, or None when it failed in any way (also an answer that got too long)."""
        entity_id = self._options().get(CONF_AI_TASK_ENTITY) or ai.default_ai_task_entity(self.hass)
        try:
            if not entity_id:
                raise ValueError("no AI Task entity")
            async with asyncio.timeout(AI_TIMEOUT):
                return ah_match.parse_answer(await ai.run_ai_task(self.hass, entity_id, prompt, name="AH products"))
        except Exception as err:  # noqa: BLE001 - whatever it is, you choose from the search results
            _LOGGER.warning("The AI could not help with the AH products: %s", err or type(err).__name__)
            return None

    def _answer(self, chosen: list[dict[str, Any]], picks: dict[int, dict[str, Any]], index: ah_products.Index, links: dict[str, str]) -> dict[str, Any]:
        plan = ah_match.plan(chosen, picks, index)
        for product in plan["products"]:
            *_, product["icon"], product["picture"] = self._row(index, product["id"], links)
        return {
            **plan,
            "lines": [{"i": x["i"], "name": x["name"], "key": x["key"], "per_portion": x["per_portion"], **picks[x["i"]]} for x in chosen],
            "fetched": self.products.fetched,
        }

    async def async_plan(self, recipe: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """The products again after you chose one: ``lines`` as the app got them, ``choice``
        {"lines": [i, ...], "product": id or null for not at AH}. The choice is saved."""
        index = await self.products.async_index()
        chosen = ah_match.lines(recipe, body.get("lines"), body.get("servings"), body.get("updated"))
        picks = {}
        for sent in body["lines"]:
            pid = sent.get("product")
            known = isinstance(pid, int) and index.get(pid) is not None
            why = sent.get("why") if sent.get("why") in (ah_match.NOT_AT_AH, ah_match.CHOOSE) else ah_match.NONE
            picks[sent["i"]] = {
                "product": pid if known else None, "sure": sent.get("sure") is True,
                "by": sent.get("by") if sent.get("by") in (ah_match.YOU, ah_match.AI) else None, "why": None if known else why,
            }
        choice = body.get("choice")
        if not isinstance(choice, dict) or not isinstance(choice.get("lines"), list) or "product" not in choice:
            raise ValueError("Send your choice")
        pid = choice["product"]
        if pid is not None and (not isinstance(pid, int) or isinstance(pid, bool) or index.get(pid) is None):
            raise ValueError("That product is not in the list")
        keys = {x["key"] for x in chosen if x["i"] in choice["lines"]}
        if not keys:
            raise ValueError("Choose an ingredient")
        self.store.async_remember_ah([(key, pid, ah_match.YOU, True, None) for key in sorted(keys)])
        self._forget_results()
        for line in chosen:
            if line["key"] in keys:
                why = ah_match.NOT_AT_AH if pid is None else None
                picks[line["i"]] = {"product": pid, "sure": True, "by": ah_match.YOU, "why": why}
        return self._answer(chosen, picks, index, await self.pictures.async_links())

    async def async_search(self, text: str) -> list[list[Any]]:
        """Products for a typed search: [[id, name, size, price, icon, picture], ...]."""
        index = await self.products.async_index()
        found = await self.hass.async_add_executor_job(index.search, [text[:80]], 30)
        links = await self.pictures.async_links()
        return [self._row(index, pid, links) for pid in found]

    async def async_photos(self, ids: Any) -> dict[str, str]:
        """{"123": link} for products on the screen; the ones without a picture are left out."""
        if not isinstance(ids, list) or len(ids) > MAX_PHOTOS or not all(type(pid) is int for pid in ids):
            raise ValueError(f"Send at most {MAX_PHOTOS} product IDs")
        index = await self.products.async_index()
        return await self.pictures.async_lookup([pid for pid in ids if index.get(pid) is not None])

    @staticmethod
    def _row(index: ah_products.Index, pid: int, links: dict[str, str]) -> list[Any]:
        """A product for the app: [id, name, size, price, icon, picture or None]."""
        _, name, size, price = index.get(pid)
        return [pid, name, size, price, ah_look.icon_of(name, size), links.get(str(pid))]

    @callback
    def _forget_results(self) -> None:
        """Finished answers nobody fetched don't know the new choice."""
        self._jobs = {k: j for k, j in self._jobs.items() if not j["task"].done()}

    @callback
    def stop(self) -> None:
        """Cancel what is running (the integration is unloaded)."""
        for job in self._jobs.values():
            job["task"].cancel()
        if self.products._refreshing:  # noqa: SLF001
            self.products._refreshing.cancel()  # noqa: SLF001
