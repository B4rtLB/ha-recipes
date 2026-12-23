"""The processing pipeline: source -> media + AI extraction -> stored recipe."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
import json
import logging
from pathlib import Path
import time
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import ai, debuglog, edit, faithful, preprocess, sources, video
from .const import (
    CONF_AI_TASK_ENTITY,
    CONF_EXTRACTION_MODE,
    CONF_LANGUAGE,
    CONF_NOTIFY_SERVICE,
    CONF_STT_ENTITY,
    CONF_TRANSCRIBE,
    DEFAULT_EXTRACTION_MODE,
    DEFAULT_LANGUAGE,
    EXTRACTION_LEAN,
    EXTRACTION_MODES,
    LANGUAGE_SOURCE,
    MAX_TRANSCRIBE_SECONDS,
    STATUS_ERROR,
    STATUS_PROCESSING,
    STATUS_QUEUED,
    STATUS_READY,
)
from .store import RecipeStore, utcnow_iso

_LOGGER = logging.getLogger(__name__)

IMAGE_MAX = 15 * 1024 * 1024
CAPTION_IS_ENOUGH = 350  # characters; shorter captions get a transcript as well
DEBUG_FILE = "debug.json"


class DebugLog:
    """What happened while processing one recipe; saved as debug.json in its media folder."""

    def __init__(self) -> None:
        """Start a new record."""
        self.data: dict[str, Any] = {"started": utcnow_iso(), "timings": {}, "errors": [], "ai": {}}

    @contextmanager
    def step(self, name: str) -> Iterator[None]:
        """Time one step (seconds)."""
        started = time.monotonic()
        try:
            yield
        finally:
            timings = self.data["timings"]
            timings[name] = round(timings.get(name, 0) + time.monotonic() - started, 2)


class RecipeProcessor:
    """Queue that processes one recipe at a time (the HA host is a laptop)."""

    def __init__(self, hass: HomeAssistant, store: RecipeStore, options: dict[str, Any]) -> None:
        """Initialize."""
        self.hass = hass
        self.store = store
        self.options = options
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task | None = None
        self.cookie_file: Path = Path(hass.config.path(".storage", "recipes_instagram_cookies.txt"))
        # Results of "re-run AI only" that wait for a confirm, per recipe (not persisted).
        self.experiments: dict[str, dict[str, Any]] = {}

    @property
    def session(self) -> aiohttp.ClientSession:
        """Shared aiohttp session."""
        return async_get_clientsession(self.hass)

    def start(self) -> None:
        """Start the worker and re-queue unfinished work."""
        self._worker = self.hass.async_create_background_task(self._run(), "recipes worker")
        for recipe in self.store.recipes.values():
            if recipe.get("status") in (STATUS_QUEUED, STATUS_PROCESSING):
                self._queue.put_nowait(recipe["id"])

    async def stop(self) -> None:
        """Stop the worker."""
        if self._worker:
            self._worker.cancel()

    def enqueue(self, recipe_id: str) -> None:
        """Add a recipe to the processing queue."""
        self.store.async_update(recipe_id, {"status": STATUS_QUEUED, "error": None})
        self._queue.put_nowait(recipe_id)

    async def _run(self) -> None:
        while True:
            recipe_id = await self._queue.get()
            if recipe_id not in self.store.recipes:
                continue
            await self._wait_for_ai()
            if recipe_id not in self.store.recipes:  # deleted while waiting
                continue
            try:
                await self.process(recipe_id)
            except asyncio.CancelledError:
                raise
            except Exception as err:  # keep the worker alive whatever happens
                _LOGGER.exception("Processing recipe %s failed", recipe_id)
                if recipe_id in self.store.recipes:
                    self.store.async_update(
                        recipe_id, {"status": STATUS_ERROR, "error": friendly_error(err), "progress": None}
                    )
                    await self._notify(recipe_id, failed=True)

    async def _wait_for_ai(self, timeout: float = 180) -> None:
        """Right after a restart the AI Task entity is not there yet; give it time to load.

        After ``timeout`` the recipe is processed anyway and fails with the normal error.
        """
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            entity_id = self.options.get(CONF_AI_TASK_ENTITY) or ai.default_ai_task_entity(self.hass)
            state = self.hass.states.get(entity_id) if entity_id else None
            if state is not None and state.state != "unavailable":
                return
            await asyncio.sleep(2)

    # ------------------------------------------------------------------ steps

    def _set(self, recipe_id: str, **changes: Any) -> None:
        self.store.async_update(recipe_id, changes)

    async def process(self, recipe_id: str) -> None:
        """Process a single recipe end to end and keep a debug record of it.

        Holds this recipe's media lock throughout (other recipes' photos don't wait). On
        release the folder gets its title's name, or is removed if the recipe was deleted.
        """
        dbg = DebugLog()
        async with self.store.media_lock(recipe_id):
            try:
                await self._process(recipe_id, dbg)
            except asyncio.CancelledError:
                raise
            except Exception as err:
                dbg.data["errors"].append(f"{type(err).__name__}: {err}")
                raise
            finally:
                await self._write_debug(recipe_id, dbg.data)

    async def _process(self, recipe_id: str, dbg: DebugLog) -> None:
        recipe = self.store.recipes[recipe_id]
        folder = self.store.media_dir(recipe_id)
        await self.hass.async_add_executor_job(lambda: folder.mkdir(parents=True, exist_ok=True))
        self._set(recipe_id, status=STATUS_PROCESSING, progress="Reading source")

        with dbg.step("collect"):
            material, attachments, media, source, notes = await self._collect(recipe_id, folder, dbg)
        dbg.data["material"] = material
        dbg.data["attachments"] = [p.name for p in attachments]

        if not material and not attachments:
            raise ValueError("Nothing found to read a recipe from (empty caption and no video audio)")

        self._set(recipe_id, progress="Writing recipe", media=media, source=source)
        mode = self.mode()
        dbg.data["mode"] = mode
        with dbg.step("ai"):
            data = await self._read_recipe(material, attachments, dbg.data.get("jsonld"), mode, dbg.data["ai"])

        if data.get("recipe_found") is False:
            self._set(
                recipe_id,
                status=STATUS_ERROR,
                title=recipe.get("title") or data.get("title") or "No recipe found",
                error="No recipe found in this post. Is the recipe in the comments or behind a link in bio?",
                media=media,
                progress=None,
            )
            await self._notify(recipe_id, failed=True)
            return

        fields = self._fields(data, dbg.data.get("jsonld"), dbg.data["ai"])
        if not media.get("image") and media.get("poster"):
            media["image"] = media["poster"]
        # An edited recipe is kept as "your version" before the new read replaces it.
        fields = edit.before_reread(self.store.recipes[recipe_id], fields)
        self._set(
            recipe_id,
            **fields,
            media=media,
            source=source,
            status=STATUS_READY,
            progress=None,
            error=None,
            pipeline_notes=notes,
        )
        self.store.async_log_amounts(recipe_id, dbg.data["ai"].get("amounts"))
        await self._notify(recipe_id)  # the folder gets its readable name when the lock is released

    async def _collect(
        self, recipe_id: str, folder: Path, dbg: DebugLog
    ) -> tuple[list[str], list[Path], dict[str, Any], dict[str, Any], list[str]]:
        """Gather everything the AI gets to read: text material and attachments."""
        recipe = self.store.recipes[recipe_id]
        source = recipe.get("source") or {}
        url: str | None = source.get("url")
        if url and sources.is_asset_url(url):
            # An older share picked a script/CDN link; look for the real one.
            better = sources.best_url(recipe.get("shared"), recipe.get("input_text"))
            source = {"url": better, "platform": sources.detect_platform(better)} if better else {}
            url = better
            self.store.async_update(recipe_id, {"source": source})
        page = sources.stored_page(recipe)  # the page the phone sent with the share
        platform = source.get("platform") or (
            sources.detect_platform(url) if url else ("text" if recipe.get("input_text") or page else "upload")
        )
        attachments: list[Path] = []
        media: dict[str, Any] = dict(recipe.get("media") or {})
        notes: list[str] = []
        dbg.data.update(
            shared=recipe.get("shared"), input_text=recipe.get("input_text"), url=url, platform=platform, notes=notes
        )

        # 1. Shared text (copied from somewhere, or a saved note): "input_text" above ---------
        # The material is built from these pieces at the end (debuglog.material), so
        # debug.json keeps each of them once.

        # 2. Uploaded file (image / PDF from the share sheet) ---------------------
        upload = recipe.get("upload")
        if upload:
            path = folder / upload
            if path.exists():
                if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic", ".webp"):
                    # Normalize to JPEG: the AI and Safari both handle that best.
                    ok = await self.hass.async_add_executor_job(
                        lambda: video.save_image(path.read_bytes(), folder / "image.jpg")
                    )
                    if ok:
                        media["image"] = "image.jpg"
                        attachments.append(folder / "image.jpg")
                    else:
                        attachments.append(path)
                else:
                    attachments.append(path)

        # 3. Social video --------------------------------------------------------
        if url and platform in ("tiktok", "instagram", "youtube"):
            self._set(recipe_id, progress="Downloading video")
            with dbg.step("download"):
                social = await self._social(url, platform, folder, media, notes)
            dbg.data["caption"] = social.get("text") or None
            dbg.data["download"] = {
                "author": social.get("author"),
                "canonical_url": social.get("canonical_url"),
                "video": {k: media.get(k) for k in ("video", "width", "height", "duration", "has_audio")},
            }
            if social.get("canonical_url"):
                source["url_canonical"] = social["canonical_url"]
            if social.get("author"):
                source["author"] = social["author"]
            caption_len = len(social.get("text") or "")
            have_text = _looks_like_recipe(social.get("text", "")) or _looks_like_recipe(
                recipe.get("input_text") or ""
            )
            if (
                media.get("video")
                and self.options.get(CONF_TRANSCRIBE, True)
                and (caption_len < CAPTION_IS_ENOUGH or not have_text)
            ):
                self._set(recipe_id, progress="Listening to video")
                with dbg.step("transcribe"):
                    transcript = await self._transcribe(folder / media["video"], social.get("text", ""))
                dbg.data["transcript"] = transcript
                if transcript:
                    notes.append("transcribed")

        # 4. Regular web page ----------------------------------------------------
        elif page is not None or (url and not recipe.get("input_text")):
            self._set(recipe_id, progress="Reading web page")
            with dbg.step("web"):
                if page is not None:
                    # the page came from the phone with the share: no need to fetch it again
                    notes.append("page from the share sheet")
                    web = page
                    if url and web.jsonld and not web.page_text:
                        # shared before the page text was kept: try the server (some sites block it)
                        try:
                            fetched = await sources.fetch_web(self.session, url)
                            web.page_text = fetched.page_text
                        except (aiohttp.ClientError, TimeoutError) as err:
                            notes.append(f"page text not available: {type(err).__name__}")
                else:
                    web = await sources.fetch_web(self.session, url)
            dbg.data["web_text"] = web.text
            dbg.data["page_text"] = web.page_text
            if web.jsonld:
                dbg.data["jsonld"] = sources.slim_jsonld(web.jsonld)
            if web.canonical_url:
                source["url_canonical"] = web.canonical_url
            if web.image_url and not media.get("image"):
                await self._save_remote_image(web.image_url, folder, media, referer=url)

        if url and recipe.get("input_text") and platform in ("web",) and not media.get("image"):
            # Text shared together with a web link: grab the page photo if we have none.
            try:
                web = await sources.fetch_web(self.session, url)
                if web.image_url:
                    await self._save_remote_image(web.image_url, folder, media, referer=url)
            except (aiohttp.ClientError, TimeoutError):
                pass

        return debuglog.material(dbg.data), attachments, media, {**source, "platform": platform}, notes

    def mode(self, override: str | None = None) -> str:
        """The extraction mode: classic (the AI does everything) or lean (small models)."""
        mode = override or self.options.get(CONF_EXTRACTION_MODE, DEFAULT_EXTRACTION_MODE)
        return mode if mode in EXTRACTION_MODES else DEFAULT_EXTRACTION_MODE

    async def _read_recipe(
        self,
        material: list[str],
        attachments: list[Path],
        jsonld: dict[str, Any] | None,
        mode: str,
        record: dict[str, Any],
        instruction: str | None = None,
        prompt: str | None = None,
    ) -> dict[str, Any]:
        """Material in, recipe data in the full shape out (ready for ``ai.normalize``).

        Classic: one big prompt, the AI converts and calculates. Lean: the material is cut
        down first, the AI returns raw strings and the parser does the units and timers; a
        JSON-LD recipe skips the AI for ingredients and steps altogether.
        """
        language = self.options.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)
        record["mode"] = mode
        if mode != EXTRACTION_LEAN:
            prompt = prompt or ai.build_prompt("\n\n".join(material) or "(see attachment)", language, instruction)
            data = await self._extract(prompt, attachments, record)
            ref = None if attachments else self._reference(jsonld)
            if ref is None or data.get("recipe_found") is False:
                record["source_check"] = []
                return data
            return await self._check_source(data, ref, prompt, attachments, material, language, record)

        if any(block.startswith("SCHEMA.ORG") for block in material):
            # lean mode reads the JSON-LD as before; the page text next to it is for classic
            material = [block for block in material if not block.startswith("WEB PAGE TEXT (the same page")]
        prepared = preprocess.prepare(material)
        record["prepared"] = prepared
        record["prepared_chars"] = sum(len(p) for p in prepared)
        shortcut = None if (attachments or prompt) else self._jsonld_shortcut(jsonld, language)
        if shortcut is not None:
            record["shortcut"] = "jsonld"
            return await self._finish_shortcut(shortcut, language, record, instruction)
        prompt = prompt or ai.build_lean_prompt("\n\n".join(prepared) or "(see attachment)", language, instruction)
        data = await self._extract(prompt, attachments, record)
        return ai.lean_to_full(data) if data.get("recipe_found") is not False else data

    @staticmethod
    def _reference(jsonld: dict[str, Any] | None) -> dict[str, Any] | None:
        """What the page's JSON-LD says, to check the AI's reading against."""
        return faithful.reference(sources.jsonld_to_data(jsonld)) if jsonld else None

    def _fields(self, data: dict[str, Any], jsonld: dict[str, Any] | None, record: dict[str, Any]) -> dict[str, Any]:
        """AI output -> recipe fields: cleaned up, the source's own times, what differs from the source."""
        fields = faithful.anchor(ai.normalize(data), None if record.get("shortcut") else self._reference(jsonld))
        fields["source_check"] = list(record.get("source_check") or [])
        # where the parser and the AI read an amount differently (amounts.py): debug.json and the log
        record["amounts"] = fields.pop("amount_log", [])
        return fields

    async def _check_source(
        self,
        data: dict[str, Any],
        ref: dict[str, Any],
        prompt: str,
        attachments: list[Path],
        material: list[str],
        language: str,
        record: dict[str, Any],
    ) -> dict[str, Any]:
        """Hold the reading against the JSON-LD; read once more when it differs, keep the better one."""
        text = "\n\n".join(material)
        same = language == LANGUAGE_SOURCE

        def review(found: dict[str, Any]) -> faithful.Review:
            return faithful.review(faithful.anchor(ai.normalize(found), ref), ref, text, same)

        first = review(data)
        record["check"] = {"first": [*first.problems, *first.hints]}
        if not first.score:
            record["source_check"] = []
            return data
        retry: dict[str, Any] = {}
        record["retry"] = retry
        try:
            again = await self._extract(prompt + faithful.retry_note(first), attachments, retry)
        except (ValueError, HomeAssistantError, TimeoutError) as err:
            retry["error"] = f"{type(err).__name__}: {err}"
            record["source_check"] = first.problems
            return data
        second = review(again) if again.get("recipe_found") is not False else None
        record["check"]["retry"] = [*second.problems, *second.hints] if second else ["no recipe found"]
        if second is not None and second.score <= first.score:
            record["check"]["kept"] = "retry"
            record["source_check"] = second.problems
            # the developer view shows the output that was kept; the first one stays next to it
            record["first_output"], record["output"] = record.get("output"), retry.get("output")
            return again
        record["check"]["kept"] = "first"
        record["source_check"] = first.problems
        return data

    @staticmethod
    def _jsonld_shortcut(jsonld: dict[str, Any] | None, language: str) -> dict[str, Any] | None:
        """Recipe data straight from schema.org JSON-LD, when it is complete and in our language."""
        if not jsonld:
            return None
        data = sources.jsonld_to_data(jsonld)
        if data is None:
            return None
        if language == LANGUAGE_SOURCE:
            return data
        text = " ".join(data["steps"][:3])
        return data if ai.guess_language(text) == language else None  # else the AI translates it

    async def _finish_shortcut(
        self, data: dict[str, Any], language: str, record: dict[str, Any], instruction: str | None
    ) -> dict[str, Any]:
        """Tags and a description for a JSON-LD recipe from a very small AI call."""
        full = ai.lean_to_full(data)
        record["ingredient_count"] = sum(len(g["items"]) for g in full["ingredient_groups"])
        try:
            reply = await self._extract(ai.build_tags_prompt(data, language, instruction), [], record)
            tags = reply.get("tags")
            full["tags"] = tags if isinstance(tags, list) else []
            if reply.get("description") and not data.get("description"):
                full["description"] = reply["description"]
        except (ValueError, HomeAssistantError, TimeoutError) as err:
            # Never lose a recipe over a missing tag: ai.normalize still guesses the protein.
            record["tags_error"] = f"{type(err).__name__}: {err}"
            _LOGGER.info("Tag step failed, saving the recipe without AI tags: %s", err)
        full.pop("_hints", None)
        return full

    async def _extract(self, prompt: str, attachments: list[Path], record: dict[str, Any]) -> dict[str, Any]:
        """The AI step on its own: prompt + attachments in, parsed JSON out."""
        entity_id = self.options.get(CONF_AI_TASK_ENTITY) or ai.default_ai_task_entity(self.hass)
        if not entity_id:
            raise ValueError("No AI Task entity configured (Settings → Recipes → Configure)")
        record.update(entity=entity_id, prompt=prompt)
        text = await ai.run_ai_task(self.hass, entity_id, prompt, attachments)
        record["output"] = text
        try:
            return ai.parse_json(text)
        except ValueError:
            _LOGGER.debug("Unparseable AI output: %s", text[:2000])
            record["unparseable_output"] = text
            text = await ai.run_ai_task(
                self.hass, entity_id, prompt + "\n\nReturn ONLY valid JSON this time.", attachments
            )
            record["output"] = text
            return ai.parse_json(text)

    # ------------------------------------------------------------- debugging

    async def _write_debug(self, recipe_id: str, data: dict[str, Any]) -> None:
        """Save the debug record next to the media (not in the Store, which stays small)."""
        recipe = self.store.recipes.get(recipe_id)
        if recipe is None:
            return  # deleted meanwhile
        data.update(finished=utcnow_iso(), status=recipe.get("status"), error=recipe.get("error"))
        path = self.store.media_dir(recipe_id) / DEBUG_FILE

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            # each text once (debuglog.pack), and no indentation: the file can hold a whole page
            path.write_text(json.dumps(debuglog.pack(data), ensure_ascii=False, separators=(",", ":")))

        try:
            await self.hass.async_add_executor_job(write)
        except OSError as err:
            _LOGGER.debug("Could not write %s: %s", path, err)

    async def read_debug(self, recipe_id: str) -> dict[str, Any] | None:
        """The debug record of the last processing run, if there is one."""
        path = self.store.media_dir(recipe_id) / DEBUG_FILE

        def read() -> dict[str, Any] | None:
            try:
                data = json.loads(path.read_text())
            except (OSError, ValueError):
                return None
            return debuglog.unpack(data) if isinstance(data, dict) else None

        return await self.hass.async_add_executor_job(read)

    async def rerun_ai(
        self,
        recipe_id: str,
        instruction: str | None = None,
        prompt: str | None = None,
        mode: str | None = None,
    ) -> dict[str, Any]:
        """Run only the AI step again on the cached material. Nothing is saved.

        ``mode`` ("classic" or "lean") compares the two ways of reading on the same material;
        without it the configured mode is used.
        """
        dbg = await self.read_debug(recipe_id)
        if not dbg or not (dbg.get("material") or dbg.get("attachments")):
            raise ValueError("No cached material for this recipe yet. Use “Read recipe again” first.")
        if mode is not None and mode not in EXTRACTION_MODES:
            raise ValueError(f"Unknown mode: {mode}")
        folder = self.store.media_dir(recipe_id)
        names = [n for n in dbg.get("attachments") or [] if isinstance(n, str) and "/" not in n]
        attachments = await self.hass.async_add_executor_job(
            lambda: [folder / n for n in names if (folder / n).is_file()]
        )
        record: dict[str, Any] = {"at": utcnow_iso(), "instruction": instruction or None}
        started = time.monotonic()
        data = await self._read_recipe(
            dbg.get("material") or [], attachments, dbg.get("jsonld"), self.mode(mode), record, instruction, prompt
        )
        record["seconds"] = round(time.monotonic() - started, 2)
        found = data.get("recipe_found") is not False
        record["fields"] = self._fields(data, dbg.get("jsonld"), record) if found else None
        self.experiments[recipe_id] = record
        return record

    async def apply_experiment(self, recipe_id: str) -> None:
        """Save the result of the last AI re-run as the recipe."""
        record = self.experiments.pop(recipe_id, None)
        if not record or not record.get("fields"):
            raise ValueError("Nothing to save. Re-run the AI first.")
        fields = edit.before_reread(self.store.recipes[recipe_id], record["fields"])
        self._set(recipe_id, **fields, status=STATUS_READY, error=None, progress=None)
        self.store.async_log_amounts(recipe_id, record.get("amounts"))
        await self.store.async_rename_media(recipe_id)
        dbg = await self.read_debug(recipe_id) or {}
        dbg["ai"] = {
            k: record.get(k)
            for k in ("entity", "prompt", "output", "first_output", "instruction", "at", "mode", "prepared", "shortcut", "check", "retry", "source_check", "amounts")
        }
        dbg["mode"] = record.get("mode")
        dbg.pop("prepared", None)  # files before debuglog had it here too; it is in "ai"
        dbg.setdefault("timings", {})["ai"] = record.get("seconds")
        await self._write_debug(recipe_id, dbg)

    async def _social(
        self, url: str, platform: str, folder: Path, media: dict[str, Any], notes: list[str]
    ) -> dict[str, Any]:
        """Download the video and caption of a TikTok/Instagram/YouTube post."""
        result: dict[str, Any] = {}
        info = None
        # 1) without login, 2) with Instagram cookies if the user saved them
        attempts: list[Path | None] = [None]
        if platform == "instagram" and await self.hass.async_add_executor_job(self.cookie_file.exists):
            attempts.append(self.cookie_file)
        for cookie in attempts:
            try:
                info = await self.hass.async_add_executor_job(video.download_video, url, folder, cookie)
                if cookie:
                    notes.append("used instagram cookies")
                break
            except video.VideoError as err:
                _LOGGER.info("yt-dlp could not get %s (cookies=%s): %s", url, bool(cookie), err)
                notes.append(f"yt-dlp{' +cookies' if cookie else ''}: {str(err)[:200]}")

        if info:
            result["text"] = info.get("description") or ""
            result["author"] = info.get("uploader")
            result["canonical_url"] = info.get("webpage_url")
            if info.get("path"):
                media.update(
                    video="video.mp4",
                    width=info.get("width"),
                    height=info.get("height"),
                    duration=info.get("duration"),
                    has_audio=info.get("has_audio", True),
                )
            if info.get("thumbnail"):
                await self._save_remote_image(info["thumbnail"], folder, media, key="poster", referer=url)

        if not result.get("text") or not (media.get("video") or media.get("poster")):
            meta = await sources.fetch_social_meta(self.session, url)
            if meta:
                notes.append("og-meta fallback")
                if meta.text and not result.get("text"):
                    result["text"] = meta.text
                if meta.image_url and not media.get("poster"):
                    await self._save_remote_image(meta.image_url, folder, media, key="poster")

        if media.get("video") and not media.get("poster"):
            ok = await self.hass.async_add_executor_job(
                video.poster_from_video, folder / "video.mp4", folder / "poster.jpg"
            )
            if ok:
                media["poster"] = "poster.jpg"
        return result

    async def _save_remote_image(
        self, url: str, folder: Path, media: dict[str, Any], *, key: str = "image", referer: str | None = None
    ) -> None:
        try:
            data, _ = await sources.download_file(self.session, url, IMAGE_MAX, referer=referer)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            _LOGGER.debug("Image download failed %s: %s", url, err)
            return
        name = f"{key}.jpg"
        if await self.hass.async_add_executor_job(video.save_image, data, folder / name):
            media[key] = name

    async def _transcribe(self, video_path: Path, caption: str) -> str | None:
        """Speech-to-text of the video's audio via the configured STT entity."""
        from homeassistant.components import stt  # noqa: PLC0415

        entity_id = self.options.get(CONF_STT_ENTITY)
        if not entity_id:
            ids = [e for e in self.hass.states.async_entity_ids("stt") if "openai" in e] or list(
                self.hass.states.async_entity_ids("stt")
            )
            entity_id = ids[0] if ids else None
        if not entity_id:
            return None
        engine = stt.async_get_speech_to_text_entity(self.hass, entity_id)
        if engine is None:
            return None
        audio = video_path.with_name("audio.ogg")
        ok = await self.hass.async_add_executor_job(
            video.extract_audio, video_path, audio, MAX_TRANSCRIBE_SECONDS
        )
        if not ok:
            return None
        data = await self.hass.async_add_executor_job(audio.read_bytes)
        await self.hass.async_add_executor_job(audio.unlink)

        language = ai.guess_language(caption)
        supported = engine.supported_languages
        if supported and language not in supported:
            language = next((lang for lang in supported if lang.startswith(language)), supported[0])
        metadata = stt.SpeechMetadata(
            language=language,
            format=stt.AudioFormats.OGG,
            codec=stt.AudioCodecs.OPUS,
            bit_rate=stt.AudioBitRates.BITRATE_16,
            sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
            channel=stt.AudioChannels.CHANNEL_MONO,
        )

        async def stream() -> AsyncIterator[bytes]:
            yield data

        try:
            result = await engine.internal_async_process_audio_stream(metadata, stream())
        except Exception as err:  # STT providers raise a variety of errors
            _LOGGER.info("Transcription failed: %s", err)
            return None
        if result.result == stt.SpeechResultState.SUCCESS and result.text:
            return result.text
        return None

    async def _notify(self, recipe_id: str, failed: bool = False) -> None:
        service = (self.options.get(CONF_NOTIFY_SERVICE) or "").strip()
        recipe = self.store.recipes.get(recipe_id) or {}
        if not service:
            return
        domain, _, name = service.partition(".")
        if not name:
            domain, name = "notify", domain
        title = recipe.get("title") or "Recipe"
        message = (
            f"Couldn't save: {recipe.get('error')}" if failed else "Saved to your recipes."
        )
        try:
            if self.hass.states.get(service) is not None:
                # notify entity (e.g. notify.barts_iphone)
                await self.hass.services.async_call(
                    "notify", "send_message", {"entity_id": service, "title": title, "message": message}, blocking=False
                )
                return
            # a notify service; the phone's own is called notify.mobile_app_<device>, so that is tried too
            for candidate in (name, f"mobile_app_{name}"):
                if self.hass.services.has_service(domain, candidate):
                    await self.hass.services.async_call(
                        domain, candidate, {"title": title, "message": message, "data": {"tag": f"recipe-{recipe_id}"}}, blocking=False
                    )
                    return
            _LOGGER.warning("Notification not sent: no notify entity or service called %s (Settings → Notify)", service)
        except Exception as err:  # never fail a recipe on a notification
            _LOGGER.warning("Notification failed: %s", err)


