"""Turn raw source material into a structured recipe using a HA AI Task entity."""

from __future__ import annotations

import json
import logging
import mimetypes
from pathlib import Path
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from . import amounts, edit, parser
from .const import LANGUAGE_SOURCE, LANGUAGES, TAG_GROUPS

_LOGGER = logging.getLogger(__name__)

PROMPT = """You receive source material for ONE recipe: a social media caption, a speech \
transcript, schema.org JSON-LD, web page text, OCR text, a photo or a PDF. Return the recipe \
as a single JSON object. JSON only: no markdown, no code fences, no comments.

CRITICAL RULES
- Use only the source. Never add or invent ingredients or steps. Caption and transcript \
together: amounts in the caption win, the transcript fills the gaps. "RECIPE TEXT" is the \
user's own note: it wins on amounts, the caption fills in missing steps.
- JSON-LD and WEB PAGE TEXT of the same page: the JSON-LD's ingredient list is the list. Its \
steps can be cut into single sentences with the amounts left out ("add the stock" where the page \
says "add 100 ml of the stock"); the page text wins on amounts in steps, times and tips.
- The ingredient list: every ingredient of the source with its amount, none dropped, merged or \
changed. An ingredient that only the steps mention may be added (amount from the steps, else null).
- {language_rule}
- Metric only: convert cups, oz, lb, fl oz, inches and °F to g, kg, ml, l, cm and °C. Cups \
of flour, sugar, rice and similar dry goods become grams when you are confident, otherwise ml. \
Keep tsp and tbsp as they are (Dutch "tl" = tsp, \
"el" = tbsp): they are not converted. In step text write converted temperatures as "200 °C (400 °F)".
- "original": only for an ingredient you converted: its amount and unit exactly as the source \
wrote them ("7 oz", "1 1/2 cups"), nothing else. Otherwise null. The app can switch between \
metric and these original amounts.
- "source_line": the ingredient's own line exactly as the source writes it, with its amount, \
unit and name, never converted, translated or completed ("1 1/2 cups flour", "2 stengels \
bosui", "Handje basilicum"). Copy only that ingredient's part when one line names several. \
null for an ingredient that only the steps mention. The app reads the amounts in these lines \
again to check yours.
- "qty" is a number (1/2 -> 0.5); "qty_max" only for ranges ("2-3 cloves" -> qty 2, qty_max \
3); null when there is no amount. An amount in words is a number with that unit ("a handful \
of mint" -> qty 1, unit "handful"; "een snuf zout" -> qty 1, unit "pinch"). "unit" is short and lowercase (g, kg, ml, l, tsp, tbsp, \
clove, pinch, can, bunch, slice...) or null for countable items ("2 eggs" -> qty 2, unit null). \
These unit words stay as they are in every language (Dutch "el" = tbsp, "tl" = tsp, "teen \
knoflook" = clove). "clove" is only for garlic: whole spices such as kruidnagels are counted, unit null.
- "name" is only the thing you buy ("spring onion"). Preparation, "optional", "to serve" and \
swaps the source offers ("or tofu") go in "note".
- Groups: one group per component of the dish (sauce, salad, marinade, topping), following the \
source's own headings or a clear split in the source. Short names ("Salad", "Peanut sauce"), \
because a whole group can be copied into another recipe. A dish without components is one \
group with "name": null. An ingredient used in two components is listed in both.
- Steps: one step per STAGE of cooking, never one per sentence or line of the source. A stage \
is what you do in one go: preparing one thing (dry, crumble and season it), everything that \
happens in one pan or appliance until you leave it, assembling and serving. Cutting and \
grating belong to the step that uses the result, unless it must happen earlier. Start a new \
step when the pan, bowl or appliance changes, or after a wait during which you do something \
else; preheating is its own step. A step is 1-3 sentences. Most home recipes fit in 5-9 \
steps; use more only when there are really more stages. Keep the source's order, details and amounts. Every time and temperature of the source stays \
in the step text, also when the step gets a timer ("simmer 35 min" keeps "35 min"). Don't \
repeat the ingredient list inside steps.
- "tip": anything in the source that helps with that one step but is not an action everyone \
takes: advice ("don't crowd the pan"), an optional extra ("add pickled greens here if you \
have them": it goes in the tip, not in the step text), how to tell it is ready, "serve at once". One short sentence, else null. Never \
make such a remark a step of its own. Advice about the whole dish (storing, serving \
suggestions, variations) goes in "source_notes". Never write tips of your own and never put a \
tip in both places.
- "uses": the app shows the amount behind an ingredient named in a step, taken from the \
ingredient list and scaled with the servings. So don't write ingredient amounts in the step \
text. For every ingredient that a step adds with its WHOLE listed amount, give "as" (the words \
in that step's text, copied exactly), "group" (the group's name, or null) and "name" (exactly \
the ingredient's "name"). Leave it out when the step uses only part of it, when the same \
ingredient is divided over several steps or over bowls, plates or portions, or when unsure. Only when a step uses part, write \
that part in the text ("add 1 tbsp of the oil").
- "prep": what can be done before step 1 so nothing has to wait while cooking: cutting and \
grating, mixing a sauce or marinade, marinating, soaking, taking something out of the fridge, \
preheating. One short line per job, in the order to do them (long waits first). Only jobs that \
follow from the ingredient notes and the steps; never invent one. The steps stay complete, so \
repeating something here is fine. Give "uses" for these lines the same way as for steps. An \
empty list when there is nothing to prepare.
- Alternatives: only when the source gives two ways to do the SAME thing (oven or air fryer, \
stove or slow cooker). The part that differs gets its own step: shared preparation goes in the \
step before it. Write each way as ONE complete step with its own temperature, time and timer, \
directly after each other. A short remark such as "can also be done in the oven at 200 °C" is \
such a second way; it takes the same time as the first unless the source says otherwise. EVERY way has a "label" of 1-2 words, also the first ("Air fryer", \
"Oven"); the second (and third) also has "alt": true. The app shows them as a switch. All \
other steps: "alt": false, "label": null.
- Timers: for every explicit waiting or cooking time in a step (bake 25 min, simmer 10-15 \
minutes, marinate overnight = 8 h) add a timer in seconds (range: lower bound) with a 1-3 \
word label ("Simmer sauce"). None for vague times ("until golden").
- Times and servings: use the source. Prep is the work, cook the time on the stove or in the \
oven, total everything including waiting ("20 min prep, 45 min in the oven, 1 h resting" = \
prep 20, cook 45, total 125; JSON-LD totalTime is the total). Estimate only what the source \
doesn't give, from cues (oven time, pan size, "serves 4"), and then set "estimated": true. \
Estimates never justify inventing ingredients or steps.
- Title: the real dish name, no emoji, hashtags or clickbait. Description: one short \
sentence about the dish, or null.
- Tags: AT MOST ONE per group, exactly as written, skip a group when nothing clearly fits:
{tags}
  Quick = ready in 30 minutes or less. MealPrep = keeps and reheats well. Starter = a first \
course or appetizer (voorgerecht). Protein: always tag the main meat or fish (bacon, ham and \
chorizo are Pork); Vegetarian only when there is no meat or fish at all. Cuisine is where the \
dish comes from, not the language or country of the website.

OUTPUT SHAPE
{{
  "recipe_found": true,
  "title": "string",
  "description": "string or null",
  "servings": number or null,
  "servings_text": "string or null (e.g. '12 cookies')",
  "prep_min": number or null,
  "cook_min": number or null,
  "total_min": number or null,
  "estimated": false,
  "ingredient_groups": [
    {{"name": null, "items": [
      {{"qty": 200, "qty_max": null, "unit": "g", "name": "chicken thigh", "note": "boneless, diced", "original": "7 oz", "source_line": "7 oz boneless chicken thigh, diced"}}
    ]}}
  ],
  "steps": [
    {{"text": "Add the chicken and simmer.", "timers": [{{"seconds": 600, "label": "Simmer"}}], "tip": null, "alt": false, "label": null, "uses": [{{"as": "chicken", "group": null, "name": "chicken thigh"}}]}}
  ],
  "prep": [{{"text": "Dice the chicken.", "uses": [{{"as": "chicken", "group": null, "name": "chicken thigh"}}]}}],
  "tags": ["<tag from the list>"],
  "source_notes": "string or null (general tips and variations from the source worth keeping)"
}}

If the source contains no recipe at all, return {{"recipe_found": false, "title": "short \
description of what the source is"}}.

SOURCE MATERIAL
{source}"""


