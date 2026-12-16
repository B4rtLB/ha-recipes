# Recipes for Home Assistant: notes for Claude Code

Bart's personal recipe app. Recipes are shared from the iPhone (TikTok, Instagram, websites, photos, PDFs, text) to a Home Assistant webhook. A custom integration turns them into structured recipes. A full-screen web app in Apple Music dark style is served by Home Assistant at `/recipes/`.

This repo is **public** (HACS installs from GitHub). Never commit URLs, webhook ids, tokens, cookies or other personal data. Bart's Nabu Casa URL and webhook id are not in the repo; ask him if you need them.

## Layout

| Path | What |
|---|---|
| `custom_components/recipes/__init__.py` | Setup, services (`recipes.add/status/retry/delete/set_tags`), webhook registration, asset version |
| `custom_components/recipes/pipeline.py` | `RecipeProcessor`: sequential queue. `_collect` gathers the material (social video / web page / upload / text), `_extract` is the AI call, `_read_recipe` picks classic or lean around it, then save. Writes `debug.json`; `rerun_ai` / `apply_experiment` for the developer view. `new_recipe_from_payload` picks the URL and dedupes. The worker waits for the AI Task entity (it loads late after a restart) |
| `custom_components/recipes/sources.py` | Platform detection, link picking (`best_url`, skips script/CDN links), web fetch + JSON-LD (`slim_jsonld`, `jsonld_to_data` for the shortcut), social og-meta fallback |
| `custom_components/recipes/video.py` | yt-dlp download, ffmpeg (iOS-friendly mp4, `hvc1` tag, faststart), poster, audio for speech-to-text |
| `custom_components/recipes/ai.py` | The extraction prompts (`PROMPT` classic, which also asks for step tips, A/B alternatives and component groups; when the recipe model gains a field, add it to the prompt **and** `normalize`; `LEAN_PROMPT` lean, `TAGS_PROMPT` for the JSON-LD shortcut), AI Task call (with attachments), JSON parsing, `lean_to_full` (raw strings → full shape via the parser), `normalize` (tags, timers, "Quick" ≤ 30 min, Protein tag fallback from title/ingredients) |
| `custom_components/recipes/parser.py` | Lean mode's deterministic part, pure Python: `parse_ingredient` (fractions, ranges, English + Dutch words, cups/oz/lb/fl oz/dl → g, kg, ml, l, density table for flour/sugar/rice, original kept), `convert_text` (°F → °C, inches → cm in steps), `find_timers` / `find_durations` |
| `custom_components/recipes/preprocess.py` | Lean mode: `prepare()` cuts captions, transcripts and web text to the recipe (strips emoji, hashtags, links, "follow me" lines, cuts to the ingredient and step sections) |
| `custom_components/recipes/views.py` | HTTP API (`/api/recipes...`), app shell, signed media with Range support, webhook payload parsing, settings (integration options + cookies, admin), developer endpoints (`/api/recipes/<id>/debug`, `/debug/rerun`, `/debug/apply`, admin) |
| `custom_components/recipes/edit.py` | Editing by hand, pure Python: validates the PATCH body, reads typed ingredient lines (`parse_line`: parser plus typed capitals and the source's amount when the amount is unchanged), keeps versions (`mark_edit`, `before_reread`, `restore`, `carry_tips`) |
| `custom_components/recipes/store.py` | All recipes in one HA Store (`.storage/recipes.recipes`), media in `/media/recipes/<slug-of-title>-<id>/` (`recipe["folder"]`; renamed when the title changes, never while the pipeline holds `media_lock`) |
| `custom_components/recipes/pantry.py` | Pantry staples, pure Python: the starting list (English + Dutch), `is_staple` (whole-name match, tested in `test_parser.py`) |
| `custom_components/recipes/check.py` | The "Check this" flag, pure Python: `problems`, `open_problems`, `dismiss` (tested in `test_parser.py`) |
| `custom_components/recipes/week.py` | The "This week" list, pure Python: add / remove / 7-day expiry (tested in `test_parser.py`) |
| `custom_components/recipes/cooked.py` | The cooked log, pure Python: one date per day, undo, `times_cooked` / `last_cooked` (tested in `test_parser.py`) |
| `custom_components/recipes/collection.py` | Your own collections, pure Python: names, membership, delete keeps the recipes (tested in `test_parser.py`) |
| `custom_components/recipes/pdf.py` | "Share as PDF", pure Python + Pillow: `recipe_pdf` writes the PDF by hand (built-in Helvetica, Windows-1252 only, so emoji are dropped and ⅓ becomes 1/3; no PDF library or font files), dark app look on phone-shaped pages, thumbnail, tappable link to the original (`source_url` strips tracking parameters), amounts scaled to `?servings=` with the same rounding as `formatQty` in `app.js`, cups and ounces with `?units=original`, alternative steps as 2A / 2B (`step_numbers`). Never rating, own tips or developer data. Served by `GET /api/recipes/<id>/pdf` |
| `custom_components/recipes/config_flow.py` | Setup + options (AI Task, STT, language, transcribe, to-do list, notify) |
| `custom_components/recipes/const.py` | Keys, `TAG_GROUPS` (order = filter chip order in the app; mirrored in `app.js`) |
| `custom_components/recipes/frontend/` | The PWA: `index.html`, `app.js` (vanilla JS, no build step), `app.css`, `edit.js` + `edit.css` (the editor and copy flow; a classic script that gets its helpers from `app.js`), `sw.js`, manifest. Icons are drawn at runtime by `icons.py` |
| `shortcuts/build_shortcuts.py` | Builds the iOS shortcuts "Save Recipe" and "Recipe Timer" (sign on a Mac: `shortcuts sign --mode anyone`) |
| `dev/` | Local test Home Assistant with a fake AI; e2e, UI tests and golden parser tests (`dev/golden/`, see below) |

## How a recipe is made

1. The shortcut POSTs `{url}`, `{text}` or a file to the webhook. For a web link (not TikTok/Instagram/YouTube) the shortcut downloads the page on the phone and sends `{url, text: <html>}`, so sites that block servers work; `new_recipe_from_payload` then keeps only the recipe text/photo/JSON-LD (`page_text`, `page_image`, `page_jsonld`, never served) and the pipeline skips fetching. `sources.html_to_text` (page without JSON-LD) starts at the recipe card, drops menus, share lines, repeats and comments, max 12k chars. Some apps share a whole HTML page; `sources.best_url` finds the post link inside it, and the raw input is kept in `recipe["shared"]`.
2. `pipeline.process`:
   - **Social:** yt-dlp without cookies, then with Instagram cookies, then og-meta caption. The audio is transcribed when the caption is short or doesn't look like a recipe.
   - **Web:** JSON-LD or page text.
   - **Upload / text:** used as is.
   - Then the AI Task writes the recipe, `ai.normalize` cleans it up, and a notification goes to the phone (skipped for imports).
   - **Extraction mode** (option `extraction_mode`, Settings → Extraction; default `classic`, so OpenAI behaves as before). `lean` is for small local models (Ollama): `preprocess.prepare` cuts the material, the short `LEAN_PROMPT` makes the AI return title, description, tags, raw ingredient strings and step text only, and `parser.py` does the amounts, units, metric conversion and timers (`ai.lean_to_full`). A web page with complete JSON-LD (≥ 2 ingredients, ≥ 1 step, in the recipe language) skips the AI for ingredients and steps; only a tiny `TAGS_PROMPT` call picks tags (and a description if the page has none). If that call fails the recipe is still saved. Photos and PDFs always use the full lean prompt (the vision model reads them).
3. The app loads `/api/recipes`; media URLs are signed (`async_sign_path`), so `<video>`/`<img>` work without headers. They are `/api/recipes/media/<id>/<file>`, whatever the folder is called.
4. Every run leaves `debug.json` in the media folder: shared input, chosen URL, caption, transcript, web text, JSON-LD, mode, the material (raw) and the prepared material (lean), the prompt sent to the AI, the raw output, timings and errors. It is not in the Store and not served as media.

## Editing

- Edit (chip next to Ingredients, or ••• → Edit recipe) is a full-screen editor in `#app`, not a sheet and not a route. Nothing is saved until Done. The draft is in localStorage and comes back while the recipe is still the one it started from.
- An ingredient is one typed line ("200 g tofu, cubed"). Untouched items are sent back as they were; only changed lines are parsed (`PATCH` item `{line, was}`, preview via `POST /api/recipes/parse`), so editing never re-converts the rest. Section names, ≡ drag (also between sections), red minus with Undo, Return for the next line.
- Timers follow the step text until set by hand (`manual_timers`).
- Data: `steps[]` can have `tip`, `label` and `alt`. `alt` = another way of doing the step before it (5A / 5B), always single steps. On the recipe page it is one step number with a switch (Bart chose this over showing both); the pick is per device. Dragging moves the step with its alternatives.
- Amounts in steps ("hoisin sauce (4 tbsp)"): a step can have `uses` = [{as, group, name}], written by the classic prompt. The AI only points; the amount comes from the ingredient list, so servings and units apply. Nothing is shown when in doubt (part of it, divided over bowls, linked in two steps, name not found). `stepTexts` (app.js) and `step_texts` (pdf.py) must stay the same. Lean mode writes no links.
- Steps are one per cooking stage, not one per source line; optional extras and remarks are step tips.
- Tips: `my_notes` ("My tips", also editable straight from the recipe page), a per-step `tip`, and `source_notes` ("From the source").
- Units: "Metric | Original" above the ingredients when an item has `original`; per recipe, per device; the PDF and shopping list follow it. `scaleOriginal` (app.js) and `scale_original` (pdf.py) must stay the same.
- Copy and paste: a section (its ••• menu) or chosen steps (Copy steps) go to the app's own clipboard (localStorage, one section and one set of steps) and can be pasted into any recipe in the editor (the button under the sections adds at the end, a section's ••• menu pastes right below it); the text also goes to the phone's clipboard.
- The name of an alternative is a boxed field ("Name on the switch"), so it does not read as a heading.
- Copy from another recipe: from the editor, pick a recipe, tick sections and steps; a copy, not a link, optionally scaled to this recipe's servings.
- Versions (`recipe["versions"]`, never sent to the app; it gets `restore`: "original" | "mine" | null): the first edit keeps the original; "Read recipe again" and the developer view's apply on an edited recipe keep "mine". Step tips move to the matching new step, else to My tips. ••• restores either one.
- Content edits need status `ready` and a matching `base_updated` (else 409). Ticks are keyed by the line's or step's content, not its position.
- Ticking a step works like ticking an ingredient; a ticked step folds to one struck-through line (no tip, timers or switch; tap to open). Ingredient and step ticks live only in memory (`state.ingsDone` / `state.stepsDone`) and are gone once the recipe is left.
- Filters are never remembered: none on a fresh start, and they are cleared when the app comes back to the foreground (not during a shuffle session).
- Closing a recipe shows the cached library at once and refreshes it afterwards; waiting for the server left the recipe on screen, scrolled to its top. `history.scrollRestoration` is `manual`, the library scroll is kept in `state.libraryY`.

