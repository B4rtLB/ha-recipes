# How the Recipes app works

An overview of the whole app, written for Bart. It follows the code as it is at commit `44f241d`
(December 2026). File names are links into the repo; `CLAUDE.md` has the finer details and the
design rules.

The app has three parts:

1. **The iOS shortcuts** on the iPhone. "Save Recipe" sends what you share to Home Assistant,
   and "Recipe Timer" starts a timer in the Clock app.
2. **The integration** (Python) inside Home Assistant. It receives the share, gathers the
   material, asks the AI to write the recipe, checks it and saves it.
3. **The web app** (JavaScript) that Home Assistant serves at `/recipes/`. You add it to the
   Home Screen and it shows, edits and plays the recipes.

```mermaid
flowchart LR
  subgraph iPhone
    S[Share sheet<br>Save Recipe shortcut]
    A[Recipes web app<br>app.js + edit.js]
    T[Recipe Timer shortcut]
  end
  subgraph HA[Home Assistant]
    W[Webhook<br>views.handle_webhook]
    Q[Queue<br>pipeline.RecipeProcessor]
    AI[AI Task entity<br>OpenAI]
    STT[Speech-to-text]
    ST[(Store<br>.storage/recipes.recipes)]
    M[(Media folders<br>/media/recipes/...)]
    API[HTTP API<br>/api/recipes...]
  end
  S -->|link, page, text, photo or PDF| W --> Q
  Q -->|yt-dlp, ffmpeg, web fetch| M
  Q --> STT
  Q --> AI
  Q --> ST
  Q -->|notification| iPhone
  A <-->|JSON, signed media links| API
  API --- ST
  API --- M
  A -->|shortcuts://| T
```

---

## 1. The path of one recipe

### 1.1 Sharing on the iPhone

The **Save Recipe** shortcut ([shortcuts/build_shortcuts.py](../../shortcuts/build_shortcuts.py))
looks at what you shared:

| You share | The shortcut sends |
|---|---|
| A TikTok, Instagram or YouTube link | `{url}` only. Home Assistant downloads the video itself. |
| Any other link (a recipe website) | `{url, text: <the whole page>}`. The phone downloads the page first, because many sites block servers but let a phone in. |
| Text | `{text}` |
| A photo | the photo as a JPEG file |
| A PDF or other file | the file |

It POSTs this to the Home Assistant webhook and shows the answer ("Saving recipe…" or
"Already saved: …") as a notification. The webhook id is the only "password", so it is never in
the repo.

### 1.2 The webhook: a new record

[views.py](../../custom_components/recipes/views.py) `handle_webhook` → `create_from_request`:

- `_read_payload` accepts JSON, form data or a raw file body (Shortcuts can send all three) and
  recognises photos and PDFs by their first bytes.
- `pipeline.new_recipe_from_payload` picks the right link with `sources.best_url` (it skips
  script and image links, and a TikTok/Instagram/YouTube post link wins over other links).
- If the phone sent a whole web page, only the useful parts are kept: the recipe text, the photo
  link, the schema.org recipe data (JSON-LD) and the readable page text (`page_text`,
  `page_image`, `page_jsonld`, `page_body`). The scripts and ads around it are dropped.
- If the same link was saved before, nothing new is made ("Already saved").
- Otherwise a record with status `queued` is created in the Store, an upload is saved in the
  recipe's media folder, and the recipe id goes into the queue.

The same code also serves the **+** button in the app (`POST /api/recipes`) and the
`recipes.add` service.

### 1.3 The queue

`RecipeProcessor` in [pipeline.py](../../custom_components/recipes/pipeline.py) works through the
queue **one recipe at a time**, so the old Home Assistant laptop is never asked to do two
downloads or two AI calls at once. After a restart it puts unfinished recipes back in the queue,
and it waits up to three minutes for the AI Task entity, which loads late.

