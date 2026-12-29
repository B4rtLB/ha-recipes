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