## Search, pantry staples, "Check this"

- Search matches titles, tags and ingredient names (the list API has `ingredients`: names only). Several ingredients with commas ("tofu, spinach, rice"): only ingredients count, most matches first, cards show "2 of 3". A term matches the start of a word, or the end of one for Dutch compounds ("rijst" in "basmatirijst"); no synonyms or translation.
- Pantry staples: listed in the shopping sheet but not selected. One household list on the server (Store key `staples`, absent = the starting list in `pantry.py`; `GET`/`POST /api/recipes/staples`, any user), edited in Settings. The whole ingredient name must be a staple, apart from words like "fine", "freshly ground", "extra virgin"; "salt and pepper" needs both. "bell pepper", "sesame oil" and "1 pepper" (a count) are not staples. The full recipe has `staple_names`; the matching is only in Python.
- "Check this": on the card and the recipe page for ready recipes with no ingredients, no steps, neither `servings` nor `servings_text`, or an ingredient without amount (no qty, unit or original). No amount is fine for staples, "to taste", "for garnish", toppings sections, amounts in words ("a handful", "juice of 1 lemon"), ice and cooking spray. Nothing is stored for the flag, so it covers old recipes. "It's fine" (`PATCH {"check_ok": true}`, not an edit) stores what was flagged in `recipe["check_ok"]`; only a new problem brings it back. `recipes.status` lists `check` per recipe.