def language_rule(language: str) -> str:
    """The prompt line about the language of the text."""
    if language == LANGUAGE_SOURCE:
        return (
            "Write all text in the language the recipe is written in; never translate. Keep the source's own "
            "words for the title, ingredient names and steps (a Dutch recipe stays Dutch). Natural and concise."
        )
    name = LANGUAGES.get(language, language)
    return f"Write all text in {name}; translate if the source is in another language. Natural and concise."


def language_name(language: str) -> str:
    """For the short prompts: the language to write in."""
    return "the language of the recipe" if language == LANGUAGE_SOURCE else LANGUAGES.get(language, language)


def build_prompt(source: str, language: str, extra: str | None = None) -> str:
    """Build the extraction prompt. ``extra`` is an optional instruction for an experiment."""
    tags = "\n".join(f"  {group}: {' '.join(values)}" for group, values in TAG_GROUPS.items())
    prompt = PROMPT.format(language_rule=language_rule(language), tags=tags, source=source)
    if extra and extra.strip():
        prompt += (
            "\n\nEXTRA INSTRUCTION (it overrides the rules above where they conflict, "
            "but never invent ingredients or steps):\n" + extra.strip()
        )
    return prompt


LEAN_PROMPT = """Extract ONE recipe from the source below. Answer with a single JSON object and nothing else.

RULES
- Use only what the source says. Never invent ingredients or steps.
- Several parts (caption, transcript, note): combine them. Amounts in the caption win.
- "title" and "description" and every step: write in {language}. The title is the dish name only, no emoji.
- "ingredient_groups": copy every ingredient line exactly as written, with its amount and unit \
(like "1 cup flour" or "200 g chicken thigh, diced"). Do NOT convert units and do NOT calculate. \
You may translate the words to {language}. Use one group with "name": null unless the source has groups.
- "steps": one string per instruction, in order, with all details. Keep temperatures and times as written.
- "tags": at most one tag per group, exactly as written, skip a group when unsure:
{tags}
  Quick = ready in 30 minutes or less. Protein: tag the main meat or fish (bacon and ham are Pork).
- Times and servings: use the source. If they are missing you may estimate prep/cook/total \
minutes and servings from cues (oven time, pan size, "serves 4") and then set "estimated": true. \
Never invent ingredients or steps.

JSON SHAPE
{{"recipe_found": true, "title": "...", "description": "one short sentence or null", "servings": 4, \
"servings_text": null, "prep_min": null, "cook_min": null, "total_min": null, "estimated": false, \
"ingredient_groups": [{{"name": null, "items": ["200 g chicken thigh, diced", "1 tsp salt"]}}], \
"steps": ["Fry the chicken for 5 minutes.", "Add the sauce."], "tags": ["<tag from the list>"], "source_notes": null}}

No recipe in the source: {{"recipe_found": false, "title": "what the source is"}}

SOURCE MATERIAL
{source}"""

