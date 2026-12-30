"""HTTP: the web app, the JSON API, media streaming and the share webhook."""

from __future__ import annotations

from datetime import timedelta
from http import HTTPStatus
import logging
from pathlib import Path
import re
import uuid
from typing import TYPE_CHECKING, Any

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import slugify

from .const import (
    CONF_AI_TASK_ENTITY,
    CONF_LANGUAGE,
    CONF_NOTIFY_SERVICE,
    CONF_STT_ENTITY,
    CONF_TODO_ENTITY,
    CONF_TRANSCRIBE,
    CONF_WEBHOOK_ID,
    DEFAULT_LANGUAGE,
    DOMAIN,
    LANGUAGES,
    SIGNED_URL_HOURS,
    STATUS_ERROR,
    STATUS_READY,
    TAG_GROUPS,
    URL_API,
    URL_APP,
    VERSION,
)
from . import ah_match, check, cooked, debuglog, edit, pantry, pdf, usage, video
from .pipeline import async_new_recipe_from_payload, save_upload
from .store import utcnow_iso
from .week import week_until

if TYPE_CHECKING:
    from . import RecipesData

_LOGGER = logging.getLogger(__name__)

FRONTEND = Path(__file__).parent / "frontend"
MEDIA_NAMES = re.compile(r"^(video\.mp4|poster\.jpg|image\.jpg|photo-[0-9a-f]{8}\.jpg|upload\.(jpg|jpeg|png|heic|webp|pdf))$")
PHOTO_NAME = re.compile(r"^photo-[0-9a-f]{8}\.jpg$")
MAX_UPLOAD = 40 * 1024 * 1024

SUMMARY_KEYS = (
    "id", "title", "status", "progress", "error", "created", "updated", "total_min",
    "prep_min", "cook_min", "tags", "favorite", "servings", "rating",
)


def _data(hass: HomeAssistant) -> RecipesData:
    return hass.data[DOMAIN]


def _media_url(hass: HomeAssistant, recipe_id: str, name: str | None) -> str | None:
    if not name:
        return None
    return async_sign_path(
        hass, f"{URL_API}/media/{recipe_id}/{name}", timedelta(hours=SIGNED_URL_HOURS)
    )


def serialize(hass: HomeAssistant, recipe: dict[str, Any], *, full: bool) -> dict[str, Any]:
    """Recipe as returned to the app (with signed media URLs)."""
    media = recipe.get("media") or {}
    rid = recipe["id"]
    image = media.get("image") or media.get("poster")
    out: dict[str, Any]
    if full:
        out = {k: v for k, v in recipe.items() if k not in ("input_text", "upload", "page_text", "page_body", "page_image", "page_jsonld", "source_check", "amount_check", "steps_check", "unheard", "versions", "week_added", "check_ok", "cooked", "last_cooked")}
        out["restore"] = edit.restorable(recipe)
        out["staple_names"] = pantry.staple_names(recipe, _data(hass).store.staples)
        out["all_collections"] = _data(hass).store.collections  # their names, on a page opened directly
        if recipe.get("status") == "error" and recipe.get("input_text"):
            out["original_text"] = recipe["input_text"][:5000]
    else:
        out = {k: recipe.get(k) for k in SUMMARY_KEYS}
        out["platform"] = (recipe.get("source") or {}).get("platform")
        out["has_video"] = bool(media.get("video"))
        out["ingredients"] = [
            i["name"] for g in recipe.get("ingredient_groups") or [] for i in g.get("items") or [] if i.get("name")
        ]  # for the search
    out["week_until"] = week_until(recipe)
    out.update(cooked.summary(recipe))
    out["collections"] = list(recipe.get("collections") or [])
    out["check"] = check.open_problems(recipe, _data(hass).store.staples)
    if full:
        out["to_fix"] = len(check.to_fix(recipe, _data(hass).store.staples)) if out["check"] else 0
    out["image_url"] = _media_url(hass, rid, image)
    if full:
        out["poster_url"] = _media_url(hass, rid, media.get("poster") or media.get("image"))
        out["video_url"] = _media_url(hass, rid, media.get("video"))
        out["photos"] = [{"name": n, "url": _media_url(hass, rid, n)} for n in media.get("photos") or []]
        out["image_is_photo"] = bool(PHOTO_NAME.match(media.get("image") or ""))
    return out


def _sniff(head: bytes) -> str | None:
    """Detect common upload types from magic bytes."""
    if head.startswith(b"%PDF"):
        return ".pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG"):
        return ".png"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
        return ".heic"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return ".webp"
    return None


