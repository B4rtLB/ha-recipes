# Recipes for Home Assistant: notes for Claude Code

Bart's personal recipe app. Recipes are shared from the iPhone (TikTok, Instagram, websites, photos, PDFs, text) to a Home Assistant webhook. A custom integration turns them into structured recipes. A full-screen web app in Apple Music dark style is served by Home Assistant at `/recipes/`.

This repo is **public** (HACS installs from GitHub). Never commit URLs, webhook ids, tokens, cookies or other personal data, nor anything copied from Bart's recipes, `debug.json` files or Albert Heijn lists. Bart's Nabu Casa URL and webhook id are not in the repo; ask him if you need them.

## Read the notes for your task first

This file has what every session needs. The details, with the reasons and what Bart chose or rejected, are in `dev/notes/`. **Before you plan or change something, read the whole file that covers it**; a task often needs two.

| You work on | Read |
|---|---|
| Importing, the AI prompt, amounts, transcripts, step times, "Check this", `debug.json` | `dev/notes/reading.md` |
| Editor, versions, what a step or ingredient can hold, amounts in steps, units | `dev/notes/editing.md` |
| Anything in `frontend/`: look, landscape, sheets, iOS, service worker, start; Settings and developer view | `dev/notes/app.md` |
| Recipe page: ticking steps, video, photos, rating, cooked log, PDF | `dev/notes/recipe-page.md` (and `app.md`) |
| Library: search, filters, playlists, This week, collections, Shuffle | `dev/notes/library.md` (and `app.md`) |
| Shopping sheet, pantry staples, Albert Heijn | `dev/notes/shopping.md` (and `app.md`) |
| What a file does exactly | `dev/notes/files.md` |
| Something new: Bart's ideas for later (don't start on them unasked) | `dev/notes/ideas.md` |

Keep it this way: a new rule or decision goes in the notes file, in the same commit as the code. Only what every session must know goes here.

## Layout

All in `custom_components/recipes/`. "Pure" files have no Home Assistant imports and are tested in `dev/test_parser.py`.

| Part | Files |
|---|---|
| Setup, services, API | `__init__.py`, `views.py` (`/api/recipes...`, webhook, media), `config_flow.py`, `const.py`; pure: `export.py` (`recipes.get`) |
| Reading a recipe | `pipeline.py` (the queue), `sources.py` (links, web pages), `video.py`, `ai.py` (prompt, `normalize`); pure: `parser.py`, `amounts.py`, `faithful.py`, `method.py`, `moments.py`, `check.py`, `crosscheck.py`, `suggest.py`, `debuglog.py` |
| Storage | `store.py` (one HA Store, media in `/media/recipes/`); pure: `locks.py` |
| Features, all pure | `edit.py`, `pantry.py`, `week.py`, `cooked.py`, `collection.py`, `usage.py` (which functions are used), `pdf.py` (needs Pillow) |
| Albert Heijn | `ah.py`; pure: `ah_products.py`, `ah_match.py`, `ah_look.py` |
| The app | `frontend/`: `app.js`, `app.css`, `edit.js`, `edit.css`, `usage.js`, `sw.js`, `index.html` (vanilla JS, no build step) |

Outside it: `shortcuts/build_shortcuts.py` (iOS shortcuts) and `dev/` (test Home Assistant with a fake AI, tests, notes).

## Rules that are easy to break

