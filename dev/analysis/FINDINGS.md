# What could be leaner or better

An analysis of the whole app at commit `44f241d` (December 2026). Nothing was changed. Each
finding says:

- **Where**: `file:line` (paths from `custom_components/recipes/` unless the path says otherwise).
- **Why it matters**: speed on the old Home Assistant laptop or the iPhone, maintenance, or risk of bugs.
- **How sure**: *checked* (read in the code, searched across the repo, or measured) or *likely*
  (follows from the code, but not seen on your own Home Assistant or iPhone).
- **Fix**: small (an hour or two), medium (half a day to a day) or large (several days).
- **Visible?**: whether you would notice anything after the change.

"Unused" claims were checked with a search over the integration, the web app, the shortcuts and
`dev/`. Your own Home Assistant was not touched, so nothing here was measured on it. The only
test run was `dev/test_parser.py` (146 cases, all passing).

---

## The 5 most worthwhile

### 1. Big shared pages are kept three or four times, and sent to the AI and the phone

- **Where**: `pipeline.py:226-232` (debug gets `shared` and `input_text`, and `input_text` becomes a
  `RECIPE TEXT:` block), `pipeline.py:162` (`material` saved), `pipeline.py:465` (the `prompt`,
  which contains the material again, saved), `pipeline.py:409-422` (the retry saves a second full
  prompt plus `first_output`), `pipeline.py:491` (written with indentation),
  `pipeline.py:772-774` (`input_text` has no size limit), `views.py:821-830` (the developer view
  gets the whole file).
- **What happens**: everything that went into the AI is written to `debug.json` as `input_text`,
  as `material`, inside `ai.prompt` and, after a source-check retry, inside `ai.retry.prompt` once
  more. Recipes shared with an older shortcut, which sent the whole page as text, have that page in
  `input_text`. Today's code only strips a page when a link was found next to it
  (`pipeline.py:748`), and it never cleans up the old records. For those recipes the page also
  sits in the Store and goes to the AI in full every time they are read again: more tokens, a
  slower answer, and the prompt rule that "RECIPE TEXT is the user's own note and wins on amounts"
  is applied to a web page. A 400 KB page saved three times is about the 1.3 MB you saw.
- **Why it matters**: the developer view downloads the whole file to the phone and draws it as
  text, which is slow on the iPhone. The service worker also keeps a copy. Reading the recipe
  again costs more and can read worse.
- **How sure**: the duplication is *checked*. That the 1.3 MB files come from an old share in
  `input_text` is *likely*; your files were not read.
- **Fix**: medium.
  - In `new_recipe_from_payload`, also treat HTML without a link as a page, and cap `input_text`
    (for example at 20,000 characters).
  - A one-off clean-up at startup: an `input_text` that is HTML goes through `content_from_html`,
    like a new share.
  - Write the material once in `debug.json`: keep `prompt` and drop `material`, or keep `material`
    and rebuild the prompt when the developer view needs it. Drop the indentation.
  - Let `/debug` cut long blocks and load the full text only when a block is opened.
- **Visible?**: the developer view opens faster. Old recipes read again from the actual recipe
  text instead of a whole page. Nothing else changes.

### 2. Opening the app always waits for the network before showing recipes

- **Where**: `frontend/app.js:258-265` (`loadList`), `frontend/app.js:422-427` (the "Loading
  recipes…" splash while `state.recipes` is empty), `frontend/sw.js:69-77` (recipe JSON is
  network-first and the saved copy is only used offline), `frontend/app.js:109-118` (token
  refresh), `frontend/app.js:231-233` and `app.js:2391` (`/settings` on every start just to learn
  whether you are an admin).
- **What happens**: the app files come from the phone at once, but the library starts empty.
  Home Assistant access tokens last 30 minutes, so a cold start usually does a token refresh first
  and only then fetches the list over the internet. The service worker already has the last list,
  but only uses it when there is no connection. At the same time `/settings` runs on the server,
  and after a Home Assistant restart it imports yt-dlp first (`views.py:735-743`; 0.16-0.46 s on
  this Mac, more on the laptop).