async def _read_payload(request: web.Request) -> tuple[dict[str, Any], tuple[str, bytes] | None]:
    """Read JSON, form or multipart bodies (Shortcuts can send all three)."""
    ctype = request.content_type or ""
    upload: tuple[str, bytes] | None = None
    payload: dict[str, Any] = {}
    if ctype.startswith("multipart/") or ctype == "application/x-www-form-urlencoded":
        form = await request.post()
        for key, value in form.items():
            if hasattr(value, "file"):
                content = value.file.read(MAX_UPLOAD + 1)
                if len(content) > MAX_UPLOAD:
                    raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=len(content))
                if content:
                    upload = (value.filename or "upload.jpg", content)
            elif isinstance(value, str) and value.strip():
                payload[key] = value.strip()
    elif ctype.startswith("image/") or ctype in ("application/pdf", "application/octet-stream") or (
        ctype not in ("application/json", "text/plain") and _sniff((await request.read())[:16])
    ):
        # Raw file body (iOS Shortcuts "File" request body)
        content = await request.read()
        if len(content) > MAX_UPLOAD:
            raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=len(content))
        ext = _sniff(content[:16]) or ".jpg"
        upload = (f"upload{ext}", content)
    elif ctype == "application/json" or (await request.text()).startswith("{"):
        try:
            payload = await request.json()
        except ValueError as err:
            raise web.HTTPBadRequest(text="Invalid JSON") from err
    else:
        body = (await request.text()).strip()
        if body:
            payload = {"text": body}
    if not isinstance(payload, dict):
        raise web.HTTPBadRequest(text="Expected an object")
    return payload, upload


async def create_from_request(hass: HomeAssistant, request: web.Request) -> dict[str, Any]:
    """Shared by the API POST and the webhook."""
    data = _data(hass)
    payload, upload = await _read_payload(request)
    if not payload and not upload:
        raise web.HTTPBadRequest(text="Send a url, text or file")
    if upload and not (payload.get("url") or payload.get("text")):
        payload["force"] = True
    recipe, created = await async_new_recipe_from_payload(hass, data.store, payload)
    if created:
        if upload:
            name = await save_upload(hass, data.store, recipe["id"], upload[0], upload[1])
            data.store.async_update(recipe["id"], {"upload": name, "source": recipe.get("source") or {"platform": "upload"}})
        data.processor.enqueue(recipe["id"])
    return {"id": recipe["id"], "created": created, "status": recipe.get("status"), "title": recipe.get("title")}


# ------------------------------------------------------------------ webhook


async def handle_webhook(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
    """Webhook used by the iOS share-sheet shortcut."""
    try:
        result = await create_from_request(hass, request)
    except web.HTTPException as err:
        return web.json_response({"ok": False, "error": err.text}, status=err.status)
    if result["created"]:
        message = "Saving recipe…"
    else:
        message = f"Already saved: {result.get('title') or 'recipe'}"
    return web.json_response({"ok": True, "message": message, **result})


# ------------------------------------------------------------------ app shell


class AppIndexView(HomeAssistantView):
    """Serve the web app (no auth: it signs in with HA OAuth itself)."""

    url = URL_APP
    extra_urls = [f"{URL_APP}/"]
    name = "recipes:app"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Return index.html."""
        hass: HomeAssistant = request.app["hass"]
        if request.path == URL_APP:
            raise web.HTTPFound(f"{URL_APP}/")
        html = await hass.async_add_executor_job((FRONTEND / "index.html").read_text)
        data = hass.data.get(DOMAIN)  # not there yet while HA is still starting
        html = html.replace("__VERSION__", data.asset_version if data else "starting")
        return web.Response(
            text=html, content_type="text/html",
            headers={"Cache-Control": "no-cache", "X-Frame-Options": "SAMEORIGIN"},
        )


class ServiceWorkerView(HomeAssistantView):
    """Service worker must live at the app scope."""

    url = f"{URL_APP}/sw.js"
    name = "recipes:sw"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Return sw.js."""
        hass: HomeAssistant = request.app["hass"]
        js = await hass.async_add_executor_job((FRONTEND / "sw.js").read_text)
        data = hass.data.get(DOMAIN)
        if data is None:
            raise web.HTTPServiceUnavailable
        js = js.replace("__VERSION__", data.asset_version)
        return web.Response(
            text=js, content_type="application/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": f"{URL_APP}/"},
        )