- **A new recipe, item or step field** goes in the prompt **and** `normalize` (`ai.py`), and in `export.py` if `recipes.get` should return it.
- **A new button, menu item, gesture or screen** gets a name in `usage.py` and `data-use` in its markup, or a test fails (`app.md`, "What gets used").
- **The same rule in two places:** `stepTexts`, `scaleOriginal` and `formatQty` in `app.js` match `step_texts`, `scale_original` and the amounts in `pdf.py`; `dev/golden/amounts.json` runs against both. When the recipe page's look changes, keep `pdf.py` in step.
- **AI answers must stay short:** over 3,000 tokens the whole reading fails. One line of JSON, no empty fields.
- **The AI points, the code counts:** amounts, times in the video and numbers of packs are calculated in Python, never taken from the AI when they can be checked.
- **Never learn from the amount log automatically;** it is for review by hand.
- **Albert Heijn:** the server asks AH only for links to product photos (anonymous token, products on the screen, each once; Bart's yes, Dec 2026), nothing else. No AH login or account, tests never contact AH or open the link, and the app never says products were added.
- **Not an edit** (`updated` stays): This week, cooked, collections, "It's fine".
- Don't bring back the weekly supermarket offers or the lean mode for local models (why: `shopping.md`, `reading.md`).

## Working with Bart

- UI text in English, metric units with the original amount shown small. Apple Music dark look, **subtle** liquid glass.
- Ask Bart when a request is ambiguous; he often sends screenshots or screen recordings. Pull frames from recordings with ffmpeg and look at them before guessing.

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
dev/.venv/bin/python dev/test_parser.py   # golden tests for parser, JSON-LD reference, source check, amounts in pdf.py (no running HA, but the package: use dev/.venv)
node dev/test_amounts.js                  # the same amounts.json cases against app.js (no browser, no HA)
python3 dev/e2e.py        # backend end to end (deletes all recipes in the dev instance)
node dev/start_check.js   # service worker pruning, the saved list copy, GlassLight's filter, usage counts in batches (no HA needed)
node dev/ui_check.js      # emulated iPhone 15 Pro + a wide screen: buttons, sheets, settings, filters, video, developer view, usage counts (ui_usage.js) and guided fixing (ui_fix.js), both also on their own; screenshots in dev/shots/
```

Restart `dev/run.sh` after Python changes. Frontend changes only need a reload, but the asset version (`?v=`) is computed at startup, so restart to be sure. Look at the screenshots: visual changes are judged by eye. The fake AI (`dev/fake_ai`) always returns the same "Test Dish"; real extraction quality can only be checked on Bart's Home Assistant.

Golden fixtures live in `dev/golden/*.json` (inputs plus `expected`). After a deliberate parser change run `test_parser.py --update` and read the diff. `amounts.json` is the one shared with the app: after `--update` there, `node dev/test_amounts.js` must pass too. `dev/make_golden.py <debug.json or media folder>` turns a real debug.json into a sanitized fixture; the repo is public, so read it for names before committing.

## Several sessions at once

There is one real Home Assistant and one `main`, so sessions build side by side but deploy one at a time.

- **One main session** plans, reviews, merges to `main` and deploys, after Bart's yes. You are the main session only if Bart says so or asks you to deploy; otherwise you work on a task.
- **A task session** works on its own branch (`claude/<topic>`), pushes only that branch, and never pushes to `main`, installs through HACS, restarts Home Assistant or changes recipes on it. Reading there is fine.
- Finish a task with: all tests below passing, the branch pushed, and a short report for the main session (what changed, how it was tested, screenshots for anything visible, what Bart still has to judge).
- Before the main session merges: bring the branch up to date with `main`, run all the tests again, and merge one branch at a time.
- Two tasks that both change `app.js` or the prompt in `ai.py` get in each other's way: do those one after the other.
- GitHub runs the quick tests on every pushed branch (`.github/workflows/tests.yml`: `test_parser.py`, `test_amounts.js`, `start_check.js`). `e2e.py` and `ui_check.js` need a running Home Assistant, so run those yourself, `e2e.py` first (the UI check expects its recipes). In a Linux container: `127.0.0.1 tiktok.com.localhost` in `/etc/hosts`, and `PYTHON=<python3.14> SKIP_NODE=1 ./dev/setup.sh`.

## Deploy to Bart's Home Assistant

1. Main session only, after Bart's yes: `git push` to `main` (GitHub `B4rtLB/ha-recipes`).
2. HACS: refresh and download the repo (HACS id `1452012367`). With the Home Assistant MCP tools: `ha_manage_hacs` `update_information`, then `download`. Without them, Bart does it in HACS → Recipes → ⋮ → Redownload.
   Auto mode may refuse the HACS `download` as a destructive action: then ask Bart, and retry only after his yes.
3. Restart Home Assistant (`ha_restart`). It takes 1–6 minutes; the MCP server is down meanwhile and may return 502s for a bit.
4. Check `/recipes/` serves a new `app.js?v=`, and `recipes.status` (optionally with `id`) shows the recipes are fine.
5. Bart closes and reopens the app. The service worker serves the old shell once (stale-while-revalidate).

Bart has a Home Assistant backup and allows deploying tested changes. Re-processing one recipe: `recipes.retry` with `id`.

## Gotchas

- The dev Home Assistant (2026.10) reverts a non-default `server_port` after 5 minutes and exits. Run it on 8123.
- `yt-dlp` is pinned in `manifest.json`; bump it when TikTok or Instagram downloads break. Instagram often needs cookies (app → Settings).
- Don't edit `.storage` files by hand; use the API or services.
- The dev Home Assistant (`dev/run.sh`) crashes with exit code 139 (a segfault) every time it stops, after Home Assistant itself has shut down: a Python 3.14 / compiled-package bug on macOS, not the integration. Test runs that finished before it are valid. Calling `homeassistant.restart` on the dev instance stops it instead of restarting it: start `./dev/run.sh` again.
- `dev/.venv` holds absolute paths: after moving or copying the project folder, run `./dev/setup.sh` again (or delete `dev/.venv` first).
- Reading Bart's real `debug.json` files: the Home Assistant MCP connector's Terminal & SSH app (read-only commands, `jq` is there, `python3` is not). Signed media links don't serve JSON. Keep anything copied from them in a git-ignored folder; never commit it.