- **Why it matters**: every time you open the app from the Home Screen you look at a splash for
  the length of two round trips through Nabu Casa.
- **How sure**: the order of events is *checked* in the code. The actual waiting time on your
  phone was not measured.
- **Fix**: small to medium. Keep the last list in localStorage (or ask the service worker for its
  copy) and draw it at once, then refresh in the background (`refreshLibrary` already redraws only
  when something changed). Put `is_admin` in the list response and drop the `/settings` call at
  start. Signed picture links in an old list stay valid for a week, and pictures come from the
  service worker by path anyway.
- **Visible?**: yes. The library appears immediately when the app opens.

### 3. One lock for all media folders: adding a photo waits for any recipe being read

- **Where**: `store.py:57` (one `media_lock`), `pipeline.py:143` (held for the whole reading:
  download, ffmpeg, speech-to-text and both AI calls), `views.py:525` and `views.py:553` (adding
  and removing a photo wait for it), `store.py:164-166` (a folder rename is skipped while the lock
  is held).
- **What happens**: while any recipe is being read, which can take minutes for a video, "Add
  photo" and "Remove photo" on **another** recipe hang with "Adding photo…". A title change,
  restore or developer apply on another recipe skips its folder rename while the lock is held, and
  nothing renames it later. The pipeline only renames its own recipe.
- **Why it matters**: a confusing wait, and folder names that quietly stop matching their titles.
  The names are only for you browsing `/media`, because the app uses ids.
- **How sure**: *checked*.
- **Fix**: small. One lock per recipe id (a dictionary of locks) instead of one for everything.
- **Visible?**: yes, photos are added at once while another recipe is being read. Nothing else
  changes.

### 4. The copies in app.js and pdf.py already differ, and no test compares them

- **Where**: `frontend/app.js:177-193` (`formatQty`) against `pdf.py:123-148` (`format_qty`);
  `app.js:1199-1218` against `pdf.py:340-367` (`scaleOriginal` / `scale_original` with their own
  number readers); `app.js:1230-1267` against `pdf.py:370-456` (`PART_BEFORE`, `PER_PORTION`,
  `stepTexts` / `step_texts`).
- **What happens**: Python's `round()` rounds halves to the even number and JavaScript's
  `Math.round` rounds them up. Running both `formatQty` versions on 2,884 amounts gave **156
  different results**, for example 2.25 g shows as "2,3" in the app and "2,2" in the PDF, and
  0.85 tsp as "0,9" against "0,8". Tiny amounts get a point in the app and a comma in the PDF
  ("0.05" against "0,05"). The amounts in steps are only tested on the Python side
  (`dev/test_parser.py:182`); nothing checks the JavaScript copy.
- **Why it matters**: the PDF can show different amounts from the app, mostly yeast, salt and
  spices after scaling. Every later change to these rules has to be made twice, by hand.
- **How sure**: *checked* (both functions run side by side in a scratch script).
- **Fix**: small to medium.
  - Make `format_qty` round halves up like the app (`math.floor(x + 0.5)`), and use the comma in
    the app's tiny-amount branch.
  - Add one shared case file (for example `dev/golden/amounts.json`: quantity, unit, factor and
    step text in; text out) that `test_parser.py` runs against `pdf.py` and a short node script
    (or `ui_check.js`) runs against the `app.js` functions. Drift then fails a test instead of
    showing up in a PDF.
  - The other pairs are easier: the app can get `TAG_GROUPS` from the list response and add only
    its own "Video" chip (`app.js:325-330` against `const.py:50-55`). For `LANDSCAPE`
    (`app.js:71` against `app.css:710` and `app.css:751`), JavaScript could set a `landscape`
    class on `<html>` from the one `matchMedia`, and the CSS could use that class, leaving a
    single query.
- **Visible?**: only that PDF amounts always match the app.

### 5. The glass light runs on every page change, also 4 times a second while a video plays