## Settings and developer view

- The Settings sheet (•••) shows the integration options to admins (AI Task, language, extraction mode, transcribe, speech-to-text, to-do list, notify). They are the same keys as the Home Assistant options flow (`const.py`) and are saved with `async_update_entry`; the processor uses them at once.
- Developer view (admins): ••• on a recipe → Developer. Full screen on the phone, a sidebar next to the recipe from 1000px wide (on by default there, remembered per device). "Re-run AI only" uses the cached material with an extra instruction or an edited prompt, shows current next to new, and saves only on confirm. The Extraction picker there runs the same material as Classic or Lean (default: the setting), which is how to compare the two modes on a real recipe.

## Design rules (Bart's preferences)

- Apple Music dark look. UI text in English, metric units with the original amount shown small.
- Liquid glass: keep it **subtle**. The current `.glass` style is the one he likes. He rejected a version with bright moving rims as "fake glimmering". Only the highlight drifts slightly while scrolling (`GlassLight` in `app.js`).
- Landscape (screen wider than high and at least 600px: kitchen screen, laptop, iPhone on its side; Bart chose this over a separate cooking mode): the same recipe page in two columns. The recipe scrolls on the left, the video stays fixed on the right (whole picture, no crop), with the usual tap, hold and scrub; no pull-down or full screen there. An **Ingredients** button appears once they are scrolled past. A recipe without video has the ingredient list as the right column, scrolling by itself. CSS only plus `LANDSCAPE` in app.js (keep both queries the same); the developer sidebar pushes the columns left. Portrait is unchanged.
- **Get ready first**: a button above step 1 (only when the recipe has `prep`) opens a sheet with what to chop, mix or marinate, tickable like ingredients (ticks in memory, `state.prepDone`). `recipe["prep"]` = [{text, uses}], written by the classic prompt only, amounts shown and scaled like in steps. Older recipes get it with "Read recipe again"; lean mode and the JSON-LD shortcut write none. The editor does not touch it, so it can go stale after editing. A first version Bart wants to try; not in the PDF.
- Video: no play button and no autoplay. Tap the video to play. Pull down at the top, or tap the expand button, for in-page full screen: the hero grows to screen height and the recipe stays below it, so you just scroll on. It pauses when scrolled away and folds back only when scrolling has stopped.
- Video hold gestures (TikTok style, only while playing, normal hero and full screen): hold the right 20% for 2x forward, the left 20% to rewind at 2x; release returns to normal. A small "2x" pill (`.speed-hint`) sits above the scrub bar. A finger that moves before the hold (300 ms) is a scroll or swipe; while holding, up to 30px is allowed, and the pull-down and shuffle swipe wait (`Hold.active`). The release is not a tap. iOS freezes briefly when the speed changes, so starting 2x also jumps ahead by twice the last measured freeze (`recipes.ffStall` in localStorage, first guess 0.4 s, measured with `requestVideoFrameCallback`), so it feels like a skip. Rewind does not use a negative `playbackRate` (unreliable on iOS): the video is paused and muted and `currentTime` is stepped back by the clock, one seek at a time, so slow seeks drop frames, not speed. Smoothness depends on keyframe spacing (`video.py` copies H.264/HEVC as is); in headless Chromium with 1080p: about 18 frames/s with a keyframe every 2 s, 6 with one every 10 s.
- Filters: chips grouped Course / Protein / Cuisine / Extra; OR within a group, AND across groups; "All" clears. Tags on a recipe link to the filter.
- Library top right: **+** first, then **•••**.
- Playlists row: between the chips and the grid, one horizontally scrolling row of Apple Music style tiles (snap, no scrollbar): **Shuffle**, **This week**, **Not tried yet**, **Been a while**. Hidden while searching. Every tile after Shuffle is an entry in `playlists()` (app.js): a tile plus a grid page at `#/pl/<id>`, without chips or search. A new built-in playlist is one more entry and a `.pl-<id>` colour. Your own collections follow them.
- Collections: your own named groups ("Guests", "Meal prep"), one set for the household. Each is a tile after **Been a while**, in the order made, colour from its id, and a grid page `#/pl/c-xxxx` (newest first). Made, filled and emptied on the recipe page: the button under the title and source link reads "Add to collection" or the names it is in (not in the top bar, which is full); it opens a sheet with a tick per collection and a "New collection" field (a new one gets the recipe). Rename and delete: ••• on the collection's page. Deleting never deletes recipes. Store key `collections` = [{id, name}]; membership is `recipe["collections"]` (ids), set with `PATCH {"collection": id, "member": bool}` (not an edit, `updated` stays). API: `GET`/`POST /api/recipes/collections`, `PATCH`/`DELETE /api/recipes/collections/<id>`, any user; the list response has `collections`, a full recipe `all_collections`. Names are unique ignoring capitals, at most 40 characters, 50 collections.
- This week: a list kept on Home Assistant, so every device shows the same one. A recipe drops off 7 days after it was added (rolling, per recipe); the recipe itself is never deleted. The calendar button on the recipe page (also in a Shuffle session) adds it, a second tap removes it, and adding again restarts the count. Stored as `recipe["week_added"]` (`week.py`; nothing runs to expire it, the age is checked on read), set with `PATCH {"this_week": bool}`, which does not change `updated`; the app gets `week_until`. The tile opens a grid like the library with "5 days left" on each card, soonest first. Bart wants nothing extra for now (no "all ingredients to the shopping list").
- Cooked log: **Cooked it** at the very end of the recipe page logs today (the phone's date). The same button then reads "Cooked today · Undo" until the day is over. One entry per day, on the server, so every device sees it: `recipe["cooked"]` = sorted dates, set with `PATCH {"cooked": bool, "date": "YYYY-MM-DD"}` (not an edit, `updated` stays; `date` is optional). The app only gets `times_cooked` and `last_cooked`. Shown under the stars ("Last made 3 weeks ago · 4 times") and as a third line on cards ("Made 3 weeks ago · 4×"). Cooking does not take a recipe off This week. Earlier days can't be entered or removed in the app.
- **Not tried yet**: ready recipes never marked cooked, newest first. **Been a while**: cooked, but not in the last 42 days (`AWHILE_DAYS`), longest ago first, then most often made. The log starts empty, so at first everything is untried.
- Shuffle is also how Bart cleans out recipes he will never cook. It is the **ordinary recipe page** (Bart rejected a separate card deck: it should feel integrated), in a session: the hero starts almost full screen (`.detail.shuffling .hero`, title, stars and total time below it), you scroll down to read and swipe on. Recipes come from the filtered list (all ready recipes if the filter matches none). Without a course filter it is **meals only** (`isMeal`: recipes that are only Snack / Dessert / Baking / Sauce stay out; no course tag counts as a meal); picking a course chip shows that course. A clearly horizontal swipe right to left slides to the next random recipe (a shuffled bag: no repeats until every recipe was shown, never the same one back to back; ArrowRight works too), left to right goes back through the last 5; Back goes to the library and ends the session. The page follows the finger a little; only the content moves, never `.nav-float`/`.nav-bar` (fixed inside a transform). It yields to vertical scrolling, the hero pull-down (`Swipe.horizontal`) and sideways scrollers. A **trash button** next to the heart (only in a session) asks nothing: the next recipe shows, an Undo bar stays for 6 s, and only then (or on the next delete or hiding the app) is the recipe deleted on the server.
- Rating and photos: five tappable stars under the title (`rating` 1-5, tap the same star to clear; shown as "★ 4" in the card's sub line). "Add photo" (••• menu, the Photos section, or a button on a recipe without any picture) POSTs to `/api/recipes/<id>/photos`; the first photo of a recipe with no thumbnail becomes the thumbnail (`media.image`, `image_is_photo`), later ones are slides in the Photos row (`media.photos`, files `photo-<hex>.jpg`, removable; downloaded media is not).
- Sharing: ••• on a recipe → **Share as PDF** (Bart chose this over a public web page, which would expose the Home Assistant address). The file is fetched while the menu opens, because iOS only opens the share menu directly from a tap; without `navigator.share` it downloads. When the recipe page's look changes, keep `pdf.py` in step.
- Sheets are attached to the bottom edge of the screen and the page behind them does not scroll.
- Ask Bart when a request is ambiguous; he often sends screenshots or screen recordings. Pull frames from recordings with ffmpeg and look at them before guessing.

## Removed: weekly supermarket offers

The Bonus playlist, ingredient glow and automatic fetching of Albert Heijn, Jumbo, Lidl and Dirk offers were built and then removed again (too gimmicky, cost performance). The last version is in git at commit `57d5afa` (`git show 57d5afa:CLAUDE.md` has the full notes and the lessons about matching).

## Develop and test

One-time setup on the Mac (needs `brew install python@3.14 ffmpeg node`; all three are installed on Bart's Mac):

```bash
./dev/setup.sh            # venv with Home Assistant 2026.10.4, symlinks the integration, Playwright
./dev/run.sh              # keeps running: fixture server :8000 + Home Assistant :8123
python3 dev/bootstrap.py  # once: onboarding (user dev / devpass123) + adds Recipes with the fake AI
```

The video tests fetch the fixtures as "TikTok" via `tiktok.com.localhost`, which macOS resolves to 127.0.0.1 by itself.

Every change:

```bash
dev/.venv/bin/python dev/test_parser.py   # golden tests for parser, preprocess, JSON-LD shortcut (no HA needed)
python3 dev/e2e.py        # backend end to end (deletes all recipes in the dev instance)
node dev/ui_check.js      # emulated iPhone 15 Pro + a wide screen: buttons, sheets, settings, filters, video, developer view; screenshots in dev/shots/
```

Restart `dev/run.sh` after Python changes. Frontend changes only need a reload, but the asset version (`?v=`) is computed at startup, so restart to be sure. Look at the screenshots: visual changes are judged by eye. The fake AI (`dev/fake_ai`) always returns the same "Test Dish" (classic: structured JSON; lean prompt: raw strings; tags prompt: tags only); real extraction quality can only be checked on Bart's Home Assistant, and lean mode on a real small model only there too.

Golden fixtures live in `dev/golden/*.json` (inputs plus `expected`). After a deliberate parser change run `test_parser.py --update` and read the diff. `dev/make_golden.py <debug.json or media folder>` turns a real debug.json into a sanitized fixture; the repo is public, so read it for names before committing.

## Deploy to Bart's Home Assistant

1. Commit and `git push` to `main` (GitHub `B4rtLB/ha-recipes`).
2. HACS: refresh and download the repo (HACS id `1452012367`). With the Home Assistant MCP tools: `ha_manage_hacs` `update_information`, then `download`. Without them, Bart does it in HACS → Recipes → ⋮ → Redownload.
3. Restart Home Assistant (`ha_restart`). It takes 1–6 minutes; the MCP server is down meanwhile and may return 502s for a bit.
4. Check `/recipes/` serves a new `app.js?v=`, and `recipes.status` (optionally with `id`) shows the recipes are fine.
5. Bart closes and reopens the app. The service worker serves the old shell once (stale-while-revalidate).

Bart has a Home Assistant backup and allows deploying tested changes. Re-processing one recipe: `recipes.retry` with `id`.

## Gotchas

- In the editor, don't hide or show anything on blur: the button under the finger moves before the tap lands (that is why the "Shows as" line stays until another line is focused).
- The dev Home Assistant (2026.10) reverts a non-default `server_port` after 5 minutes and exits. Run it on 8123.
- iOS ignores `overflow: hidden` on the body in standalone mode. `ScrollLock` pins the body (`position: fixed` + negative top) while a sheet is open; code that reads `window.scrollY` must check `ScrollLock.on`.
- In the Home Screen app, pinning the body for a sheet leaves `html` empty and iOS then ends the screen a status bar too high (black band under the sheet). `html.locked` has a `min-height` for that. Desktop browsers and Safari don't show it: check in the simulator with the app added to the Home Screen.
- The sheet opens with a spring that overshoots, so it extends 48px below the screen; keep that when changing `.sheet`.
- `position: fixed` breaks inside an element with a transform. Page transitions use `animation-fill-mode: backwards` for that reason; keep it.
- iOS ignores scroll corrections during momentum scrolling. Change layout above the viewport only when scrolling has stopped, and compensate by measuring an anchor element.
- Safari has no SVG-filter backdrops (no real refraction); glass is blur, saturation and highlights.
- `yt-dlp` is pinned in `manifest.json`; bump it when TikTok or Instagram downloads break. Instagram often needs cookies (app → Settings).
- Don't edit `.storage` files by hand; use the API or services.
