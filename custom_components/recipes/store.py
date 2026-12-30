"""Persistence for recipes: metadata in HA storage, media files on disk."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime
import logging
from pathlib import Path
import secrets
import shutil
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from . import ah_match, collection, sources, usage
from .check import dismiss
from .const import STORAGE_KEY, STORAGE_VERSION, USAGE_KEY, USAGE_SAVE_DELAY
from .cooked import set_cooked
from .locks import RecipeLocks
from .pantry import DEFAULT_STAPLES
from .week import set_week

_LOGGER = logging.getLogger(__name__)
AMOUNT_LOG_MAX = 300


def utcnow_iso() -> str:
    """Return the current UTC time as ISO string."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def media_root(hass: HomeAssistant) -> Path:
    """Return the folder where recipe media is stored.

    On Home Assistant OS ``/media`` exists and is excluded from config backups
    by default, which keeps videos out of the config folder.
    """
    media = Path("/media")
    if media.is_dir():
        return media / "recipes"
    return Path(hass.config.path("recipes_media"))


class RecipeStore:
    """Keeps all recipes in a single HA Store document."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the store."""
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.recipes: dict[str, dict[str, Any]] = {}
        self._staples: list[str] | None = None  # None: the starting list
        self.collections: list[dict[str, str]] = []
        # Where the parser and the AI read an amount differently (amounts.py), newest last.
        self.amount_log: list[dict[str, Any]] = []
        # Which Albert Heijn product an ingredient is, by its name (ah_match.py).
        self.ah_matches: dict[str, dict[str, Any]] = {}
        self.root = media_root(hass)
        # One lock per recipe, held while writing into its media folder (the pipeline
        # for the whole reading, a photo for a moment), so a folder is never renamed
        # or removed under it. Whoever releases it does the rename or removal that waited.
        self._locks = RecipeLocks(self._settle_media)
        self._deleted: dict[str, dict[str, Any]] = {}  # deleted while their folder was busy

    async def async_load(self) -> None:
        """Load recipes from disk."""
        data = await self._store.async_load()
        self.recipes = (data or {}).get("recipes", {})
        self._staples = (data or {}).get("staples")
        self.collections = (data or {}).get("collections", [])
        self.amount_log = (data or {}).get("amount_log", [])
        self.ah_matches = (data or {}).get("ah_matches", {})
        # One-off cleanup: "Quick" means ready in 30 minutes or less.
        changed = False
        for recipe in self.recipes.values():
            tags = recipe.get("tags") or []
            if "Quick" in tags and (recipe.get("total_min") or 0) > 30:
                tags.remove("Quick")
                changed = True
        if changed:
            self._schedule_save()
        await self._async_slim_pages()
        await self.hass.async_add_executor_job(self.root.mkdir, 0o755, True, True)
        await self._async_migrate_folders()

    async def _async_slim_pages(self) -> None:
        """One-off: keep a shared page once, the way new shares keep it (sources.page_fields).

        Older shares kept a whole page as "input_text" (then read as the user's own note and sent to
        the AI in full on every reading), and web recipes kept their JSON-LD twice, also social posts.
        """
        changed = any([sources.slim_stored_page(recipe) for recipe in self.recipes.values()])
        todo = [
            (rid, recipe["input_text"], recipe.get("shared"), (recipe.get("source") or {}).get("url"))
            for rid, recipe in self.recipes.items()
            if sources.is_html(recipe.get("input_text"))
        ]

        def read_all() -> list[tuple[str, str | None, dict[str, Any] | None]]:
            done = []
            for rid, html, shared, url in todo:
                if url and sources.is_asset_url(url):
                    url = sources.best_url(shared, html)  # as the pipeline repairs such a link
                try:
                    done.append((rid, url, sources.page_fields(html, url)))
                except Exception:  # noqa: BLE001 - keep the record as it is
                    _LOGGER.warning("Could not read the page kept with recipe %s", rid, exc_info=True)
            return done

        read = await self.hass.async_add_executor_job(read_all) if todo else []
        for rid, url, fields in read:
            recipe = self.recipes[rid]
            del recipe["input_text"]
            if url and url != (recipe.get("source") or {}).get("url"):
                recipe["source"] = {"url": url, "platform": sources.detect_platform(url)}
            if not any(recipe.get(key) for key in sources.PAGE_FIELDS):
                recipe.update(fields)
            changed = True
        if changed:
            _LOGGER.info("Kept the shared pages of the recipes once (smaller Store)")
            self._schedule_save()

    async def _async_migrate_folders(self) -> None:
        """One-off: give existing media folders a readable name (<title>-<id>)."""
        todo = [
            (rid, rid, name)
            for rid, recipe in self.recipes.items()
            if not recipe.get("folder") and (name := folder_name(recipe)) != rid
        ]
        if not todo:
            return

        def rename_all() -> list[tuple[str, str]]:
            done = []
            for rid, old, new in todo:
                if _rename(self.root / old, self.root / new):
                    done.append((rid, new))
            return done

        for rid, new in await self.hass.async_add_executor_job(rename_all):
            self.recipes[rid]["folder"] = new
        self._schedule_save()

    @callback
    def _schedule_save(self) -> None:
        def data() -> dict[str, Any]:
            own = {} if self._staples is None else {"staples": self._staples}
            return {
                "recipes": self.recipes, "collections": self.collections, "amount_log": self.amount_log,
                "ah_matches": self.ah_matches, **own,
            }

        self._store.async_delay_save(data, 1)

    @property
    def staples(self) -> list[str]:
        """Pantry staples: your list, else the starting list."""
        return DEFAULT_STAPLES if self._staples is None else self._staples

    @callback
    def async_set_staples(self, staples: list[str] | None) -> None:
        """Save your own list, or go back to the starting list with None."""
        self._staples = staples
        self._schedule_save()

    @callback
    def async_log_amounts(self, recipe_id: str, entries: list[dict[str, Any]] | None) -> None:
        """Add a reading's amount differences to the log (the newest AMOUNT_LOG_MAX are kept)."""
        if recipe_id not in self.recipes:
            return
        # only the last reading of a recipe counts
        kept = [e for e in self.amount_log if e.get("recipe_id") != recipe_id]
        if not entries and len(kept) == len(self.amount_log):
            return
        at, title = utcnow_iso(), self.recipes[recipe_id].get("title")
        self.amount_log = kept
        self.amount_log += [{"at": at, "recipe_id": recipe_id, "title": title, **e} for e in entries or []]
        del self.amount_log[:-AMOUNT_LOG_MAX]
        self._schedule_save()

    @callback
    def async_clear_amount_log(self) -> None:
        self.amount_log = []
        self._schedule_save()

    @callback
    def async_remember_ah(self, found: list[tuple[str, int | None, str, bool, list[str] | None]]) -> None:
        """Save which product an ingredient is: (key, product, by, sure, words). Yours always win."""
        if any([ah_match.remember(self.ah_matches, *match) for match in found]):
            self._schedule_save()

    @callback
    def async_dismiss_check(self, recipe_id: str, keys: list[str] | None = None) -> dict[str, Any]:
        """"It's fine" on a flagged recipe, or on some of its problems. Not an edit: "updated" stays."""
        recipe = self.recipes[recipe_id]
        dismiss(recipe, self.staples, keys)
        self._schedule_save()
        return recipe

    @callback
    def async_create_collection(self, name: Any) -> dict[str, str]:
        """A new, empty collection."""
        item = collection.create(self.collections, name)
        self._schedule_save()
        return item

    @callback
    def async_rename_collection(self, cid: str, name: Any) -> None:
        """Rename a collection (KeyError when it is gone)."""
        collection.rename(self.collections, cid, name)
        self._schedule_save()

    @callback
    def async_delete_collection(self, cid: str) -> None:
        """Delete a collection, never its recipes."""
        collection.delete(self.collections, self.recipes.values(), cid)
        self._schedule_save()

    @callback
    def async_set_member(self, recipe_id: str, cid: str, on: bool) -> dict[str, Any]:
        """Put a recipe in a collection or take it out. Not an edit: "updated" stays."""
        collection.find(self.collections, cid)
        recipe = self.recipes[recipe_id]
        collection.set_member(recipe, cid, on)
        self._schedule_save()
        return recipe

    def media_dir(self, recipe_id: str) -> Path:
        """Return the media folder for a recipe (not created)."""
        recipe = self.recipes.get(recipe_id) or {}
        return self.root / (recipe.get("folder") or recipe_id)

    def media_lock(self, recipe_id: str) -> AbstractAsyncContextManager[None]:
        """``async with store.media_lock(id):`` while writing into that recipe's folder.

        Waits only for the same recipe. On release the folder is renamed to match the
        title, or removed when the recipe was deleted meanwhile.
        """
        return self._locks.hold(recipe_id)

    async def async_rename_media(self, recipe_id: str) -> None:
        """Name the media folder after the recipe title: <slug-of-title>-<id>.

        While the recipe's folder is busy (being read) this returns at once: the
        rename is done when that lock is released.
        """
        if self._locks.busy(recipe_id):
            return
        async with self.media_lock(recipe_id):
            pass  # renaming is part of releasing the lock

    async def _settle_media(self, recipe_id: str) -> None:
        """Under the recipe's lock, as it is released: match the folder to the title,
        or remove the folder of a recipe that was deleted while it was busy."""
        for _ in range(3):  # the title can change again while a rename runs
            recipe = self.recipes.get(recipe_id)
            if recipe is None:
                break
            old = recipe.get("folder") or recipe_id
            new = folder_name(recipe)
            if new == old:
                break
            if not await self.hass.async_add_executor_job(_rename, self.root / old, self.root / new):
                break
            recipe["folder"] = new  # also when deleted meanwhile: removed below by this name
            self._schedule_save()
        gone = self._deleted.pop(recipe_id, None)
        if gone is not None:
            folder = self.root / (gone.get("folder") or recipe_id)
            await self.hass.async_add_executor_job(shutil.rmtree, folder, True)

    @callback
    def async_create(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a new recipe record."""
        recipe_id = secrets.token_hex(6)
        now = utcnow_iso()
        recipe: dict[str, Any] = {
            "id": recipe_id,
            "created": now,
            "updated": now,
            "title": None,
            "media": {},
            "favorite": False,
            **data,
        }
        self.recipes[recipe_id] = recipe
        self._schedule_save()
        return recipe

    @callback
    def async_update(self, recipe_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Update a recipe."""
        recipe = self.recipes[recipe_id]
        recipe.update(changes)
        recipe["updated"] = utcnow_iso()
        self._schedule_save()
        return recipe

    @callback
    def async_set_week(self, recipe_id: str, on: bool) -> dict[str, Any]:
        """Put a recipe on the "This week" list or take it off.

        Not an edit: "updated" stays, so an open editor can still save.
        """
        recipe = self.recipes[recipe_id]
        set_week(recipe, on)
        self._schedule_save()
        return recipe

    @callback
    def async_set_cooked(self, recipe_id: str, on: bool, day: date, today: date) -> dict[str, Any]:
        """Log a day the recipe was made, or take it out. Not an edit either."""
        recipe = self.recipes[recipe_id]
        set_cooked(recipe, on, day, today)
        self._schedule_save()
        return recipe

    async def async_delete(self, recipe_id: str) -> None:
        """Delete a recipe and its media.

        The recipe is gone at once. Its folder is removed under the recipe's lock: now,
        or, while it is being read, by the pipeline when it lets go of the folder.
        """
        recipe = self.recipes.pop(recipe_id, None)
        if recipe is None:
            return
        self._schedule_save()
        self._deleted[recipe_id] = recipe
        if not self._locks.busy(recipe_id):
            async with self.media_lock(recipe_id):
                pass  # removing the folder is part of releasing the lock

    @callback
    def find_by_url(self, url: str) -> dict[str, Any] | None:
        """Return an existing recipe for this source URL."""
        norm = normalize_url(url)
        for recipe in self.recipes.values():
            src = (recipe.get("source") or {}).get("url")
            if src and normalize_url(src) == norm:
                return recipe
        return None


def folder_name(recipe: dict[str, Any]) -> str:
    """Media folder name: readable title plus the id, which keeps it unique."""
    slug = slugify(recipe.get("title") or "", separator="-")[:60].strip("-")
    return f"{slug}-{recipe['id']}" if slug and slug != "unknown" else recipe["id"]


def _rename(old: Path, new: Path) -> bool:
    """Rename a media folder (blocking). True when the new name is now valid."""
    if new.exists():
        return False
    if not old.exists():
        return True  # nothing on disk yet; the new name is used from now on
    try:
        old.rename(new)
    except OSError as err:
        _LOGGER.warning("Could not rename %s to %s: %s", old, new, err)
        return False
    return True


def normalize_url(url: str) -> str:
    """Normalize a URL for duplicate detection."""
    from urllib.parse import urlsplit  # noqa: PLC0415

    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.")
    path = parts.path.rstrip("/")
    return f"{host}{path}"


class UsageLog:
    """How often each function of the app is used (usage.py), in its own Store."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, 1, USAGE_KEY)
        self._data: dict[str, Any] = {}
        self._waiting = False  # a write is planned

    async def async_load(self, today: date) -> None:
        """Read the counts, or start counting."""
        stored = await self._store.async_load()
        self._data = usage.load(stored, today)
        if self._data["since"] != (stored or {}).get("since"):
            self._save_later()

    @callback
    def async_add(self, body: Any, today: date) -> dict[str, Any]:
        """Count a batch from the app. ValueError when it is not one."""
        batch_id, days, refused = usage.read_batch(body, today)
        counted = usage.add(self._data, batch_id, days, today)
        if counted:
            self._save_later()
        return {"counted": counted, "refused": refused}

    def overview(self, today: date) -> dict[str, Any]:
        """Every function with its counts."""
        return usage.overview(self._data, today)

    def _save_later(self) -> None:
        # Planned once: a new call would push the write further and further away. Home Assistant
        # writes what is waiting when it stops.
        if not self._waiting:
            self._waiting = True
            self._store.async_delay_save(self._to_save, USAGE_SAVE_DELAY)

    def _to_save(self) -> dict[str, Any]:
        self._waiting = False
        return self._data

    async def async_stop(self) -> None:
        """Write what is waiting (the integration is reloaded)."""
        if self._waiting:
            await self._store.async_save(self._to_save())
