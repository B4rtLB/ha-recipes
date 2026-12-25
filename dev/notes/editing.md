# Editing

Read this before changing the editor (`edit.js`, `edit.py`), versions, or what a step or ingredient can hold.

- Edit (chip next to Ingredients, or ••• → Edit recipe) is a full-screen editor in `#app`, not a sheet and not a route. Nothing is saved until Done. The draft is in localStorage and comes back while the recipe is still the one it started from.
- An ingredient is one typed line ("200 g tofu, cubed"). Untouched items are sent back as they were; only changed lines are parsed (`PATCH` item `{line, was}`, preview via `POST /api/recipes/parse`), so editing never re-converts the rest. Section names, ≡ drag (also between sections), red minus with Undo, Return for the next line.
- Timers follow the step text until set by hand (`manual_timers`).
- Data: `steps[]` can have `tip`, `label` and `alt`. `alt` = another way of doing the step before it (5A / 5B), always single steps. On the recipe page it is one step number with a switch (Bart chose this over showing both); the pick is per device. Dragging moves the step with its alternatives.
- Amounts in steps ("hoisin sauce (4 tbsp)"): a step can have `uses` = [{as, group, name}], written by the classic prompt. The AI only points; the amount comes from the ingredient list, so servings and units apply. Nothing is shown when in doubt (part of it, divided over bowls, linked in two steps, name not found). `stepTexts` (app.js) and `step_texts` (pdf.py) must stay the same: `dev/golden/amounts.json` runs against both (`test_parser.py` and `node dev/test_amounts.js`); in app.js the shared rules sit between `// >>> amounts` and `// <<< amounts`, which the node test reads.
- Steps are one per cooking stage, not one per source line; optional extras and remarks are step tips.
- Tips: `my_notes` ("My tips", also editable straight from the recipe page), a per-step `tip`, and `source_notes` ("From the source").
- Units: "Metric | Original" above the ingredients when an item has `original`; per recipe, per device; the PDF and shopping list follow it. `scaleOriginal` (app.js) and `scale_original` (pdf.py) must stay the same (same shared test as the amounts in steps).
- Copy and paste: a section (its ••• menu) or chosen steps (Copy steps) go to the app's own clipboard (localStorage, one section and one set of steps) and can be pasted into any recipe in the editor (the button under the sections adds at the end, a section's ••• menu pastes right below it); the text also goes to the phone's clipboard.
- The name of an alternative is a boxed field ("Name on the switch"), so it does not read as a heading.
- Copy from another recipe: from the editor, pick a recipe, tick sections and steps; a copy, not a link, optionally scaled to this recipe's servings.
- Versions (`recipe["versions"]`, never sent to the app; it gets `restore`: "original" | "mine" | null): the first edit keeps the original; "Read recipe again" and the developer view's apply on an edited recipe keep "mine". Step tips move to the matching new step, else to My tips. ••• restores either one.
- Content edits need status `ready` and a matching `base_updated` (else 409). Ticks are keyed by the line's or step's content, not its position.
- A step's `clip` stays with it when it is edited or moved, and is dropped when it is copied into another recipe (`edit.own_clips` also refuses any clip the recipe doesn't already have).
- In the editor, don't hide or show anything on blur: the button under the finger moves before the tap lands (that is why the "Shows as" line stays until another line is focused).
