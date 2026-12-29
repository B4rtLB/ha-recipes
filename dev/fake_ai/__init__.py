"""Fake AI task + STT for testing the recipes integration offline."""
from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import SupportsResponse
DOMAIN = "fake_ai"
AH = {"asked": [], "tokens": 0, "status": 200, "photos": {}}  # the pretend API of Albert Heijn
class FakeToken(HomeAssistantView):
    url, name, requires_auth = "/api/fake_ah/token", "fake_ah:token", False
    async def post(self, request):
        AH["tokens"] += 1
        return self.json({"access_token": f"t{AH['tokens']}", "expires_in": 7200} if (await request.json()) == {"clientId": "appie-ios"} else {})
class FakePhotos(HomeAssistantView):
    url, name, requires_auth = "/api/fake_ah/products", "fake_ah:products", False
    async def get(self, request):
        ids = request.query.getall("ids")
        AH["asked"].append(ids)
        if request.headers.get("Authorization") != f"Bearer t{AH['tokens']}":
            return self.json({}, 401)
        link = lambda i, w: {"url": f"https://static.ah.nl/dam/product/AHI_TEST_{AH['photos'][i]}?rendition={w}", "width": w, "height": w}
        return self.json([{"webshopId": int(i), "title": "x", "images": [link(i, w) for w in (800, 48, 200, 400)] if i in AH["photos"] else []} for i in ids], AH["status"])
async def async_setup(hass, config):
    # the Albert Heijn products: the invented ones of dev/fixtures/ah.json, never the real list
    from custom_components.recipes import ah, ah_products
    ah.PRODUCTS_URL = "http://127.0.0.1:8000/ah.json"
    ah_products.MIN_PRODUCTS = 20
    ah.TOKEN_URL, ah.PHOTOS_URL = (f"http://127.0.0.1:{hass.http.server_port}/api/fake_ah/{x}" for x in ("token", "products"))
    hass.http.register_view(FakeToken())
    hass.http.register_view(FakePhotos())
    async def ah_test(call):
        """For e2e.py: how often the AI was asked, and the list: its file, forget the copy, or make it old; or forget the saved matches or pictures."""
        products = hass.data["recipes"].ah.products
        if "file" in call.data:
            ah.PRODUCTS_URL = "http://127.0.0.1:8000/" + call.data["file"]
        if call.data.get("forget"):
            products._data = products._index = None
        if call.data.get("old"):
            products._data["checked"] = "2026-01-01T00:00:00+00:00"
            products._tried = -1e9
        if call.data.get("forget_matches"):
            hass.data["recipes"].store.ah_matches.clear()
        if call.data.get("forget_pictures"):
            await hass.data["recipes"].ah.pictures._store.async_save({"pictures": {}})
            hass.data["recipes"].ah.pictures._links = None  # read from disk again
            hass.data["recipes"].ah.pictures._quiet_until = 0
            AH.update(asked=[], status=200, photos={})
        AH.update({k: call.data[k] for k in ("photos", "status") if k in call.data})
        if products._refreshing:
            await products._refreshing
        return {"ai_calls": hass.data["fake_ai_last"].get("ah_calls", 0), "checked": (products._data or {}).get("checked"), "photos_asked": AH["asked"]}
    hass.services.async_register(DOMAIN, "ah_test", ah_test, supports_response=SupportsResponse.ONLY)
    async def guest_token(call):
        """An access token of a user who is not an admin."""
        guest = next((u for u in await hass.auth.async_get_users() if u.name == "Guest"), None) or await hass.auth.async_create_user("Guest", group_ids=["system-users"])
        token = await hass.auth.async_create_refresh_token(guest, client_id="http://127.0.0.1:8123/")
        return {"token": hass.auth.async_create_access_token(token)}
    hass.services.async_register(DOMAIN, "guest_token", guest_token, supports_response=SupportsResponse.ONLY)
    hass.data["fake_ai_last"] = {}
    if not hass.config_entries.async_entries(DOMAIN):
        hass.async_create_task(hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}))
    return True
async def async_setup_entry(hass, entry):
    await hass.config_entries.async_forward_entry_setups(entry, ["ai_task", "stt"])
    return True
async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, ["ai_task", "stt"])