- **Where**: `frontend/app.js:1871-1894` (`GlassLight`), `app.js:1892` (a `MutationObserver`
  on the whole `<body>`, including all nested elements), `app.js:1636` (the video's time label
  is rewritten on every `timeupdate`), `app.js:1926` (the timer dock rewrites its clock text
  every second).
- **What happens**: each of those text changes counts as a page change, so the glass light
  measures every visible `.glass` element and writes two style values to each, a few times a second
  for as long as a video plays or a timer runs. 39 lines of app.js add `.glass` elements,
  including the play badge on every video card.
- **Why it matters**: on the iPhone, glass elements are blurred (backdrop filter) and costly to
  draw again, so this work happens during video playback and while a timer runs, when nothing on
  the screen moved. It is likely part of what makes an older phone warm or less smooth.
- **How sure**: the mechanism is *checked*. The cost on your phone is *likely*; it was not
  profiled.
- **Fix**: small. Observe only `#app` and `#sheet-root` for added or removed children (not the
  whole tree), or call `GlassLight.update()` after each render, which `renderLibrary` and
  `renderPlaylist` already do.
- **Visible?**: no change in the look (the light only moves when something moves); possibly
  smoother scrolling and video.

---

## Other findings, in order of value

### 6. Each web recipe keeps the page three times in the Store

- **Where**: `sources.py:436-440` and `pipeline.py:753-756`: `page_text` is "SCHEMA.ORG RECIPE
  (JSON-LD)" plus the compact JSON-LD, `page_jsonld` is the **full** JSON-LD (with reviews,
  nutrition, images, video objects), and `page_body` is the readable page. All three go into the
  Store. They are also kept for TikTok/Instagram links, where they are never used (the social
  branch in `pipeline.py:253` does not read them).
- **Why it matters**: measured on 14 saved recipe pages, this is 4-35 KB per web recipe, mostly
  the same data twice. The Store file is written again in full after every rating, heart, tick on
  This week and every progress step of a reading, and it is in every backup.
- **How sure**: sizes *checked* on saved pages; your Store size was not looked at.
- **Fix**: small. Keep only the slim JSON-LD (`slim_jsonld`) and `page_body`, and rebuild
  `page_text` from the JSON-LD when it is needed. Or move all page material to a `page.json` in the
  media folder next to `debug.json`. A one-off migration slims the existing records.
- **Visible?**: no.

### 7. Lean mode is a large part of the code for a mode you don't use