class ManifestView(HomeAssistantView):
    """Web app manifest."""

    url = f"{URL_APP}/manifest.webmanifest"
    name = "recipes:manifest"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Return the manifest."""
        hass: HomeAssistant = request.app["hass"]
        text = await hass.async_add_executor_job((FRONTEND / "manifest.webmanifest").read_text)
        return web.Response(text=text, content_type="application/manifest+json")


# ------------------------------------------------------------------ API


class RecipesListView(HomeAssistantView):
    """List and create recipes."""

    url = URL_API
    name = "api:recipes"

    async def get(self, request: web.Request) -> web.Response:
        """List recipes, newest first."""
        hass: HomeAssistant = request.app["hass"]
        recipes = sorted(_data(hass).store.recipes.values(), key=lambda r: r.get("created") or "", reverse=True)
        return self.json({
            "recipes": [serialize(hass, r, full=False) for r in recipes],
            "collections": _data(hass).store.collections,
            # the filter chips: groups in chip order (the app adds its own "Video" chip)
            "tag_groups": list(TAG_GROUPS.items()),
            # the app learns this here, so it needs no /settings call at start
            "is_admin": request["hass_user"].is_admin,
        })

    async def post(self, request: web.Request) -> web.Response:
        """Add a recipe from the app (url/text/file)."""
        hass: HomeAssistant = request.app["hass"]
        result = await create_from_request(hass, request)
        return self.json(result, HTTPStatus.CREATED if result["created"] else HTTPStatus.OK)


class RecipeView(HomeAssistantView):
    """Get, edit or delete one recipe."""

    url = URL_API + "/{recipe_id}"
    name = "api:recipes:recipe"

    async def get(self, request: web.Request, recipe_id: str) -> web.Response:
        """Return a full recipe."""
        hass: HomeAssistant = request.app["hass"]
        recipe = _data(hass).store.recipes.get(recipe_id)
        if recipe is None:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        return self.json(serialize(hass, recipe, full=True))

    async def patch(self, request: web.Request, recipe_id: str) -> web.Response:
        """Edit a recipe: simple fields, or its title, servings, ingredients, steps and tips.

        ``this_week`` (bool) puts it on the "This week" list or takes it off.
        ``check_ok`` (true) dismisses the "Check this" flag; a list of keys only those problems.
        The list can go with an edit (``guided``: true): the guided fixing saves both at once.
        ``cooked`` (bool, with an optional ``date``) adds or removes a day in the cooked log.
        ``collection`` (an id) with ``member`` (bool) puts it in a collection or takes it out.

        ``base_updated`` (the "updated" the editor started from) guards against
        overwriting a change made in the meantime.
        """
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        if recipe_id not in store.recipes:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        body = await request.json()
        if not isinstance(body, dict):
            return self.json_message("Expected an object", HTTPStatus.BAD_REQUEST)
        changes = {k: v for k, v in body.items() if k in {"favorite", "tags", "rating"}}
        if "rating" in changes:
            rating = changes["rating"]
            if rating is not None and not (isinstance(rating, int) and not isinstance(rating, bool) and 1 <= rating <= 5):
                return self.json_message("rating must be 1 to 5, or null", HTTPStatus.BAD_REQUEST)
        fine: list[str] = []
        if "check_ok" in body:
            if body == {"check_ok": True}:
                return self.json(serialize(hass, store.async_dismiss_check(recipe_id), full=True))
            try:
                fine = check.clean_keys(body["check_ok"])
            except ValueError as err:
                return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
            if len(body) == 1:
                return self.json(serialize(hass, store.async_dismiss_check(recipe_id, fine), full=True))
        if "collection" in body:
            if set(body) != {"collection", "member"} or not isinstance(body["collection"], str) or not isinstance(body["member"], bool):
                return self.json_message("Send collection and member", HTTPStatus.BAD_REQUEST)
            try:
                recipe = store.async_set_member(recipe_id, body["collection"], body["member"])
            except KeyError:
                return self.json_message("That collection was deleted", HTTPStatus.NOT_FOUND)
            return self.json(serialize(hass, recipe, full=True))
        if "cooked" in body:
            if not isinstance(body["cooked"], bool) or set(body) - {"cooked", "date"}:
                return self.json_message("cooked must be true or false, with at most a date", HTTPStatus.BAD_REQUEST)
            today = dt_util.now().date()
            try:
                day = cooked.parse_day(body.get("date"), today)
                recipe = store.async_set_cooked(recipe_id, body["cooked"], day, today)
            except ValueError as err:
                return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
            return self.json(serialize(hass, recipe, full=True))
        this_week = body.get("this_week")
        if "this_week" in body:
            if not isinstance(this_week, bool):
                return self.json_message("this_week must be true or false", HTTPStatus.BAD_REQUEST)
            if len(body) == 1:
                return self.json(serialize(hass, store.async_set_week(recipe_id, this_week), full=True))
        try:
            content = edit.clean_changes(body)
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        recipe = store.recipes[recipe_id]
        if any(k in content for k in edit.CONTENT_KEYS):
            if recipe.get("status") != STATUS_READY:
                return self.json_message("The recipe is still being read", HTTPStatus.CONFLICT)
            if body.get("base_updated") and body["base_updated"] != recipe.get("updated"):
                return self.json_message("The recipe was changed in the meantime. Open it again.", HTTPStatus.CONFLICT)
        guided = body.get("guided") is True
        no_amount = {i["key"] for i in check.issues(recipe, store.staples) if i["kind"] == "amount"}
        changes.update(edit.mark_edit(recipe, content, utcnow_iso(), guided=guided))
        if "this_week" in body:
            store.async_set_week(recipe_id, this_week)
        recipe = store.async_update(recipe_id, changes)
        if guided:  # "dill" accepted without an amount is not a new problem
            fine = [*fine, *(i["key"] for i in check.issues(recipe, store.staples) if i["kind"] == "amount" and i["key"] not in no_amount)]
        if fine:
            store.async_dismiss_check(recipe_id, fine)
        if "title" in changes:
            await store.async_rename_media(recipe_id)
        return self.json(serialize(hass, recipe, full=True))

    async def delete(self, request: web.Request, recipe_id: str) -> web.Response:
        """Delete a recipe and its media."""
        hass: HomeAssistant = request.app["hass"]
        await _data(hass).store.async_delete(recipe_id)
        return self.json({"ok": True})


class RecipeCheckView(HomeAssistantView):
    """The guided fixing of "Check this": the open problems with suggestions. Saves nothing."""

    url = URL_API + "/{recipe_id}/check"
    name = "api:recipes:check"

    async def get(self, request: web.Request, recipe_id: str) -> web.Response:
        """The problems one by one, looked up in the saved source."""
        data = _data(request.app["hass"])
        recipe = data.store.recipes.get(recipe_id)
        if recipe is None:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        updated = recipe.get("updated")  # before the wait: an older one is refused when saving, never the other way round
        return self.json({"updated": updated, "fixes": await data.processor.fixes(recipe_id)})

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Ask the AI for an estimate of what nothing else settles: {"updated", "estimates": {problem: suggestion}}."""
        data = _data(request.app["hass"])
        recipe = data.store.recipes.get(recipe_id)
        if recipe is None:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        updated = recipe.get("updated")
        try:
            return self.json({"updated": updated, "estimates": await data.processor.estimate_fixes(recipe_id)})
        except (HomeAssistantError, ValueError) as err:
            return self.json_message(f"No estimate: {err}", HTTPStatus.BAD_GATEWAY)