While it works, it writes a short progress text on the recipe ("Downloading video", "Listening
to video", "Writing recipe"). The app shows that on the card.

### 1.4 Collecting the material (`_collect`)

The goal is a list of text blocks for the AI, each with a label, plus files to attach.

- **Your own text** becomes a `RECIPE TEXT:` block.
- **A photo or PDF** becomes an attachment (photos are converted to JPEG first).
- **A social video**: [video.py](../../custom_components/recipes/video.py) runs yt-dlp
  (first without login, then with the Instagram cookies if you saved them), and ffmpeg makes the
  file play well on the iPhone (`hvc1` tag for HEVC, "faststart", H.264 kept as it is). It saves
  a poster picture. The caption becomes a `SOCIAL MEDIA CAPTION:` block. When the caption is short
  or has no amounts, the audio is cut out and sent to speech-to-text; the result becomes a
  `SPEECH TRANSCRIPT OF THE VIDEO:` block. If yt-dlp fails, the page's own preview text and
  picture are used instead (`sources.fetch_social_meta`).
- **A web page**: the page the phone sent is used; if there is none, the server downloads it
  ([sources.py](../../custom_components/recipes/sources.py) `fetch_web`). A page with JSON-LD gives
  two blocks: the JSON-LD itself and the readable page text next to it, because the JSON-LD
  often misses amounts in the steps, times and tips. A page without JSON-LD gives the readable
  text only (`html_to_text` starts at the recipe card and stops at the comments).

### 1.5 The AI call (`_read_recipe`)

There are two ways of reading, set under Settings → Extraction:

- **Classic** (what you use): one big prompt (`ai.PROMPT` in
  [ai.py](../../custom_components/recipes/ai.py)) with all rules: metric units with the original
  amount kept, one step per cooking stage, step tips, alternatives (oven or air fryer), timers,
  "Get ready first" jobs, ingredient groups, links from step words to ingredients (`uses`),
  tags. The AI returns JSON. If the JSON cannot be read, the call is made once more.
- **Lean** (an unfinished experiment for small local models): the material is cut down first
  ([preprocess.py](../../custom_components/recipes/preprocess.py)), the AI only returns raw lines,
  and [parser.py](../../custom_components/recipes/parser.py) works out amounts, units and timers.
  A complete JSON-LD page skips the AI except for a tiny call that picks tags.

The language option decides whether the recipe stays in its own language (the default) or is
translated to English or Dutch.

### 1.6 Checking against the source

Only for web pages with JSON-LD, in classic mode
([faithful.py](../../custom_components/recipes/faithful.py)):

- `review` holds the AI's reading against the page: is every ingredient there with the same
  amount, is every time in the steps still in the step text, are the step amounts still there,
  and is there nothing the page never mentions?
- If something differs, the AI is asked once more with a list of what was wrong
  (`retry_note`). The better of the two readings is kept.
- What is still wrong is saved as `source_check` and shows as "Check this: Differs from the
  source".
- `anchor` puts the page's own prep, cook and total time and number of servings over the AI's.

### 1.7 Cleaning up and saving

- `ai.normalize` makes the AI output safe: known tags only, "Quick" only when it takes 30 minutes
  or less, a Protein tag guessed from the title or ingredients when the AI forgot it, timers
  found in the text when the AI gave none, and the same length limits as a hand edit.
- If you had edited the recipe before ("Read recipe again"), `edit.before_reread` keeps your
  version as "mine" and moves your step tips to the matching new steps.
- The recipe is saved with status `ready`, the media folder gets its readable name
  (`<title>-<id>`), and the phone gets a notification "Saved to your recipes" (or the error).
- Every run writes `debug.json` into the media folder (see section 3).

```mermaid
sequenceDiagram
  participant P as iPhone shortcut
  participant W as Webhook
  participant Q as Queue (pipeline.py)
  participant AI as AI Task
  participant S as Store
  P->>W: link / page / text / file
  W->>S: new record (queued)
  W-->>P: "Saving recipe…"
  Q->>Q: collect material (video, captions, transcript, page)
  Q->>AI: prompt + material (+ photo/PDF)
  AI-->>Q: recipe as JSON
  Q->>Q: check against the page (JSON-LD pages)
  opt it differs
    Q->>AI: once more, with what was wrong
  end
  Q->>S: cleaned recipe (ready)
  Q-->>P: notification
```

---

## 2. The web app

### 2.1 How it starts and loads

- Home Assistant serves `index.html` at `/recipes/` without a login check. The page then signs
  in with Home Assistant's own login screen (OAuth) and keeps the tokens in the phone's storage.
- `index.html` loads `app.css`, `edit.css`, `edit.js` and `app.js`. Each link carries a version
  number (`?v=…`) that Home Assistant computes at startup from the contents of the files, so a new
  release is picked up.
- The **service worker** ([sw.js](../../custom_components/recipes/frontend/sw.js)) makes the app
  open instantly: it keeps the app files and the recipe pictures on the phone. Recipe data is
  always fetched fresh; the saved copy is only used when there is no connection.
- The app then asks `GET /api/recipes` for the library: a short summary of every recipe (title,
  tags, times, rating, ingredient names for the search, "Check this", cooked log, This week,
  collections) with a signed link to its picture. Signed links work in `<img>` and `<video>` without
  a login header and are valid for a week.
- Opening a recipe asks `GET /api/recipes/<id>` for the full recipe.
- Everything else is a small request: `PATCH` for a rating, heart, This week, Cooked it,
  collection or an edit; `POST` for a photo, the shopping list, "Read recipe again".

All screens are drawn by plain JavaScript (no framework, no build step). The address after `#`
says which screen is open: `#/` the library, `#/r/<id>` a recipe, `#/pl/<id>` a playlist or
collection.

### 2.2 The main screens

| Screen | What it does | Where |
|---|---|---|
| **Library** | Large title, **+** and **•••**, filter chips (Course / Protein / Cuisine / Extra), the Playlists row, and the grid of recipe cards. Bottom bar: Library / Favourites tabs and search. Search matches titles, tags and ingredients; "tofu, spinach" ranks by how many ingredients match. | `renderLibrary`, `chipsHTML`, `visibleRecipes` in app.js |
| **Playlists row** | Shuffle, This week, Not tried yet, Been a while, then your own collections. Every tile except Shuffle opens a grid page. | `playlists()`, `renderPlaylist` |
| **Shuffle** | The normal recipe page, starting with a big picture. Swipe for the next random recipe or back; the bin deletes with 6 seconds of Undo. | `startShuffle`, `shuffleGo`, `setupShuffleSwipe` |
| **Recipe page** | Video or picture (tap to play, pull down for full screen, hold a side for 2x), title, stars, cooked line, facts, source link, collections, "Check this", photos, ingredients (servings stepper, Metric / Original), shopping list, Get ready first, steps with timers and alternatives, tips, Cooked it. Landscape puts the video (or the ingredients) in a fixed right column. | `detailHTML`, `bindDetail`, `setupVideo` |
| **••• menu** | Open original, Share as PDF, Edit, Copy from another recipe, Add photo, Restore, Uncheck, Read recipe again, Developer (admins), Delete. | `openMoreSheet` |
| **Editor** | Full screen. Title, servings, ingredient lines typed as text ("200 g tofu, cubed", read by the server's parser), sections, steps with timers, tips and alternatives, drag to reorder, copy and paste between recipes. Nothing is saved until Done; a draft survives leaving the app. | [edit.js](../../custom_components/recipes/frontend/edit.js), server side [edit.py](../../custom_components/recipes/edit.py) |
| **Developer view** | For admins: everything in `debug.json` (material, prompt, raw output, timings, errors) and "Re-run AI only" with an extra instruction, an edited prompt or the other extraction mode. Shows current next to new and saves only on confirm. | `Dev` in app.js, `/debug` endpoints in views.py |
| **Settings** | Timer mode, and for admins the integration options (AI Task, language, extraction, speech-to-text, to-do list, notify), Instagram cookies, pantry staples, version info, webhook link, sign out. | `openSettingsSheet`, `SettingsView` |

Sheets (the menus that slide up) all come from one function, `openSheet`, which also pins the
page behind them (`ScrollLock`, needed because iOS ignores the usual trick in Home Screen apps).

### 2.3 What each file does

**Integration** (`custom_components/recipes/`)

| File | Job |
|---|---|
| `__init__.py` | Starts everything: loads the Store, starts the queue, registers the webhook, the web pages and the services (`recipes.add`, `status`, `retry`, `delete`, `set_tags`). Computes the asset version. |
| `const.py` | Option names, defaults, statuses and the tag list (`TAG_GROUPS`). |
| `config_flow.py` | The Home Assistant setup and options screens. |
| `views.py` | All HTTP: the app page, service worker, manifest, the JSON API, media files (with video seeking), PDF, shopping list, settings, developer endpoints and the webhook. |
| `pipeline.py` | The queue and the whole reading of a recipe (collect → AI → check → save), `debug.json`, the developer re-run. |
| `sources.py` | Links (which one is the recipe), web download, JSON-LD, readable page text, the social fallback. |
| `video.py` | yt-dlp, ffmpeg, posters, audio for speech-to-text, image conversion. |
| `ai.py` | The prompts, the AI Task call (with attachments), reading the JSON reply, `normalize`, lean helpers. |
| `faithful.py` | Holding the reading against the page (section 1.6). |
| `parser.py` | Reading an ingredient line or step text without AI: amounts, units, conversion to metric, timers. Used by the editor, the lean mode and the source check. |
| `preprocess.py` | Lean mode only: cuts captions and pages down to the recipe. |
| `edit.py` | Checking hand edits, reading typed lines, versions (original / mine), moving tips. |
| `check.py` | The "Check this" flag. |
| `pantry.py` | Pantry staples and the whole-name matching. |
| `week.py`, `cooked.py`, `collection.py` | This week, the cooked log and your collections (small and tested). |
| `pdf.py` | "Share as PDF", written by hand without a PDF library, in the app's dark style. |
| `store.py` | The Store and the media folders. |
| `icons.py` | Draws the app icons at startup. |

**Web app** (`custom_components/recipes/frontend/`)

| File | Job |
|---|---|
| `index.html` | The empty page that loads the rest. |
| `app.js` | Everything you see except the editor: login, API calls, library, playlists, shuffle, recipe page, video gestures, timers, sheets, settings, developer view, the subtle glass light. |
| `edit.js` | The editor and the copy/paste flow; gets its helpers from app.js. |
| `app.css`, `edit.css` | The Apple Music dark look, liquid glass, landscape layout, editor. |
| `sw.js` | The service worker (offline and instant start). |
| `manifest.webmanifest` | Name, colours and icons for the Home Screen. |

---

## 3. Where the data lives

| What | Where | Notes |
|---|---|---|
| All recipes, collections and pantry staples | One Home Assistant Store file: `.storage/recipes.recipes` | Loaded into memory at startup; the whole file is written again (one second after a change). Part of the normal Home Assistant backup. |
| Video, poster, picture, uploads, your photos | `/media/recipes/<title>-<id>/` | `recipe["folder"]` holds the folder name. It is renamed when the title changes. The app reaches files by id (`/api/recipes/media/<id>/<file>`), so a rename never breaks a link. On Home Assistant OS `/media` is outside the config backup by default. |
| `debug.json` | In the same media folder | What the last reading saw and did: shared input, chosen link, caption, transcript, page text, JSON-LD, the material, the prompt, the raw AI answer, the source check, timings, errors. Not in the Store and never served as a media file; only the developer view reads it. |
| Instagram cookies | `.storage/recipes_instagram_cookies.txt` | Only readable by Home Assistant. |
| Integration options | The Home Assistant config entry | The same keys from the HA options screen and the app's Settings. |
| On the phone | localStorage and the service worker cache | Login tokens, servings and units per recipe, the picked alternative, timers, the editor draft and clipboard, the developer view on/off. Ticks on ingredients and steps are only kept while the recipe is open. |

A recipe record holds, besides the recipe itself: its status and progress, the source (link,
platform, author), what was shared (`shared`, at most 6000 characters), the kept page material
for web recipes, `versions` (original and/or your version), rating, heart, `week_added`,
`cooked` dates, `collections`, `check_ok` and `source_check`.

---

## 4. The iOS shortcuts

- **Save Recipe** (described in 1.1) is built by `shortcuts/build_shortcuts.py` as an unsigned
  file and signed on the Mac (`shortcuts sign --mode anyone`). Without a webhook address it asks
  for one when you import it; the app's Settings has a "Copy webhook URL" button for that.
- **Recipe Timer**: when you tap a timer in a step and the timer mode is "Clock app", the app opens
  `shortcuts://run-shortcut?name=Recipe Timer&input=…` with the number of seconds, and the
  shortcut starts a timer in the Clock app. The app also shows the timer in its own dock at the
  bottom. With "Only show in this app" no shortcut is used.

---

## 5. Testing

- `dev/test_parser.py`: golden tests for the pure Python parts (parser, preprocess, JSON-LD,
  page text, the source check, editing, PDF amounts, This week, cooked log, collections, pantry,
  "Check this"). No Home Assistant needed. 146 cases, all passing at `44f241d`.
- `dev/e2e.py`: the backend end to end against a local test Home Assistant with a fake AI that
  always answers "Test Dish". It deletes all recipes in that test instance.
- `dev/ui_check.js`: the app in an emulated iPhone 15 Pro and a wide screen, with screenshots.
- Real reading quality can only be judged on your own Home Assistant, with the real AI.