- **Where**: `preprocess.py` (165 lines, lean only), `ai.py:163-297` (lean and tags prompts,
  `lean_to_full`), `pipeline.py:361-373` and `pipeline.py:428-458` (lean branch, JSON-LD
  shortcut), the Extraction option (`const.py:18-29`, `config_flow.py:55-62`, the Settings sheet
  and the developer view's mode picker), `dev/golden/prepare*.json`, and the lean answers of the
  fake AI.
- **Why it matters**: about 600 lines that every pipeline change has to keep working, for a mode
  that `CLAUDE.md` calls unfinished. The local-extraction experiment (its own branch) suggests a
  hybrid instead: classic stays the reader and a local reader becomes the source-check reference.
  `parser.py` would stay in every case, because the editor and the source check use it.
- **How sure**: *checked* that classic does not depend on these parts.
- **Fix**: medium to remove; nothing to keep it. This is your call: keep it if you plan to pick
  up local models, or park it on a branch and remove it from `main`.
- **Visible?**: the Extraction choice disappears from Settings and the developer view.

### 8. Reading a shared page runs on Home Assistant's main loop

- **Where**: `views.py:166-171` → `pipeline.py:743-759` → `sources.content_from_html`. The webhook
  handler calls this directly, not in a worker thread.
- **Why it matters**: while the regular expressions run over a page of up to 1 MB, the rest of
  Home Assistant waits (automations, the dashboard). Measured on this Mac: 8-37 ms for pages of
  0.7-1.1 MB. On the old laptop it is likely 3-5 times as long, once per shared web page.
- **How sure**: *checked* (timed with real pages).
- **Fix**: small. Run `new_recipe_from_payload` (or only its HTML part) with
  `hass.async_add_executor_job`, and keep the duplicate check and the Store write on the loop.
- **Visible?**: no.

### 9. Removing a recipe while it is being read can leave an orphan folder

- **Where**: `store.py:228-233` (`async_delete` removes the folder at once), `pipeline.py:143`
  (the reading goes on and yt-dlp or ffmpeg may write into the folder again).
- **Why it matters**: a folder in `/media/recipes` that no recipe points to. It is never cleaned up.
- **How sure**: *likely*.
- **Fix**: small. Take the per-recipe lock from finding 3 before removing the folder, or have the
  pipeline remove its folder when the recipe turns out to be gone.
- **Visible?**: no.

### 10. Dead code and leftovers (small clean-ups, nothing visible)

All checked with a repo-wide search.

| What | Where | Note |
|---|---|---|
| `ai.find_durations`, a wrapper nobody calls | `ai.py:371-373` | Callers use `parser.find_durations`. |
| `normalize_url` imported and re-exported, never used from pipeline | `pipeline.py:39`, `pipeline.py:791` | |
| `secrets` kept alive only through `__all__` | `config_flow.py:5`, `config_flow.py:114` | |
| `Path` kept alive only through `__all__` | `__init__.py:8`, `__init__.py:203` | |
| `window.RECIPES_VERSION`, never read | `frontend/index.html:25` | |
| `"version"` in the list response, never read | `views.py:272` | The app shows the version from `/settings`. |
| `total` computed and silenced with `void total` | `frontend/app.js:1619`, `app.js:1742` | |
| Copies of the copy, paste and pen icons | `frontend/edit.js:11-15` | Same as `I.copy`, `I.pen` (and nearly `I.paste`), which are already passed in `env.I`. |
| `build_prompt` repeats `_tag_lines` and `_with_extra` | `ai.py:151-160` against `ai.py:208-218` | |
| A second set of fraction tables and number readers | `pdf.py:340-355` (and `app.js:1199-1213`) | `parser._VULGAR` and `parser._value` already do this in Python. |
| `"title"` in the yt-dlp result, never used | `video.py:90` | |
| The full recipe sends `shared` (up to 6 KB) and `pipeline_notes`, which the app never reads | `views.py:83` | The developer view takes them from `debug.json`. |
| A misaligned line | `pipeline.py:268` | Works, but looks like a mistake. |

### 11. Leftovers of removed features

- **Weekly supermarket offers** (removed at `57d5afa`): no leftovers found in the integration, the
  web app, the shortcuts or the tests. Only `CLAUDE.md` mentions them, on purpose.
  (`dev/golden/faithful-supermarket.json` is the new source-check fixture, not the offers.)
  *Checked.*
- **Notes import** (removed at `75a98cf`):
  - `PLATFORM.notes` in `frontend/app.js:143` still labels recipes with platform `notes`. Keep it
    as long as old imported recipes may have that platform; `recipes.status` lists the platform
    per recipe, so you can check.
  - The comment "Imported note with a web link" at `pipeline.py:319` is stale. That branch still
    runs for text shared together with a link, so only the comment needs a new wording.
- **One-off migrations that run on every start**: `store.py:65-75` (remove "Quick" from long
  recipes, which `ai.normalize` already prevents for new ones) and `store.py:77-96` (give old
  media folders a readable name). They are cheap, but can go once every recipe in your Store has a
  `folder`. *Checked*; small; not visible.

### 12. `floorplan.html` is 2.2 MB and out of date

- **Where**: `floorplan.html` at the root of the repo, last refreshed in `6029ecf` (15 December),
  8 commits ago. It predates collections, the landscape page and faithful web imports. Neither
  `CLAUDE.md` nor the README mentions it.
- **Why it matters**: it makes every clone 2.2 MB larger and can mislead whoever opens it. HACS
  only installs `custom_components/recipes`, so your Home Assistant never gets it. A search for
  addresses, webhook ids and e-mail addresses found nothing personal in it.
- **How sure**: *checked*.
- **Fix**: small. Regenerate it, or move it out of the repo.
- **Visible?**: no.

### 13. The picture cache on the phone never shrinks

- **Where**: `frontend/sw.js:54-67`. Posters and pictures are cached by path, cache-first, with
  no expiry, and deleted recipes are never removed from the cache.
- **Why it matters**: storage on the phone grows with every recipe you ever opened, and a
  replaced `poster.jpg` or `image.jpg` (rare: reading again keeps the existing picture) would keep
  showing the old one.
- **How sure**: *checked* in the code; the effect is small.
- **Fix**: small. After loading the list, remove cached pictures of ids that are no longer in it.
- **Visible?**: no.

### 14. Each list request signs every picture link and works out every "Check this"

- **Where**: `views.py:265-273` and `views.py:76-106` (`serialize`: a signed link, `check.open_problems`,
  `week_until` and the cooked summary for each recipe), `frontend/app.js:267-280` (every 3 seconds
  while a recipe is being read).
- **Why it matters**: small today (76 recipes, a few milliseconds), and it grows with the
  library. It is not worth changing yet.
- **How sure**: *likely* small; not timed.
- **Fix**: small if it is ever needed: keep `check.open_problems` per recipe and recompute it only
  when the recipe or the staples change.
- **Visible?**: no.

### 15. One PATCH endpoint does six jobs

- **Where**: `views.py:296-363`. Rating, heart and tags; `check_ok`; `collection`; `cooked`;
  `this_week`; and content edits, each with its own early exit and checks. `this_week` can also be
  combined with an edit.
- **Why it matters**: the hardest part of `views.py` to follow, and every new "not an edit"
  action adds another branch.
- **How sure**: *checked*.
- **Fix**: medium. Small endpoints per action (`/week`, `/cooked`, `/collections/<id>/members`), or
  a table from key to handler. Low value while it works; better done together with the next new
  action.
- **Visible?**: no.

### 16. Tests

- No tests were found that test nothing: no skipped tests, and every golden file has cases
  (38 ingredients, 12 steps, 7 prepare, 5 JSON-LD, 1 page text, 1 source check). *Checked.*
- The gap is finding 4: the JavaScript copies of the amount rules are only tested indirectly,
  through one "Original shows cups" check in `dev/ui_check.js:675`.
- The "2x jumps ahead" video check in `ui_check.js` depends on timing and failed twice on a busy
  Mac before passing (from an earlier session's notes). If it keeps failing, wait for a measured
  frame instead of a fixed time.
- The fake AI always gives the same "Test Dish", so prompt quality and the source-check retry on
  a real recipe can only be checked on your Home Assistant. That is a known limit, not a fault.

---

## Fine as it is: leave alone

- **`app.js` size**: 133 KB, or 39 KB compressed, plus `edit.js` at 32 KB. After the first load
  both come from the phone's cache, and reading them takes milliseconds. Splitting them or adding
  a build step would cost more than it gains.
- **CSS**: no unused classes found. The only "unused" names (`pl-week`, `pl-untried`, `pl-awhile`)
  are built in JavaScript as `pl-<id>`.
- **The small pure modules** (`parser.py`, `faithful.py`, `check.py`, `pantry.py`, `week.py`,
  `cooked.py`, `collection.py`, `edit.py`): clear, each does one job, all tested.
- **One recipe at a time in the queue**: right for the laptop.
- **Signed media links with Range support**: simple, and video seeking works on iOS.
- **The service worker for the app shell** (stale-while-revalidate with a version in the name).
- **`video.py`**: copies H.264 and HEVC as they are and only transcodes other formats, which
  keeps the laptop's work low.
- **The hand-written PDF** without a PDF library: small and fast, and no extra dependency for HACS.
- **`debug.json` outside the Store**: the right place, it only needs to be smaller (finding 1).
- **The developer view**: used for real comparisons and well separated (admins only).
- **The shortcut builder** and the **dev harness** (`setup.sh`, `run.sh`, `bootstrap.py`,
  `make_golden.py`, the fake AI): do what they should.
- **Vanilla JavaScript without a framework**: fits a one-person app with no build step.