TAGS_PROMPT = """A recipe is already parsed. Only choose tags and, when missing, write a description. \
Answer with a single JSON object and nothing else.

TITLE: {title}
INGREDIENTS: {ingredients}
CATEGORY / CUISINE / KEYWORDS: {hints}
TOTAL TIME: {minutes}
DESCRIPTION: {description}

Tags: at most one per group, exactly as written, skip a group when unsure:
{tags}
  Quick = ready in 30 minutes or less. Protein: tag the main meat or fish (bacon and ham are Pork).
Description: one short sentence in {language}, or keep the one above when it is fine.

{{"tags": ["<tag from the list>"], "description": "..."}}"""


def _tag_lines() -> str:
    return "\n".join(f"  {group}: {' '.join(values)}" for group, values in TAG_GROUPS.items())


def _with_extra(prompt: str, extra: str | None) -> str:
    if extra and extra.strip():
        prompt += (
            "\n\nEXTRA INSTRUCTION (it overrides the rules above where they conflict, "
            "but never invent ingredients or steps):\n" + extra.strip()
        )
    return prompt


def build_lean_prompt(source: str, language: str, extra: str | None = None) -> str:
    """The short prompt for small models: raw ingredient strings and step text only."""
    return _with_extra(
        LEAN_PROMPT.format(language=language_name(language), tags=_tag_lines(), source=source), extra
    )