class RecipeParseView(HomeAssistantView):
    """What typed ingredient lines and step texts become, for the editor. Saves nothing."""

    url = URL_API + "/parse"
    name = "api:recipes:parse"

    async def post(self, request: web.Request) -> web.Response:
        """Body: {"lines": [{"line": "...", "was": item}], "texts": ["step text"]}."""
        body = await request.json()
        try:
            lines = [edit.clean_item(x) for x in list(body.get("lines") or [])[: edit.MAX_ITEMS]]
            steps = [edit.clean_steps([{"text": x}]) for x in list(body.get("texts") or [])[: edit.MAX_STEPS]]
        except (ValueError, TypeError, AttributeError) as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        return self.json({"items": lines, "timers": [s[0]["timers"] if s else [] for s in steps]})


class StaplesView(HomeAssistantView):
    """Pantry staples: unticked in the shopping list. One list for the household."""

    url = URL_API + "/staples"
    name = "api:recipes:staples"

    async def get(self, request: web.Request) -> web.Response:
        """Return the list."""
        hass: HomeAssistant = request.app["hass"]
        return self.json({"staples": _data(hass).store.staples})

    async def post(self, request: web.Request) -> web.Response:
        """Body: {"staples": [...]}, or {"staples": null} for the starting list."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        body = await request.json()
        if not isinstance(body, dict) or "staples" not in body:
            return self.json_message("Send staples", HTTPStatus.BAD_REQUEST)
        try:
            staples = None if body["staples"] is None else pantry.clean_list(body["staples"])
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        store.async_set_staples(staples)
        return self.json({"staples": store.staples})


class CollectionsView(HomeAssistantView):
    """Your own collections: the list, and making a new one."""

    url = URL_API + "/collections"
    name = "api:recipes:collections"

    async def get(self, request: web.Request) -> web.Response:
        """Return the collections."""
        hass: HomeAssistant = request.app["hass"]
        return self.json({"collections": _data(hass).store.collections})

    async def post(self, request: web.Request) -> web.Response:
        """Body: {"name": "..."}."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        body = await request.json()
        try:
            item = store.async_create_collection(body.get("name") if isinstance(body, dict) else None)
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        return self.json({"id": item["id"], "collections": store.collections}, HTTPStatus.CREATED)


class CollectionView(HomeAssistantView):
    """Rename or delete one collection."""

    url = URL_API + "/collections/{collection_id}"
    name = "api:recipes:collection"

    async def patch(self, request: web.Request, collection_id: str) -> web.Response:
        """Body: {"name": "..."}."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        body = await request.json()
        try:
            store.async_rename_collection(collection_id, body.get("name") if isinstance(body, dict) else None)
        except KeyError:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        return self.json({"collections": store.collections})

    async def delete(self, request: web.Request, collection_id: str) -> web.Response:
        """Delete the collection; its recipes stay."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        try:
            store.async_delete_collection(collection_id)
        except KeyError:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        return self.json({"collections": store.collections})


class UsageView(HomeAssistantView):
    """Which functions of the app are used. Only counts: never who, or with which recipe."""

    url = URL_API + "/usage"
    name = "api:recipes:usage"

    async def get(self, request: web.Request) -> web.Response:
        """Every function with its counts (admin only)."""
        hass: HomeAssistant = request.app["hass"]
        if not request["hass_user"].is_admin:
            return self.json_message("Admin only", HTTPStatus.FORBIDDEN)
        return self.json(_data(hass).usage.overview(dt_util.now().date()))

    async def post(self, request: web.Request) -> web.Response:
        """A batch of counts from the app (usage.read_batch), any user."""
        hass: HomeAssistant = request.app["hass"]
        if (request.content_length or usage.MAX_BYTES + 1) > usage.MAX_BYTES:
            return self.json_message("Too big", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        try:
            return self.json(_data(hass).usage.async_add(await request.json(), dt_util.now().date()))
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)


class RecipeRestoreView(HomeAssistantView):
    """Put back the original recipe, or your own version after reading it again."""

    url = URL_API + "/{recipe_id}/restore"
    name = "api:recipes:restore"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Body: {"which": "original" or "mine"}."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        recipe = store.recipes.get(recipe_id)
        if recipe is None:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        if recipe.get("status") != STATUS_READY:
            return self.json_message("The recipe is still being read", HTTPStatus.CONFLICT)
        body = await request.json()
        try:
            changes = edit.restore(recipe, str(body.get("which")), utcnow_iso())
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        recipe = store.async_update(recipe_id, changes)
        await store.async_rename_media(recipe_id)
        return self.json(serialize(hass, recipe, full=True))


