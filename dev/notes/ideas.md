# Ideas for later

Bart wants these, but not now. Don't start on one until Bart asks. Remove an idea when it is built, and put its rules in the notes file it belongs to.

## Read recipes with Google's AI (noted Dec 2026)

**Wish:** switch the AI from OpenAI to a Google API, so that reading recipes costs nothing extra.

**What is there:** the integration uses whichever AI Task entity is chosen in Settings, so this may need no code: add Home Assistant's Google integration and pick its AI Task.

**Find out first:**
- Is it really free? A Google AI subscription is for Google's own apps; the API may be billed separately, or have a free tier with limits and other privacy terms. Look up the current rules.
- Does it read as well? Compare with the current readings of the same recipes: amounts, `source_line`, `uses`, and the `said` quotes that the step times need.
- Its limits: length of an answer (see "Short answers" in `reading.md`), requests per minute, photos and PDFs, and the two questions for Albert Heijn.
- Speech-to-text is a separate choice and can stay as it is.

## Merge two recipes into one, more easily (noted Dec 2026)

**Wish:** Bart merged two recipes of the same dish: one had the detailed description, the other the video. That should be easier, perhaps already when importing.

**What is there:** "Copy from another recipe" in the editor copies sections and steps, not the video. A step's `clip` is dropped on purpose, because it belongs to the other recipe's video.

**Directions, nothing chosen:**
- "Add to an existing recipe" when sharing a link or in the app: the new source (video or text) joins the recipe that is already there, and the AI reads both together.
- "Merge with…" on a recipe: choose the other one, and which text, video and photos to keep.

**To decide with Bart:** which source wins when amounts differ; what happens to the second recipe, and to its rating, tips, cooked log and collections; how to undo it. When the video comes along, the step times have to be made again from its transcript.

## See which functions are used, to simplify the app (noted Dec 2026)

**Wish:** the app has a lot of functions by now. Keep track of what Bart does in it, so that unused functions can go, the most used ones get better, and the app becomes as intuitive as possible.

**What is there:** nothing counts use. Some traces are stored already: cooked dates, ratings, collections, This week, saved Albert Heijn matches.

**Direction, nothing chosen:** count per function (a button, gesture or screen) how often and when it was last used, kept in Home Assistant, with an overview in the developer view. Counts per day are enough to decide; no search texts or typed text. Nothing leaves Home Assistant.

**To decide with Bart:** only Bart's own use or the whole household; per device or together (the kitchen screen is used differently from the phone); how long to measure (some functions are rare but wanted, such as restoring a version or Share as PDF).

**Good to know:** it only learns from the day it is live, so building the counting early helps, also to see whether merging recipes gets used. Counts show what is used, not why something isn't: it may be hard to find. Bart decides what goes; nothing is hidden or removed automatically.