def build_tags_prompt(data: dict[str, Any], language: str, extra: str | None = None) -> str:
    """Tiny prompt for the JSON-LD shortcut: only tags and a description are left to the AI."""
    names = [
        parser.parse_ingredient(item)["name"] if isinstance(item, str) else str(item.get("name", ""))
        for group in data.get("ingredient_groups") or []
        for item in group.get("items") or []
    ]
    return _with_extra(
        TAGS_PROMPT.format(
            title=data.get("title") or "",
            ingredients=", ".join(n for n in names if n)[:1500],
            hints=data.get("_hints") or "-",
            minutes=data.get("total_min") or data.get("cook_min") or "unknown",
            description=data.get("description") or "(none)",
            language=language_name(language),
            tags=_tag_lines(),
        ),
        extra,
    )


def lean_to_full(data: dict[str, Any]) -> dict[str, Any]:
    """Turn the lean AI output (raw strings) into the full shape that ``normalize`` reads.

    Ingredient strings go through the parser, step text gets °F/inches converted and
    timers from the durations in it. Dict items (a model that ignored the lean shape) pass.
    """
    out = dict(data)
    groups: list[dict[str, Any]] = []
    raw_groups = data.get("ingredient_groups")
    if not raw_groups and data.get("ingredients"):
        raw_groups = [{"name": None, "items": data["ingredients"]}]
    for group in raw_groups or []:
        if isinstance(group, str):
            group = {"name": None, "items": [group]}
        if not isinstance(group, dict):
            continue
        current: dict[str, Any] = {"name": group.get("name") or None, "items": []}
        groups.append(current)
        for item in group.get("items") or []:
            if isinstance(item, str):
                text = item.strip()
                # A small model sometimes puts a heading in the list: "For the sauce:"
                if text.endswith(":") and not text[:1].isdigit():
                    current = {"name": text.rstrip(": ").strip() or None, "items": []}
                    groups.append(current)
                    continue
                if text:
                    current["items"].append(parser.parse_ingredient(text))
            elif isinstance(item, dict):
                if item.get("qty") is None and item.get("unit") is None and re.match(r"\s*[\d½¼¾⅓⅔]", str(item.get("name") or "")):
                    parsed = parser.parse_ingredient(str(item["name"]))
                    parsed["note"] = parsed["note"] or item.get("note")
                    current["items"].append(parsed)
                else:
                    current["items"].append(item)
    out["ingredient_groups"] = [g for g in groups if g["items"]]

    steps = []
    for step in data.get("steps") or []:
        if isinstance(step, str):
            step = {"text": step}
        if not isinstance(step, dict) or not step.get("text"):
            continue
        text = parser.convert_text(str(step["text"]).strip())
        timers = [t for t in step.get("timers") or [] if isinstance(t, dict) and t.get("seconds")]
        extra = {key: step[key] for key in ("tip", "alt", "label") if step.get(key)}
        steps.append({"text": text, "timers": timers or parser.find_timers(text), **extra})
    out["steps"] = steps
    return out


def default_ai_task_entity(hass: HomeAssistant) -> str | None:
    """Return the preferred AI task entity, or the first one available."""
    try:
        from homeassistant.components.ai_task.const import DATA_PREFERENCES  # noqa: PLC0415

        prefs = hass.data.get(DATA_PREFERENCES)
        if prefs is not None and prefs.gen_data_entity_id:
            return prefs.gen_data_entity_id
    except ImportError:
        pass
    ids = hass.states.async_entity_ids("ai_task")
    return ids[0] if ids else None