class RecipeRetryView(HomeAssistantView):
    """Process a recipe again (e.g. after adding Instagram cookies)."""

    url = URL_API + "/{recipe_id}/retry"
    name = "api:recipes:retry"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Re-queue."""
        hass: HomeAssistant = request.app["hass"]
        data = _data(hass)
        if recipe_id not in data.store.recipes:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        data.processor.enqueue(recipe_id)
        return self.json({"ok": True})


class RecipePhotosView(HomeAssistantView):
    """Add a photo of the finished dish: the thumbnail if there is none yet, else a slide in the recipe."""

    url = URL_API + "/{recipe_id}/photos"
    name = "api:recipes:photos"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Store one image (multipart or raw body)."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        if recipe_id not in store.recipes:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        _, upload = await _read_payload(request)
        if upload is None or _sniff(upload[1][:16]) in (None, ".pdf"):
            return self.json_message("Send an image", HTTPStatus.BAD_REQUEST)
        name = f"photo-{uuid.uuid4().hex[:8]}.jpg"
        async with store.media_lock(recipe_id):
            if recipe_id not in store.recipes:
                return self.json_message("Not found", HTTPStatus.NOT_FOUND)
            folder = store.media_dir(recipe_id)
            ok = await hass.async_add_executor_job(video.save_image, upload[1], folder / name)
            if recipe_id not in store.recipes:  # deleted meanwhile; its folder goes on release
                return self.json_message("Not found", HTTPStatus.NOT_FOUND)
            if not ok:
                return self.json_message("That image format is not supported", HTTPStatus.BAD_REQUEST)
            media = dict(store.recipes[recipe_id].get("media") or {})
            if not media.get("image") and not media.get("poster"):
                media["image"] = name  # no thumbnail yet: this one becomes it
            else:
                media["photos"] = [*(media.get("photos") or []), name]
            recipe = store.async_update(recipe_id, {"media": media})
        return self.json(serialize(hass, recipe, full=True), HTTPStatus.CREATED)


class RecipePhotoView(HomeAssistantView):
    """Remove one of your photos."""

    url = URL_API + "/{recipe_id}/photos/{filename}"
    name = "api:recipes:photo"

    async def delete(self, request: web.Request, recipe_id: str, filename: str) -> web.Response:
        """Delete a photo that was added in the app (never the downloaded video or poster)."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        if recipe_id not in store.recipes or not PHOTO_NAME.match(filename):
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        async with store.media_lock(recipe_id):
            if recipe_id not in store.recipes:
                return self.json_message("Not found", HTTPStatus.NOT_FOUND)
            media = dict(store.recipes[recipe_id].get("media") or {})
            if filename in (media.get("photos") or []):
                media["photos"] = [n for n in media["photos"] if n != filename]
            elif media.get("image") == filename:
                media.pop("image")
            else:
                return self.json_message("Not found", HTTPStatus.NOT_FOUND)
            path = store.media_dir(recipe_id) / filename
            await hass.async_add_executor_job(lambda: path.unlink(missing_ok=True))
            recipe = store.async_update(recipe_id, {"media": media})
        return self.json(serialize(hass, recipe, full=True))


class RecipePdfView(HomeAssistantView):
    """The recipe as a PDF to share."""

    url = URL_API + "/{recipe_id}/pdf"
    name = "api:recipes:pdf"

    async def get(self, request: web.Request, recipe_id: str) -> web.Response:
        """Return the PDF; ?servings=N scales the amounts like in the app."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        recipe = store.recipes.get(recipe_id)
        if recipe is None or recipe.get("status") != STATUS_READY:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        try:
            servings = min(99, max(1, int(request.query["servings"])))
        except (KeyError, ValueError):
            servings = None
        units = "original" if request.query.get("units") == "original" else "metric"
        media = recipe.get("media") or {}
        name = media.get("image") or media.get("poster")
        folder = store.media_dir(recipe_id)

        def build() -> bytes:
            path = folder / name if name else None
            return pdf.recipe_pdf(recipe, path.read_bytes() if path and path.is_file() else None, servings, units)

        body = await hass.async_add_executor_job(build)
        filename = (slugify(recipe.get("title") or "", separator="-") or "recipe")[:60] + ".pdf"
        return web.Response(body=body, content_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store",
        })


class RecipeShoppingView(HomeAssistantView):
    """Add ingredients to a Home Assistant to-do list (e.g. the shopping list)."""

    url = URL_API + "/{recipe_id}/shopping"
    name = "api:recipes:shopping"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Body: {"items": ["200 g chicken", ...], "entity_id": optional}."""
        hass: HomeAssistant = request.app["hass"]
        data = _data(hass)
        if recipe_id not in data.store.recipes:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        body = await request.json()
        items = [str(i).strip() for i in body.get("items") or [] if str(i).strip()][:100]
        entity_id = body.get("entity_id") or data.processor.options.get(CONF_TODO_ENTITY) or (
            "todo.shopping_list" if hass.states.get("todo.shopping_list") else next(iter(hass.states.async_entity_ids("todo")), None)
        )
        if not entity_id or not items:
            return self.json_message("No to-do list or no items", HTTPStatus.BAD_REQUEST)
        try:
            for item in items:
                await hass.services.async_call(
                    "todo", "add_item", {"entity_id": entity_id, "item": item},
                    blocking=True, context=self.context(request),
                )
        except HomeAssistantError as err:
            return self.json_message(f"Could not add to {entity_id}: {err}", HTTPStatus.BAD_REQUEST)
        return self.json({"ok": True, "added": len(items), "entity_id": entity_id})


