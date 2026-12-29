"""Recipes: save recipes (incl. TikTok/Instagram videos) from your phone into Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import logging

from homeassistant.components import webhook
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
import voluptuous as vol

from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from . import check, edit, export, sources
from .ah import AhShopping
from .const import CONF_WEBHOOK_ID, DOMAIN, OLD_EXTRACTION_MODE, URL_STATIC
from .pipeline import RecipeProcessor, async_new_recipe_from_payload
from .store import RecipeStore, UsageLog
from .views import FRONTEND, handle_webhook, register_views

_LOGGER = logging.getLogger(__name__)

MAX_GET_IDS = 100

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class RecipesData:
    """Runtime data."""

    entry: ConfigEntry
    store: RecipeStore
    processor: RecipeProcessor
    asset_version: str
    ah: AhShopping
    usage: UsageLog


def _asset_version() -> str:
    from .icons import ensure_icons  # noqa: PLC0415

    ensure_icons(FRONTEND / "icons")
    digest = hashlib.sha1()
    for path in sorted(FRONTEND.rglob("*")):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register static paths and views once."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL_STATIC, str(FRONTEND), cache_headers=True)]
    )
    register_views(hass)

    async def add_recipe(call: ServiceCall) -> ServiceResponse:
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise vol.Invalid("Recipes is not set up")
        recipe, created = await async_new_recipe_from_payload(
            hass, data.store, {"url": call.data["url"], "force": call.data.get("force", False)}
        )
        if created:
            data.processor.enqueue(recipe["id"])
        return {"id": recipe["id"], "created": created}

    async def status(call: ServiceCall) -> ServiceResponse:
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise vol.Invalid("Recipes is not set up")
        recipes = sorted(data.store.recipes.values(), key=lambda r: r.get("created") or "", reverse=True)
        if call.data.get("id"):
            r = data.store.recipes.get(call.data["id"])
            if r is None:
                raise vol.Invalid("Unknown recipe")
            return {
                "id": r["id"],
                "title": r.get("title"),
                "status": r.get("status"),
                "source": r.get("source"),
                "media": r.get("media"),
                "shared": r.get("shared"),
                "input_text": (r.get("input_text") or "")[:1500] or None,
                "links_found": sources.all_urls(r.get("shared"), r.get("input_text"))[:60],
                "notes": r.get("pipeline_notes"),
                "created": r.get("created"),
                "updated": r.get("updated"),
            }
        return {
            "webhook_path": f"/api/webhook/{data.entry.data[CONF_WEBHOOK_ID]}",
            "count": len(recipes),
            "recipes": [
                {
                    "id": r["id"],
                    "title": r.get("title"),
                    "status": r.get("status"),
                    "progress": r.get("progress"),
                    "error": r.get("error"),
                    "platform": (r.get("source") or {}).get("platform"),
                    "source_url": (r.get("source") or {}).get("url"),
                    "has_video": bool((r.get("media") or {}).get("video")),
                    "ingredients": sum(len(g.get("items", [])) for g in r.get("ingredient_groups") or []),
                    "steps": len(r.get("steps") or []),
                    "total_min": r.get("total_min"),
                    "tags": r.get("tags"),
                    "check": check.open_problems(r, data.store.staples),
                    "notes": r.get("pipeline_notes"),
                }
                for r in recipes[: call.data.get("limit", 20)]
            ],
        }

    async def set_tags(call: ServiceCall) -> None:
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise vol.Invalid("Recipes is not set up")
        if call.data["id"] not in data.store.recipes:
            raise vol.Invalid("Unknown recipe")
        try:
            tags = edit.clean_tags(call.data["tags"])
        except ValueError as err:
            raise vol.Invalid(str(err)) from err
        data.store.async_update(call.data["id"], {"tags": tags})

    async def delete(call: ServiceCall) -> None:
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise vol.Invalid("Recipes is not set up")
        await data.store.async_delete(call.data["id"])

    async def retry(call: ServiceCall) -> None:
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise vol.Invalid("Recipes is not set up")
        ids = [call.data["id"]] if call.data.get("id") else [
            r["id"] for r in data.store.recipes.values() if r.get("status") == "error"
        ]
        for rid in ids:
            if rid in data.store.recipes:
                data.processor.enqueue(rid)

    hass.services.async_register(
        DOMAIN, "set_tags", set_tags,
        schema=vol.Schema({vol.Required("id"): cv.string, vol.Required("tags"): vol.All(cv.ensure_list, [cv.string])}),
    )
    hass.services.async_register(DOMAIN, "delete", delete, schema=vol.Schema({vol.Required("id"): cv.string}))
    hass.services.async_register(DOMAIN, "retry", retry, schema=vol.Schema({vol.Optional("id"): cv.string}))

    hass.services.async_register(
        DOMAIN,
        "status",
        status,
        schema=vol.Schema({
            vol.Optional("limit", default=20): vol.All(int, vol.Range(min=1, max=500)),
            vol.Optional("id"): cv.string,
        }),
        supports_response=SupportsResponse.ONLY,
    )

    async def get(call: ServiceCall) -> ServiceResponse:
        """The ingredients and steps of chosen recipes, as stored. Read only."""
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise ServiceValidationError("Recipes is not set up")
        ids, this_week = call.data.get("id"), call.data["this_week"]
        if ids and this_week:
            raise ServiceValidationError("Give either id or this_week: true, not both")
        if not ids and not this_week:
            raise ServiceValidationError("Give id (one recipe ID or a list) or this_week: true")
        if ids and len(ids) > MAX_GET_IDS:
            raise ServiceValidationError(f"At most {MAX_GET_IDS} recipe IDs at a time, got {len(ids)}")
        now = datetime.now(UTC)
        if this_week:
            recipes, not_found = export.on_this_week(data.store.recipes.values(), now), []
        else:
            recipes, not_found = export.by_ids(data.store.recipes, ids)
        return {
            "count": len(recipes),
            "not_found": not_found,
            "recipes": [
                export.recipe_data(r, data.store.staples, include_steps=call.data["include_steps"], now=now)
                for r in recipes
            ],
        }

    hass.services.async_register(
        DOMAIN,
        "get",
        get,
        schema=vol.Schema({
            vol.Optional("id"): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("this_week", default=False): cv.boolean,
            vol.Optional("include_steps", default=True): cv.boolean,
        }),
        supports_response=SupportsResponse.ONLY,
    )

    async def amount_log(call: ServiceCall) -> ServiceResponse:
        """Where the parser and the AI read an amount differently, to turn into parser rules."""
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise vol.Invalid("Recipes is not set up")
        log = list(data.store.amount_log)
        kinds = call.data.get("kind")
        if kinds:
            log = [e for e in log if e.get("kind") in kinds]
        if call.data.get("clear"):
            data.store.async_clear_amount_log()
        return {"count": len(log), "entries": log}

    hass.services.async_register(
        DOMAIN,
        "amount_log",
        amount_log,
        schema=vol.Schema({
            vol.Optional("kind"): vol.All(cv.ensure_list, [vol.In(["fixed", "not_in_line", "spoons", "unit", "unread", "complex"])]),
            vol.Optional("clear", default=False): cv.boolean,
        }),
        supports_response=SupportsResponse.ONLY,
    )

    async def set_ah_pictures(call: ServiceCall) -> ServiceResponse:
        """Add your own links to product pictures. Nothing is fetched."""
        data: RecipesData | None = hass.data.get(DOMAIN)
        if data is None:
            raise ServiceValidationError("Recipes is not set up")
        try:
            return await data.ah.pictures.async_set(call.data["pictures"])
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async_register_admin_service(
        hass,
        DOMAIN,
        "set_ah_pictures",
        set_ah_pictures,
        # ah_look.clean_pictures checks it, and names the problem
        schema=vol.Schema({vol.Required("pictures"): object}),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        "add",
        add_recipe,
        schema=vol.Schema({vol.Required("url"): cv.url, vol.Optional("force", default=False): cv.boolean}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Recipes from a config entry."""
    if OLD_EXTRACTION_MODE in entry.data or OLD_EXTRACTION_MODE in entry.options:
        # lean mode was removed (Dec 2026): forget its option
        hass.config_entries.async_update_entry(
            entry,
            data={k: v for k, v in entry.data.items() if k != OLD_EXTRACTION_MODE},
            options={k: v for k, v in entry.options.items() if k != OLD_EXTRACTION_MODE},
        )
    store = RecipeStore(hass)
    await store.async_load()
    processor = RecipeProcessor(hass, store, {**entry.data, **entry.options})
    usage = UsageLog(hass)
    await usage.async_load(dt_util.now().date())
    version = await hass.async_add_executor_job(_asset_version)
    hass.data[DOMAIN] = RecipesData(entry, store, processor, version, AhShopping(hass, store, lambda: processor.options), usage)

    webhook.async_register(
        hass, DOMAIN, "Recipes share", entry.data[CONF_WEBHOOK_ID], handle_webhook,
        local_only=False, allowed_methods=["POST", "PUT"],
    )
    processor.start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    data: RecipesData = hass.data[DOMAIN]
    data.processor.options = {**entry.data, **entry.options}


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload."""
    webhook.async_unregister(hass, entry.data[CONF_WEBHOOK_ID])
    data: RecipesData | None = hass.data.pop(DOMAIN, None)
    if data:
        data.ah.stop()
        await data.processor.stop()
        await data.usage.async_stop()
    return True