async def run_ai_task(
    hass: HomeAssistant,
    entity_id: str,
    instructions: str,
    attachments: list[Path] | None = None,
) -> str:
    """Run an AI task, optionally with local file attachments, return text."""
    from homeassistant.components import ai_task, conversation  # noqa: PLC0415

    if not attachments:
        result = await ai_task.async_generate_data(
            hass, task_name="recipe extraction", entity_id=entity_id, instructions=instructions
        )
        return result.data if isinstance(result.data, str) else json.dumps(result.data)

    from homeassistant.components.ai_task.const import DATA_COMPONENT  # noqa: PLC0415
    from homeassistant.components.ai_task.task import GenDataTask  # noqa: PLC0415
    from homeassistant.helpers.chat_session import async_get_chat_session  # noqa: PLC0415

    entity = hass.data[DATA_COMPONENT].get_entity(entity_id)
    if entity is None:
        raise HomeAssistantError(f"AI Task entity {entity_id} not found")
    files = []
    for path in attachments:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        files.append(
            conversation.Attachment(
                media_content_id=f"media-source://recipes/{path.parent.name}/{path.name}",
                mime_type=mime,
                path=path,
            )
        )
    with async_get_chat_session(hass) as session:
        result = await entity.internal_async_generate_data(
            session,
            GenDataTask(name="recipe extraction", instructions=instructions, attachments=files),
            None,
        )
    return result.data if isinstance(result.data, str) else json.dumps(result.data)