class RecipeAhView(HomeAssistantView):
    """The Albert Heijn products for a recipe's ingredients."""

    url = URL_API + "/{recipe_id}/ah"
    name = "api:recipes:ah"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Body: {"updated": the recipe's, "servings": 4, "lines": [{"i": 0, "name": "onion"}, ...]}.

        Returns {"pending": true, "stage"} while it is busy: send the same body again.
        """
        ah = _data(request.app["hass"]).ah
        return await _ah_answer(self, request, recipe_id, lambda recipe, body: ah.async_match(recipe, body.get("lines"), body.get("servings"), body.get("updated")))


class RecipeAhPlanView(HomeAssistantView):
    """Another product for an ingredient, or "Not at AH": saved for the household."""

    url = URL_API + "/{recipe_id}/ah/plan"
    name = "api:recipes:ah:plan"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Body: updated, servings, the last answer's lines, {"choice": {"lines": [0], "product": 123 or null}}."""
        return await _ah_answer(self, request, recipe_id, _data(request.app["hass"]).ah.async_plan)


class AhSearchView(HomeAssistantView):
    """Search the AH products. A POST, because the service worker keeps GET answers by path."""

    url = URL_API + "/ah/search"
    name = "api:recipes:ah:search"

    async def post(self, request: web.Request) -> web.Response:
        """Body: {"q": "kokosmelk"}."""
        body = await request.json()
        text = body.get("q") if isinstance(body, dict) else None
        if not isinstance(text, str):
            return self.json_message("Send q", HTTPStatus.BAD_REQUEST)
        try:
            return self.json({"products": await _data(request.app["hass"]).ah.async_search(text)})
        except HomeAssistantError as err:
            return self.json_message(str(err), HTTPStatus.BAD_GATEWAY)


class AhPhotosView(HomeAssistantView):
    """Pictures of the AH products on the screen. Slow the first time, so the app asks after drawing."""

    url = URL_API + "/ah/photos"
    name = "api:recipes:ah:photos"

    async def post(self, request: web.Request) -> web.Response:
        """Body: {"ids": [123, ...]}. Returns {"photos": {"123": link}}."""
        body = await request.json()
        try:
            ids = body.get("ids") if isinstance(body, dict) else None
            return self.json({"photos": await _data(request.app["hass"]).ah.async_photos(ids)})
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        except HomeAssistantError as err:
            return self.json_message(str(err), HTTPStatus.BAD_GATEWAY)


async def _ah_answer(view: HomeAssistantView, request: web.Request, recipe_id: str, work: Any) -> web.Response:
    recipe = _data(request.app["hass"]).store.recipes.get(recipe_id)
    if recipe is None:
        return view.json_message("Not found", HTTPStatus.NOT_FOUND)
    body = await request.json()
    if not isinstance(body, dict):
        return view.json_message("Expected an object", HTTPStatus.BAD_REQUEST)
    try:
        return view.json(await work(recipe, body))
    except ah_match.RecipeChanged as err:
        return view.json_message(str(err), HTTPStatus.CONFLICT)
    except ValueError as err:
        return view.json_message(str(err), HTTPStatus.BAD_REQUEST)
    except HomeAssistantError as err:
        return view.json_message(str(err), HTTPStatus.BAD_GATEWAY)


class RecipeMediaView(HomeAssistantView):
    """Stream media (supports Range requests for video)."""

    url = URL_API + "/media/{recipe_id}/{filename}"
    name = "api:recipes:media"

    async def get(self, request: web.Request, recipe_id: str, filename: str) -> web.StreamResponse:
        """Return a media file."""
        hass: HomeAssistant = request.app["hass"]
        store = _data(hass).store
        if recipe_id not in store.recipes or not MEDIA_NAMES.match(filename):
            raise web.HTTPNotFound
        path = store.media_dir(recipe_id) / filename
        if not await hass.async_add_executor_job(path.is_file):
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=604800"})


ENTITY_OPTIONS = {CONF_AI_TASK_ENTITY: "ai_task", CONF_STT_ENTITY: "stt", CONF_TODO_ENTITY: "todo"}


def _entity_choices(hass: HomeAssistant, domain: str) -> list[dict[str, str]]:
    return sorted(
        ({"id": state.entity_id, "name": state.name} for state in hass.states.async_all(domain)),
        key=lambda c: c["name"].lower(),
    )


def _notify_choices(hass: HomeAssistant) -> list[dict[str, str]]:
    """Notify entities plus the classic notify.* services (e.g. notify.mobile_app_...)."""
    choices = _entity_choices(hass, "notify")
    taken = {c["id"] for c in choices}
    for name in sorted(hass.services.async_services().get("notify", {})):
        service = f"notify.{name}"
        if name != "send_message" and service not in taken:
            choices.append({"id": service, "name": service})
    return choices


def _options_payload(hass: HomeAssistant, options: dict[str, Any]) -> dict[str, Any]:
    """Current integration options and what can be picked for each."""
    return {
        "options": {
            CONF_AI_TASK_ENTITY: options.get(CONF_AI_TASK_ENTITY) or None,
            CONF_STT_ENTITY: options.get(CONF_STT_ENTITY) or None,
            CONF_LANGUAGE: options.get(CONF_LANGUAGE, DEFAULT_LANGUAGE),
            CONF_TRANSCRIBE: bool(options.get(CONF_TRANSCRIBE, True)),
            CONF_TODO_ENTITY: options.get(CONF_TODO_ENTITY) or None,
            CONF_NOTIFY_SERVICE: options.get(CONF_NOTIFY_SERVICE) or None,
        },
        "choices": {
            **{key: _entity_choices(hass, domain) for key, domain in ENTITY_OPTIONS.items()},
            CONF_NOTIFY_SERVICE: _notify_choices(hass),
            CONF_LANGUAGE: [{"id": k, "name": v} for k, v in LANGUAGES.items()],
        },
    }


def _validate_options(hass: HomeAssistant, current: dict[str, Any], changes: Any) -> dict[str, Any]:
    """Merge changed options into the current ones; ValueError when one is not valid."""
    if not isinstance(changes, dict):
        raise ValueError("Expected an object with options")
    options = dict(current)
    for key, value in changes.items():
        if isinstance(value, str):
            value = value.strip()
        if key in ENTITY_OPTIONS:
            domain = ENTITY_OPTIONS[key]
            if value and not (
                isinstance(value, str) and value.startswith(f"{domain}.") and hass.states.get(value)
            ):
                raise ValueError(f"Unknown {domain} entity: {value}")
        elif key == CONF_LANGUAGE:
            if value not in LANGUAGES:
                raise ValueError(f"Unknown language: {value}")
        elif key == CONF_TRANSCRIBE:
            if not isinstance(value, bool):
                raise ValueError("transcribe must be true or false")
        elif key == CONF_NOTIFY_SERVICE:
            if value and not (isinstance(value, str) and re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", value)):
                raise ValueError(f"Not a notify entity or service: {value}")
        else:
            raise ValueError(f"Unknown option: {key}")
        if value in (None, ""):
            options.pop(key, None)  # same as leaving the field empty in the options flow
        else:
            options[key] = value
    return options


class SettingsView(HomeAssistantView):
    """App info and admin settings (integration options, Instagram cookies)."""

    url = URL_API + "/settings"
    name = "api:recipes:settings"

    async def get(self, request: web.Request) -> web.Response:
        """Return status info for the settings sheet."""
        hass: HomeAssistant = request.app["hass"]
        data = _data(hass)
        from .video import ytdlp_version  # noqa: PLC0415

        cookies = await hass.async_add_executor_job(data.processor.cookie_file.exists)
        recipes = data.store.recipes.values()
        is_admin = request["hass_user"].is_admin
        return self.json(
            {
                "version": VERSION,
                "yt_dlp": await hass.async_add_executor_job(ytdlp_version),
                "instagram_cookies": cookies,
                "webhook_path": f"/api/webhook/{data.entry.data[CONF_WEBHOOK_ID]}",
                "count": len(data.store.recipes),
                "errors": sum(1 for r in recipes if r.get("status") == STATUS_ERROR),
                "ready": sum(1 for r in recipes if r.get("status") == STATUS_READY),
                "is_admin": is_admin,
                "todo_entity": data.processor.options.get(CONF_TODO_ENTITY)
                or ("todo.shopping_list" if hass.states.get("todo.shopping_list") else None),
                **(_options_payload(hass, dict(data.entry.options)) if is_admin else {}),
            }
        )

    async def post(self, request: web.Request) -> web.Response:
        """Admin only. Body: {"options": {...}} and/or {"instagram_cookies": "..."}.

        Options are the same keys as the Home Assistant options flow. Cookies
        are in Netscape cookies.txt format, a cookie header or a bare sessionid;
        an empty value removes them.
        """
        hass: HomeAssistant = request.app["hass"]
        if not request["hass_user"].is_admin:
            return self.json_message("Admin only", HTTPStatus.FORBIDDEN)
        data = _data(hass)
        body = await request.json()
        result: dict[str, Any] = {"ok": True}

        if "options" in body:
            try:
                options = _validate_options(hass, dict(data.entry.options), body["options"])
            except ValueError as err:
                return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
            hass.config_entries.async_update_entry(data.entry, options=options)
            # The update listener does this too, but only after this request.
            data.processor.options = {**data.entry.data, **options}
            result.update(_options_payload(hass, options))

        if "instagram_cookies" in body:
            cookies = (body.get("instagram_cookies") or "").strip()
            path = data.processor.cookie_file
            if not cookies:
                await hass.async_add_executor_job(lambda: path.unlink(missing_ok=True))
                result["instagram_cookies"] = False
            else:
                text = cookies_to_netscape(cookies)
                if text is None:
                    return self.json_message(
                        "Could not read these cookies. Paste a cookies.txt export or the sessionid value.",
                        HTTPStatus.BAD_REQUEST,
                    )

                def write() -> None:
                    path.write_text(text)
                    path.chmod(0o600)

                await hass.async_add_executor_job(write)
                result["instagram_cookies"] = True
        return self.json(result)


# ------------------------------------------------------------------ developer view


class RecipeDebugView(HomeAssistantView):
    """What the pipeline saw and did for one recipe (admin only)."""

    url = URL_API + "/{recipe_id}/debug"
    name = "api:recipes:debug"

    async def get(self, request: web.Request, recipe_id: str) -> web.Response:
        """Return debug.json of the last processing run, with long texts cut.

        ``cut`` lists what was cut ({path: full length}). ``?field=ai.prompt`` returns one value in
        full as {"value": ...} (the developer view loads a block when it is opened); ``?full=1``
        returns the whole record uncut.
        """
        hass: HomeAssistant = request.app["hass"]
        if not request["hass_user"].is_admin:
            return self.json_message("Admin only", HTTPStatus.FORBIDDEN)
        data = _data(hass)
        recipe = data.store.recipes.get(recipe_id)
        if recipe is None:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        debug = await data.processor.read_debug(recipe_id)
        if field := request.query.get("field"):
            return self.json({"value": debuglog.pick(debug or {}, field)})
        cut: dict[str, int] = {}
        if debug and request.query.get("full") != "1":
            # the material is shown as its pieces; it only comes with full=1
            debug, cut = debuglog.cut({k: v for k, v in debug.items() if k != "material"})
        return self.json(
            {
                "available": debug is not None,
                "debug": debug or {},
                "cut": cut,
                "folder": data.store.media_dir(recipe_id).name,
                "language": data.processor.options.get(CONF_LANGUAGE, DEFAULT_LANGUAGE),
            }
        )


class RecipeDebugRerunView(HomeAssistantView):
    """Experiment: run only the AI step again on the cached material (admin only)."""

    url = URL_API + "/{recipe_id}/debug/rerun"
    name = "api:recipes:debug:rerun"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Body: {"instruction": extra instruction, "prompt": full prompt} (both optional).

        Returns the new result; nothing is saved until /debug/apply.
        """
        hass: HomeAssistant = request.app["hass"]
        if not request["hass_user"].is_admin:
            return self.json_message("Admin only", HTTPStatus.FORBIDDEN)
        data = _data(hass)
        if recipe_id not in data.store.recipes:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        body = await request.json()
        try:
            result = await data.processor.rerun_ai(
                recipe_id,
                instruction=str(body.get("instruction") or "").strip() or None,
                prompt=str(body.get("prompt") or "").strip() or None,
            )
        except (ValueError, HomeAssistantError) as err:
            return self.json_message(f"AI re-run failed: {err}", HTTPStatus.BAD_REQUEST)
        return self.json(result)


class RecipeDebugApplyView(HomeAssistantView):
    """Save the result of the last AI re-run as the recipe (admin only)."""

    url = URL_API + "/{recipe_id}/debug/apply"
    name = "api:recipes:debug:apply"

    async def post(self, request: web.Request, recipe_id: str) -> web.Response:
        """Apply the pending experiment."""
        hass: HomeAssistant = request.app["hass"]
        if not request["hass_user"].is_admin:
            return self.json_message("Admin only", HTTPStatus.FORBIDDEN)
        data = _data(hass)
        if recipe_id not in data.store.recipes:
            return self.json_message("Not found", HTTPStatus.NOT_FOUND)
        try:
            await data.processor.apply_experiment(recipe_id)
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        return self.json(serialize(hass, data.store.recipes[recipe_id], full=True))


def cookies_to_netscape(raw: str) -> str | None:
    """Accept a cookies.txt export, a 'name=value; name2=value2' header, or a bare sessionid."""
    if "\t" in raw and ".instagram.com" in raw:
        text = raw if raw.startswith("# Netscape") else "# Netscape HTTP Cookie File\n" + raw
        return text if text.endswith("\n") else text + "\n"
    pairs: list[tuple[str, str]] = []
    if "=" in raw:
        for part in raw.replace("\n", ";").split(";"):
            if "=" in part:
                name, _, value = part.strip().partition("=")
                if name and value:
                    pairs.append((name.strip(), value.strip()))
    elif len(raw) >= 20 and re.fullmatch(r"[A-Za-z0-9%:_\-]+", raw):
        pairs.append(("sessionid", raw))
    if not any(name == "sessionid" for name, _ in pairs):
        return None
    lines = ["# Netscape HTTP Cookie File"]
    for name, value in pairs:
        lines.append(f".instagram.com\tTRUE\t/\tTRUE\t2147483647\t{name}\t{value}")
    return "\n".join(lines) + "\n"


def register_views(hass: HomeAssistant) -> None:
    """Register all HTTP views."""
    for view in (
        AppIndexView, ServiceWorkerView, ManifestView, RecipesListView, SettingsView,
        RecipeParseView, StaplesView, CollectionsView, CollectionView, UsageView, RecipeRestoreView,
        RecipeView, RecipeCheckView, RecipeRetryView, RecipePhotosView, RecipePhotoView, RecipeShoppingView, AhSearchView, AhPhotosView, RecipeAhView, RecipeAhPlanView, RecipeMediaView, RecipePdfView,
        RecipeDebugView, RecipeDebugRerunView, RecipeDebugApplyView,
    ):
        hass.http.register_view(view())