def friendly_error(err: Exception) -> str:
    """Short, human error message for the app."""
    if isinstance(err, aiohttp.ClientResponseError):
        if err.status == 404:
            return "This page doesn't exist (404). Check the link."
        if err.status in (401, 403):
            return f"The website blocked the request ({err.status})."
        return f"The website returned an error ({err.status})."
    if isinstance(err, (aiohttp.ClientError, TimeoutError)):
        return "Couldn't reach the website. Try again later."
    return str(err) or type(err).__name__


def _looks_like_recipe(text: str) -> bool:
    """Does a caption already contain amounts? (then a transcript adds little)."""
    import re  # noqa: PLC0415

    amounts = re.findall(
        r"\b\d+(?:[.,/]\d+)?\s*(?:g|kg|ml|l|tbsp|tsp|el|tl|cups?|oz|lbs?|gram|grams|cloves?|teen|tenen)\b",
        text,
        re.IGNORECASE,
    )
    return len(amounts) >= 3


INPUT_TEXT_MAX = 20000  # characters of shared text kept (a recipe is far shorter; a page is read as a page)


def read_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """What a webhook/API payload shares: {"url", "fields"} with the fields of a new record.

    Blocking (link picking and page parsing run regular expressions over up to a megabyte of
    HTML): call it in an executor.
    """
    raw_url = payload.get("url")
    if isinstance(raw_url, list):
        raw_url = "\n".join(str(u) for u in raw_url)
    raw_url = str(raw_url or "")
    text = str(payload.get("text") or "")
    url = sources.best_url(raw_url, text)
    shared = "\n".join(x for x in (raw_url, text) if x).strip()
    if url and text.strip() == url:
        text = ""
    page: dict[str, Any] = {}
    if sources.is_html(text):
        # The phone sent the page itself (the shortcut reads it there, so sites that block servers
        # work), or an app shared a whole page without a link: keep only its recipe text, photo and
        # recipe data (sources.page_fields), never the scripts and ads around them.
        try:
            page = sources.page_fields(text, url)
            text = ""
        except Exception:  # noqa: BLE001 - with a link the server fetches the page itself
            _LOGGER.debug("Could not read the shared page", exc_info=True)
            text = "" if url else text
        if not text:
            shared = raw_url.strip() or url or ""  # not the page itself: it can be a megabyte of scripts

    fields: dict[str, Any] = {"status": STATUS_QUEUED}
    if shared:
        # What the share sheet sent, kept for repairs and debugging.
        fields["shared"] = shared[:6000]
    if url:
        fields["source"] = {"url": url, "platform": sources.detect_platform(url)}
    fields.update(page)
    if text and len(text) > 40 and (not url or len(text) > len(url) + 40):
        # Shared text that contains a recipe (e.g. copied from somewhere)
        fields["input_text"] = text[:INPUT_TEXT_MAX]
    return {"url": url, "fields": fields}