def parse_json(text: str) -> dict[str, Any]:
    """Parse the model output, tolerating code fences and chatter."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Model did not return a JSON object")
    return data


def find_durations(text: str) -> list[int]:
    """Find durations (seconds) mentioned in a step; fallback when the AI gives none."""
    return parser.find_durations(text)


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


# The AI sometimes forgets the Protein tag; these words in the title or an ingredient
# name settle it then. Stock, broth and sauces don't count ("chicken stock", "fish sauce").
_PROTEIN_WORDS = {
    "Chicken": r"chicken|kip\w*",
    "Beef": r"beef|steak|brisket|rund\w*|biefstuk",
    "Pork": r"pork|bacon|ham|pancetta|chorizo|prosciutto|guanciale|lardons?|spek\w*|varkens\w*",
    "Fish": r"fish|salmon|tuna|cod|trout|haddock|vis|zalm|tonijn|kabeljauw",
    "Seafood": r"shrimps?|prawns?|mussels?|squid|crab|lobster|scallops?|clams?|garnalen|mosselen",
}
_PROTEIN_RE = {tag: re.compile(rf"\b(?:{words})\b", re.IGNORECASE) for tag, words in _PROTEIN_WORDS.items()}
_VEGAN = re.compile(r"\b(?:vegan|plant[- ]based|meat[- ]?free|meatless)\b", re.IGNORECASE)
_NOT_THE_PROTEIN = re.compile(r"stock|broth|bouillon|sauce|saus|seasoning|flavou?r", re.IGNORECASE)


def guess_protein(title: str, ingredient_names: list[str]) -> str | None:
    """Protein tag from the title, else from the first ingredient that names one."""
    for text in [title, *ingredient_names]:
        if not text or _NOT_THE_PROTEIN.search(text):
            continue
        for tag, pattern in _PROTEIN_RE.items():
            if pattern.search(text):
                return tag
    return None


def normalize(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and clean the model output into our recipe fields."""
    allowed = {t for values in TAG_GROUPS.values() for t in values}
    groups = []
    for group in data.get("ingredient_groups") or []:
        if not isinstance(group, dict):
            continue
        items = []
        for item in group.get("items") or []:
            if isinstance(item, str):
                items.append({"qty": None, "qty_max": None, "unit": None, "name": item, "note": None, "original": None})
                continue
            if not isinstance(item, dict) or not item.get("name"):
                continue
            cleaned_item = {
                "qty": _num(item.get("qty")) or None,  # 0 is not an amount
                "qty_max": _num(item.get("qty_max")),
                "unit": (item.get("unit") or None),
                "name": str(item["name"]).strip(),
                "note": item.get("note") or None,
                "original": item.get("original") or None,
            }
            if isinstance(line := item.get("source_line"), str) and line.strip():
                cleaned_item["source_line"] = line  # for amounts.check, which takes it off again
            items.append(cleaned_item)
        if items:
            groups.append({"name": group.get("name") or None, "items": items})
    # The parser reads every source line again: clear conversion slips are put right.
    amount_log = amounts.check(groups)

    steps = []
    for step in data.get("steps") or []:
        if isinstance(step, str):
            step = {"text": step}
        if not isinstance(step, dict) or not step.get("text"):
            continue
        text = str(step["text"]).strip()
        timers = []
        for timer in step.get("timers") or []:
            if isinstance(timer, dict) and (sec := _num(timer.get("seconds"))) and sec > 0:
                timers.append({"seconds": int(sec), "label": timer.get("label") or None})
        if not timers:
            timers = parser.find_timers(text, 2)
        cleaned: dict[str, Any] = {"text": text, "timers": timers}
        # The same limits as a hand edit (edit.clean_steps), so a read recipe can be saved again.
        for key, limit in (("tip", 1000), ("label", 40)):
            value = step.get(key)
            if isinstance(value, str) and (value := value.strip()) and value.lower() not in ("null", "none"):
                cleaned[key] = value[:limit]
        if step.get("alt") is True and steps:
            cleaned["alt"] = True
        if uses := edit.clean_uses(step.get("uses")):
            cleaned["uses"] = uses
        steps.append(cleaned)

    # A name only means something on a switch between two ways.
    for index, step in enumerate(steps):
        following = steps[index + 1] if index + 1 < len(steps) else {}
        if not step.get("alt") and not following.get("alt"):
            step.pop("label", None)

    jobs = []
    for job in data.get("prep") or []:
        if isinstance(job, str):
            job = {"text": job}
        if not isinstance(job, dict) or not isinstance(job.get("text"), str) or not job["text"].strip():
            continue
        line: dict[str, Any] = {"text": job["text"].strip()[:500]}
        if uses := edit.clean_uses(job.get("uses")):
            line["uses"] = uses
        jobs.append(line)

    tags = []
    for tag in data.get("tags") or []:
        tag = str(tag).lstrip("#").strip()
        if tag in allowed and tag not in tags:
            tags.append(tag)

    names = [item["name"] for group in groups for item in group["items"]]
    if _VEGAN.search(f"{data.get('title') or ''} {data.get('description') or ''}"):
        # "vegan chicken" is not chicken: the meat and fish tags are wrong whatever the model said
        tags = [t for t in tags if t not in TAG_GROUPS["Protein"] or t == "Vegetarian"]
        if "Vegetarian" not in tags:
            tags.append("Vegetarian")
    elif not any(tag in TAG_GROUPS["Protein"] for tag in tags):
        if protein := guess_protein(str(data.get("title") or ""), names):
            order = [t for values in TAG_GROUPS.values() for t in values]
            tags = sorted([*tags, protein], key=order.index)

    def minutes(key: str) -> int | None:
        value = _num(data.get(key))
        return int(round(value)) if value and value > 0 else None

    prep, cook, total = minutes("prep_min"), minutes("cook_min"), minutes("total_min")
    if total is None and (prep or cook):
        total = (prep or 0) + (cook or 0)

    # Keep the "Quick" tag honest (<= 30 minutes in total).
    if total and total > 30 and "Quick" in tags:
        tags.remove("Quick")

    servings = _num(data.get("servings"))
    return {
        "title": (data.get("title") or "Untitled recipe").strip(),
        "description": data.get("description") or None,
        "servings": servings if servings and servings > 0 else None,
        "servings_text": data.get("servings_text") or None,
        "prep_min": prep,
        "cook_min": cook,
        "total_min": total,
        "estimated": bool(data.get("estimated")),
        "ingredient_groups": groups,
        "steps": steps,
        "prep": jobs[:30],
        "tags": tags,
        "source_notes": data.get("source_notes") or None,
        "amount_check": amounts.flags(amount_log),  # "Check this"
        "amount_log": amount_log,  # not stored on the recipe: the pipeline takes it to the log
    }


def guess_language(text: str) -> str:
    """Rough language guess for speech-to-text (en/nl/de/fr/es/it)."""
    words = re.findall(r"[a-zà-ÿ]+", (text or "").lower())
    if not words:
        return "en"
    markers = {
        "nl": {"de", "het", "een", "en", "met", "voor", "van", "je", "ik", "dit", "is", "recept", "lekker", "niet"},
        "de": {"der", "die", "das", "und", "mit", "für", "ich", "ein", "rezept", "nicht"},
        "fr": {"le", "la", "les", "et", "avec", "pour", "une", "recette", "pas"},
        "es": {"el", "la", "los", "y", "con", "para", "una", "receta", "que"},
        "it": {"il", "la", "e", "con", "per", "una", "ricetta", "che", "di"},
        "en": {"the", "and", "with", "for", "this", "you", "recipe", "to", "of", "is"},
    }
    scores = {lang: sum(w in m for w in words) for lang, m in markers.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] >= 2 else "en"
