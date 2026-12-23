# Local mode: what it was, why it went, what it taught

Written in December 2026, when "lean" extraction mode was removed from the app. Read this before
building anything that reads recipes without the AI, or with a small local model.

## What it was

A second way of reading a recipe, next to Classic, for small local models (Ollama):

- `preprocess.py` cut captions, transcripts and web text down to the recipe. It stripped emoji,
  hashtags, links, @mentions and "follow me / link in bio / use code" lines (English and Dutch),
  then kept only the ingredient and step sections, found by their headings.
- A short prompt (`LEAN_PROMPT`) asked the AI for raw ingredient lines and step text only, without
  converting or calculating.
- `parser.py` did the amounts, units, metric conversion and timers (`ai.lean_to_full`).
- A web page with complete JSON-LD skipped the AI for ingredients and steps. A tiny prompt
  (`TAGS_PROMPT`) only picked tags and wrote a description if the page had none.
- The option `extraction_mode` (Settings → Extraction) and a Classic / Lean picker in the
  developer view's "Re-run AI only".

The last version is in git at commit `0cdd821`. To look at it:
`git show 0cdd821:custom_components/recipes/preprocess.py`, or `git checkout 0cdd821 -- <file>`.

## Why it was removed

- Bart keeps the AI (OpenAI through an AI Task) and used Classic only.
- Every change to the pipeline had to work in both modes, and lean lagged behind:
  - it read the JSON-LD without the page text next to it;
  - it had no source check;
  - its JSON-LD shortcut copied Allerhande's sentence-per-step instructions without the partial
    amounts ("de olie" instead of "2 el olie");
  - it wrote no `uses` links and no "Get ready first" list.
- The experiments below showed that local-only reading is worse than the AI on real posts. The
  part that is better than the AI (reading amounts deterministically) now runs **next to** the
  AI, so nothing Bart uses was lost.

## What stays, and why

| Kept | Used by |
|---|---|
| `parser.py` (amounts, units, metric, °F → °C, timers) | the editor (typed lines), the source check (`faithful.py`), the second reading of the AI's amounts (`amounts.py`) |
| `sources.jsonld_to_data` | `faithful.reference`: what the page says, to hold the AI's reading against |
| `amounts.py` | after every AI reading, puts clear conversion slips right and logs where parser and AI differ (`recipes.amount_log`) |
| `debuglog.py` reading `prepared` / `mode` | older `debug.json` files from lean runs still open in the developer view |

## What the experiments taught

Two overnight experiments on 23 December 2026 compared local readers with OpenAI (Classic). They
are on the local branches `local-extraction-experiment` and
`claude/local-extraction-experiment-f5a9b7`, which are not pushed. Read `REPORT.md` in
`dev/experiments/local-extraction/` on either branch. Their test data is in git-ignored
`private/` folders in those worktrees, never committed.

1. **Test sets we write ourselves are too clean.** On hand-made test lines the local reader made
   0% silent errors. On Bart's real Instagram and TikTok captions it handled only 5 of 11 posts
   and missed 17 ingredients in those. Real captions:
   - glue headings onto lines ("30 minutenIngrediënten:", "1½ tl suikerOm te serveren:");
   - run whole lists inline;
   - use section titles ("Tahini miso saus") that look like ingredients.

   **Measure on real `debug.json` files before deciding anything.**
2. **OpenAI's real mistakes are conversions, not reading.** On 13 real imports (220 items) OpenAI
   found every ingredient and made about 10 mistakes, almost all in the number shown:
   - "1 tl" shown as 5 tsp (the ml figure next to a tsp unit);
   - ⅛ tl as ¼;
   - ½ tl as 5 g;
   - "2 stengels" (stalks) as 2 bunches;
   - a dropped pinch.

   The parser gets these right deterministically, so the fix is the AI picking the lines and the
   parser re-reading the amount from the AI's copy of the source line. That is what `amounts.py`
   does (commit `0630325`): on the same 13 recipes it removed all 8 wrong conversions.
3. **Don't build a local caption reader into the app.** It would save few AI calls and lose
   ingredients. Speech, photos and PDFs need the AI anyway.
4. **JSON-LD alone is not the recipe.**
   - Allerhande splits steps per sentence, drops partial amounts and gives only a total time.
   - WPRM sites (RecipeTin Eats) drop the ingredient group headings and the notes.
   - Lean's shortcut lost "⅔ of the thyme" and every group heading. Read the page text next to
     the JSON-LD (Classic does this now).
5. **`ingredient-parser-nlp`** (an English CRF parser) is no help: 23% wrong on Dutch ("2 el
   olijfolie" read as the name "el olijfolie"), and no errors caught as a second opinion in English.
6. **Translation can hurt.** Translated, "kruidnagels" became "cloves", which reads as garlic.
   Hence the language option `source` (keep the recipe's own language), Bart's default.
7. **Speed is not the argument.** The parser reads a line in about 0.04 ms and a page in a few ms,
   against seconds for an AI call. But the AI call happens once per recipe, in the background.

## If local reading comes back

Start from the recommendation in the reports, not from lean mode:

- Keep the AI as the reader of the whole recipe: steps as cooking stages, tips, `uses`, the Get
  ready list, tags, translation, speech, photos and PDFs.
- Put local rules where they check or correct the AI:
  - in `parser.py` and `amounts.py`;
  - as a stronger reference for the source check, also for captions with a clear ingredient list.
- A small local LLM was never tested; the experiments only tried code.
- `git show 0cdd821:custom_components/recipes/preprocess.py` has the noise rules (emoji,
  hashtags, promo lines in English and Dutch, section headings), if material ever has to be cut
  down to save tokens.