async def async_new_recipe_from_payload(
    hass: HomeAssistant, store: RecipeStore, payload: dict[str, Any]
) -> tuple[dict[str, Any], bool]:
    """Create a recipe record from a webhook/API payload.

    Returns (recipe, created). Existing URLs are not duplicated unless force=True. The payload
    is read in an executor; the duplicate check and the Store write stay on the event loop, with
    nothing awaited in between.
    """
    shared = await hass.async_add_executor_job(read_payload, payload)
    url = shared["url"]
    if url and not payload.get("force") and (existing := store.find_by_url(url)):
        return existing, False
    return store.async_create(shared["fields"]), True


async def save_upload(
    hass: HomeAssistant, store: RecipeStore, recipe_id: str, filename: str, content: bytes
) -> str:
    """Store an uploaded file in the recipe's folder, return its name."""
    suffix = Path(filename or "upload.jpg").suffix.lower() or ".jpg"
    if suffix not in (".jpg", ".jpeg", ".png", ".heic", ".webp", ".pdf"):
        suffix = ".jpg"
    name = f"upload{suffix}"
    await hass.async_add_executor_job(video.write_bytes, store.media_dir(recipe_id) / name, content)
    return name


__all__ = ["RecipeProcessor", "async_new_recipe_from_payload", "read_payload", "save_upload"]
