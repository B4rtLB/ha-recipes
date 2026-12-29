# Recipes for Home Assistant

Save recipes from your iPhone in one tap, from TikTok, Instagram, YouTube, recipe websites, photos, PDFs or plain text, and cook from a fast full-screen web app in an Apple Music–style dark design.

Home Assistant does the work in the background:

- **Videos**: TikTok, Instagram and YouTube videos are downloaded with [yt-dlp](https://github.com/yt-dlp/yt-dlp), stored locally and made iPhone-friendly (H.264/HEVC `hvc1`, fast start).
- **Reading the recipe**: your **AI Task** entity (for example OpenAI) turns the caption, web page, photo or PDF into a clean recipe: ingredient groups, metric units with the original amount kept, one step per cooking stage with timers, tips, tags and a "Get ready first" list. It never invents ingredients.
- **Checked without AI**: the parser reads every ingredient line of the source again and puts clear slips right (1 tsp shown as 5 tsp, ½ tsp as 5 g). A reading from a recipe website is held against the page's own recipe data (schema.org JSON-LD and the page text), read once more when it differs, and the page's own times and servings win. Whatever still looks wrong is flagged as **Check this**.
- **Spoken recipes**: the video's audio is transcribed with your **speech-to-text** entity and used as extra input. Steps the video talks about get their place in it: tap a step to play that part.
- **Its own language**: a Dutch recipe stays Dutch (or translate everything to English or Dutch in the options).
- **Instagram without login** works for most posts. Fallbacks: your own cookies (optional), then the page's caption and cover photo.

## The app (`/recipes/`)

- **Library**: artwork grid with filter chips (course, protein, cuisine, extra), search on titles, tags and ingredients ("tofu, spinach, rice" finds what you can make with them), favourites and ratings.
- **Playlists**: Shuffle (swipe through random meals, and clean out what you'll never cook), This week (kept for 7 days), Not tried yet, Been a while, and your own collections.
- **Recipe page**: video or photo on top (tap to play, hold the sides for 2x forward or back, pull down for full screen), ingredients you can tick off, steps you cross off with a swipe to the right, servings stepper, metric or original units, amounts shown in the steps, timers, tips, "Cooked it" log.
- **Landscape** (kitchen screen, laptop, phone on its side): the recipe on the left, the video or the ingredients fixed on the right.
- **Editing**: one typed line per ingredient, drag to reorder, copy sections and steps between recipes; your version and the original are both kept.
- **Shopping list**: sends the ingredients you still need to a Home Assistant to-do list; pantry staples are listed but not selected.
- **Albert Heijn** (Netherlands): matches the ingredients to Albert Heijn products with a number of packs, and opens a link that asks ah.nl to put them on your list. A link, because Albert Heijn has no public API: no login is needed, and prices are estimates. Product photos are looked up once per product through the (undocumented) API of the AH app, or imported with `recipes.set_ah_pictures`; without a photo you see an icon. Product data: [Checkjebon](https://github.com/supermarkt/checkjebon) (MIT).
- **Share as PDF**: the recipe with its picture in the app's style and a link to the original.
- Timer buttons start a timer in the iOS Clock app through the *Recipe Timer* shortcut. Keeps the screen on while cooking; works offline for recipes you opened before.
- Signs in with your normal Home Assistant account (HA's own OAuth), at home and through Nabu Casa.

Open `https://<your-home-assistant>/recipes/` in Safari → Share → **Add to Home Screen**.

## Install

1. HACS → ⋮ → Custom repositories → `B4rtLB/ha-recipes`, category *Integration* → download → restart Home Assistant.
2. Settings → Devices & services → Add integration → **Recipes**. Pick your AI Task entity and, optionally, a speech-to-text entity, a to-do list and a notify service.
3. Install the two shortcuts on your iPhone (see `shortcuts/`):
   - **Save Recipe**: in the share sheet of TikTok, Instagram, Safari and Photos. Sends the link, page, photo or PDF to the Recipes webhook.
   - **Recipe Timer**: started by the app's timer buttons; starts a Clock timer.

## API

All endpoints need a Home Assistant token, except the webhook and the app shell. Media links in responses are signed.

| Method | Path | |
|---|---|---|
| GET / POST | `/api/recipes` | list / add (`{"url": …}`, `{"text": …}`, multipart file) |
| GET / PATCH / DELETE | `/api/recipes/{id}` | one recipe; PATCH also sets rating, favourite, This week, cooked, collections and "It's fine" |
| POST | `/api/recipes/{id}/retry` | read the recipe again |
| POST | `/api/recipes/{id}/restore` | back to the original or your own version |
| POST / DELETE | `/api/recipes/{id}/photos`, `/api/recipes/{id}/photos/{file}` | add / remove your own photos |
| GET | `/api/recipes/{id}/pdf` | the recipe as a PDF (`?servings=N`, `?units=original`) |
| POST | `/api/recipes/{id}/shopping` | add `{"items": [...]}` to the to-do list |
| POST | `/api/recipes/{id}/ah` | Albert Heijn products for `{"updated", "servings", "lines": [{"i", "name"}]}`; repeat while `pending` |
| POST | `/api/recipes/{id}/ah/plan` | the same after a `choice` `{"lines": [i], "product": id or null}`, which is saved |
| POST | `/api/recipes/ah/search` | search the Albert Heijn products, `{"q": "..."}` |
| POST | `/api/recipes/ah/photos` | links to product photos, `{"ids": [...]}` |
| POST | `/api/recipes/parse` | read typed ingredient lines (the editor's preview) |
| GET / POST | `/api/recipes/staples` | pantry staples |
| GET / POST, PATCH / DELETE | `/api/recipes/collections`, `/api/recipes/collections/{cid}` | your own collections |
| GET / POST | `/api/recipes/settings` | options and Instagram cookies (admin) |
| GET, POST | `/api/recipes/{id}/debug`, `…/debug/rerun`, `…/debug/apply` | developer view (admin) |
| POST | `/api/webhook/{webhook_id}` | share-sheet endpoint (JSON, form, or a raw image or PDF body) |

Services: `recipes.add` (`url`), `recipes.status`, `recipes.get` (`id` or `this_week`: the ingredients and steps as stored, read-only), `recipes.retry`, `recipes.delete`, `recipes.set_tags`, `recipes.amount_log` (where the parser and the AI read an amount differently), `recipes.set_ah_pictures` (admins: add links to product pictures, `{"wi123": "https://static.ah.nl/dam/product/…"}`; null removes one).

Recipes are stored in Home Assistant's own storage; media lives in `/media/recipes/<title>-<id>/`, outside the config folder, so it doesn't bloat config backups.

## Development

A local test Home Assistant with a fake AI, end-to-end and UI tests, and golden parser tests: see `dev/` and `CLAUDE.md` (details in `dev/notes/`).
