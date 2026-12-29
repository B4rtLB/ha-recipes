# The app: look, iOS, start and cache

Read this before changing anything in `frontend/`.

## Look

- Apple Music dark look. UI text in English, metric units with the original amount shown small.
- Liquid glass: keep it **subtle**. The current `.glass` style is the one he likes. He rejected a version with bright moving rims as "fake glimmering". Only the highlight drifts slightly while scrolling (`GlassLight` in `app.js`).
- Landscape (screen wider than high and at least 600px: kitchen screen, laptop, iPhone on its side; Bart chose this over a separate cooking mode): the same recipe page in two columns. The recipe scrolls on the left, the video stays fixed on the right (whole picture, no crop), with the usual tap, hold and scrub; no pull-down or full screen there. An **Ingredients** button appears once they are scrolled past. A recipe without video has the ingredient list as the right column, scrolling by itself. `LANDSCAPE` in app.js is the only copy of the query: it sets `html.landscape`, and app.css styles `:where(.landscape) …` (`:where` keeps the specificity it had inside a media query); the developer sidebar pushes the columns left. Portrait is unchanged.
- Sheets are attached to the bottom edge of the screen and the page behind them does not scroll.

## Start, cache and speed

- Closing a recipe shows the cached library at once and refreshes it afterwards; waiting for the server left the recipe on screen, scrolled to its top. `history.scrollRestoration` is `manual`, the library scroll is kept in `state.libraryY`.
- Opening the app draws the last list at once from localStorage (`ListCopy`, key `recipes.list`, written by every `loadList`) and refreshes it in the background; the "Loading recipes…" splash shows only on a first start without a copy. `refreshLibrary` redraws only on a change (a recipe deleted meanwhile disappears then), or when the list is over 3 days old so the cards get fresh signed links (they last a week; pictures come from the service worker by path anyway). A failed refresh shows nothing: the old list stays. A card of a recipe deleted meanwhile goes back to the library ("This recipe was deleted"). Signing in again clears the copy. The list response carries `is_admin`, so there is no `/settings` call at start (Settings and the developer view call it when opened).
- Service worker (`sw.js`): app shell stale-while-revalidate, posters and pictures cache-first by path, recipe JSON network-first (offline copy). A fresh list (at most every 10 minutes) removes the cached pictures and recipe JSON (recipe, PDF, debug) of ids that are no longer in it.
- `GlassLight` only runs when `.glass` elements are added or removed (or on scroll, resize, a toast): text that changes by itself (the video's time, the timer dock's clocks) does not trigger it.

## Settings and developer view

- The Settings sheet (•••) shows the integration options to admins (AI Task, language, transcribe, speech-to-text, to-do list, notify). They are the same keys as the Home Assistant options flow (`const.py`) and are saved with `async_update_entry`; the processor uses them at once.
- Developer view (admins): ••• on a recipe → Developer. Full screen on the phone, a sidebar next to the recipe from 1000px wide (on by default there, remembered per device). "Re-run AI only" uses the cached material with an extra instruction or an edited prompt, shows current next to new, and saves only on confirm.

## What gets used

Built Dec 2026 so Bart can see which functions can go and which deserve work. The app only shows numbers: it never hides or removes a function by itself.

- **Every new button, menu item, gesture or screen gets a name** in `FEATURES` (`usage.py`, by screen, with the text for the overview) and is counted in the app under that name. In the markup, `data-use` is the first attribute of everything that can be tapped: `data-use="recipe.week"` counts a tap (a field: a change; a `<summary>`: opening it), `"?menu.delete"` is counted by its own handler once it really happens (after "Are you sure?", a chosen file, a valid form), `"-"` is not counted on purpose (ticks and choices inside a sheet, Try again). `data-run`: taps within 5 seconds of each other count once (+ and −). Gestures and screens call `Usage.count(name)` where they succeed; in `edit.js` it is `count`. `test_parser.py` fails for a button without `data-use`, a name that is missing on either side, and a `?name` nobody counts; `ui_check.js` checks everything that is drawn.
- A renamed name starts again at 0; a removed one disappears from the overview.
- Not a use: a scroll, a swipe or pull that comes back, a cancelled question, a disabled button, pausing the video, tapping a step that has no place in the video. "Open the app" is a start, or coming back after more than 5 minutes.
- **Only names and numbers.** No recipe, search text, typed text, product or person: the server refuses names that are not in the list. The whole household together; phone (upright) and wide (`LANDSCAPE`) apart. Nothing leaves Home Assistant.
- `usage.js` counts in memory, writes to localStorage a second later (`recipes.use.<batch id>`), and sends a batch a minute later or when the app goes to the background (`keepalive`, because iOS stops the page soon after). A batch that got no answer is sent again unchanged with the same id, and the server counts an id once. A batch left behind by a stopped page is sent by the next one, when it is over 2 minutes old. It does not use `api()`: counting must never ask for a new token or sign in. Everything in it fails silently.
- The server (`UsageLog` in `store.py`) has its own Store, `recipes.usage`, written at most once in 5 minutes and when Home Assistant stops. Days older than 92 days are added up into months. A function added later has its own "counted since".
- API: `POST /api/recipes/usage` {id, days: {"2026-03-08": {phone: {name: n}, wide: {…}}}}, any user; `GET` the overview, admins. Shown in Settings → **What gets used** (admins).
- Only one person's use: possible, not built. The server knows who sends a batch, so a setting could leave out everybody but one user, still without storing names.

## iOS

- iOS ignores `overflow: hidden` on the body in standalone mode. `ScrollLock` pins the body (`position: fixed` + negative top) while a sheet is open; code that reads `window.scrollY` must check `ScrollLock.on`.
- In the Home Screen app, pinning the body for a sheet leaves `html` empty and iOS then ends the screen a status bar too high (black band under the sheet). `html.locked` has a `min-height` for that. Desktop browsers and Safari don't show it: check in the simulator with the app added to the Home Screen.
- The sheet opens with a spring that overshoots, so it extends 48px below the screen; keep that when changing `.sheet`.
- `position: fixed` breaks inside an element with a transform. Page transitions use `animation-fill-mode: backwards` for that reason; keep it.
- iOS ignores scroll corrections during momentum scrolling. Change layout above the viewport only when scrolling has stopped, and compensate by measuring an anchor element.
- Safari has no SVG-filter backdrops (no real refraction); glass is blur, saturation and highlights.
