"""What a "Check this" problem could be instead. Pure Python (tested in dev/test_parser.py).

For the guided fixing in the app. ``fixes`` turns the open problems (check.to_fix) into what the
sheet shows, one after the other:

    {"id", "keys", "kind", "why", "what", "info", "fields": [...], "suggest": [...], "estimate": bool}

A suggestion is {"say", "why", "from", "do"}. ``from`` is "source" (found in the saved text of
the post or page, with the words quoted), "recipe" (worked out from the recipe itself) or
"estimate" (the AI's guess, only when asked). ``do`` is what the app changes when it is tapped:

    {"line", "group", "item"}         the ingredient becomes this typed line
    {"add", "group"}                  a new ingredient line
    {"step", "find", "put"}           these words in the step become those
    {"step", "timers": "auto"}        its timers come from its text again
    {"step", "remove": true}          the step goes
    {"newstep"}                       a new last step
    {"servings"} / {"total_min"}      the number

Nothing here changes a recipe: the app shows it and Bart accepts it, types his own, or not.
Amounts are read by the parser; the AI's answer (``estimates``) is only used after checking it.
"""

from __future__ import annotations

import json
import re
from typing import Any

from . import check, crosscheck, faithful, method, parser

MAX_SOURCE = 20000  # longer is a whole web page in an old record: not readable text

# ------------------------------------------------------------------ the saved source


def sources_of(debug: dict[str, Any] | None) -> list[tuple[str, str]]:
    """The readable texts of the last reading: (what to call it, the text)."""
    out = []
    for key, name in (("input_text", "Your text"), ("caption", "The post"), ("transcript", "The video"),
                      ("page_text", "The page"), ("web_text", "The page")):
        text = (debug or {}).get(key)
        if isinstance(text, str) and text.strip() and len(text) <= MAX_SOURCE and not text.lstrip().startswith("<"):
            out.append((name, parser.plain_fractions(text)))
    return out


_WORDS = "|".join(sorted((w for w in parser._WORD_NUMBERS), key=len, reverse=True))  # noqa: SLF001
_UNITS = "|".join(sorted(map(re.escape, faithful._UNIT_ALIASES), key=len, reverse=True))  # noqa: SLF001
_NUMBER = parser._NUM  # noqa: SLF001
# "2 tbsp", "1 1/2 cups", "2-3 cloves", "3" (then the name), "two cans" (a word only counts with a unit)
_BEFORE = re.compile(
    # pasted text glues lines together ("sliced1 1/2 cups"), so a letter may come before a number; a number may not
    rf"(?P<said>(?<![\d.,/½¼¾⅓⅔⅛-])(?<!\d\s){_NUMBER}(?:\s*[-–]\s*{_NUMBER})?(?:\s*(?:{_UNITS})(?![\wà-ÿ'’]))?|(?<!\w)(?:{_WORDS})\s+(?:{_UNITS})(?![\wà-ÿ'’]))\.?\s*(?:of|van)?\s*",
    re.IGNORECASE,
)
_AFTER = re.compile(
    rf"^\s*(?:[-–:=(]\s*)+(?P<said>{_NUMBER}(?:\s*[-–]\s*{_NUMBER})?(?:\s*(?:{_UNITS})(?![\wà-ÿ]))?)(?![\w%°/])", re.IGNORECASE)
# After the name: it was about something made of it ("butter beans", "coconut milk").
_MORE = {
    "beans", "bean", "milk", "paste", "powder", "sauce", "oil", "bread", "juice", "seeds", "seed", "leaves", "stock", "broth", "vinegar",
    "cheese", "flour", "sugar", "cream", "noodles", "mix", "bonen", "melk", "pasta", "poeder", "saus", "olie", "sap", "azijn", "room", "meel",
}
_TIME = re.compile(r"^(?:min|minut|sec|hour|hr|uur|uren|times|x\b|°|%|people|person|serv|porti)", re.IGNORECASE)


def _quote(text: str, start: int, end: int) -> str:
    """The words around a find, whole words, on one line."""
    a, b = max(0, start - 12), min(len(text), end + 18)
    while a > 0 and not text[a - 1].isspace():
        a -= 1
    while b < len(text) and not text[b].isspace():
        b += 1
    part = text[a:b]
    if "\n" in part:  # only the line it is on
        head, tail = text[a:start].rsplit("\n", 1)[-1], text[end:b].split("\n", 1)[0]
        part = head + text[start:end] + tail
    return " ".join(part.split()).strip(" ,;•*-–·")


def _about(recipe: dict[str, Any], after: str, group: int, index: int) -> int:
    """How many of the words after an amount name this ingredient, and no other one (0: not about it)."""
    after = re.split(r"[.,;:()\n•*]|\d|\b(?:and|en|with|met|to|into|plus|for|until)\b", after, maxsplit=1)[0]
    words = after.split()[:6]
    for count in range(min(4, len(words)), 0, -1):
        said = " ".join(words[:count])
        owners = crosscheck._amount_owner(recipe, said)  # noqa: SLF001
        exact = [o for o in owners if (o[2].get("name") or "").lower() == said.lower()]
        if [o[:2] for o in exact or owners] == [(group, index)]:  # "black pepper" is not the "pepper" of another section
            following = words[count].lower().strip("’'") if len(words) > count else ""
            return 0 if following in _MORE else count
    return 0


def find_amounts(recipe: dict[str, Any], group: int, index: int, texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """The amounts the source gives for one ingredient: {"said", "quote", "where"}, without doubles."""
    item = recipe["ingredient_groups"][group]["items"][index]
    out: list[dict[str, Any]] = []

    def found(said: str, where: str, quote: str) -> None:
        said = " ".join(said.split())
        if said.lower() not in [o["said"].lower() for o in out]:
            out.append({"said": said, "where": where, "quote": quote})

    # "Mirin - 2 tbsp", "rice (1 mug)": a list written this way has the amount of the line before in front of a name
    for where, text in texts:
        for match in re.finditer(rf"(?<!\w){re.escape(item.get('name') or '')}s?(?!\w)", text, re.IGNORECASE):
            if (amount := _AFTER.match(text[match.end(): match.end() + 40])) and not _TIME.match(text[match.end() + amount.end():].lstrip()):
                found(amount.group("said"), where, _quote(text, match.start(), match.end() + amount.end()))
    if out:
        return out
    for where, text in texts:
        for match in _BEFORE.finditer(text):
            after = text[match.end(): match.end() + 80]
            if not _TIME.match(after) and (count := _about(recipe, after, group, index)):
                name = re.match(rf"(?:\S+\s*){{{count}}}", after)
                found(match.group("said"), where, _quote(text, match.start(), match.end() + (name.end() if name else 0)))
    return out


_SERVINGS = re.compile(
    r"\b(?:serves|servings?\s*[:=]|yields?\s*[:=]?|makes|voor|porties\s*[:=]|personen\s*[:=]|feeds)\s*(?P<a>\d{1,2})\b(?!\s*(?:min|uur|hour|g\b|gram|ml|°|%|el\b|tl\b|st|nd|rd|th|x\b))"
    r"|\b(?P<b>\d{1,2})\s*(?:servings|porties|personen|persons|people|portions|pers\b)",
    re.IGNORECASE,
)


def find_servings(texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    out = []
    for where, text in texts:
        for match in _SERVINGS.finditer(text):
            number = int(match.group("a") or match.group("b"))
            if 0 < number <= 50 and number not in [o["servings"] for o in out]:
                out.append({"servings": number, "where": where, "quote": _quote(text, *match.span())})
    return out


def _sentences(text: str) -> list[str]:
    return [" ".join(s.split()) for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def find_step(names: list[str], recipe: dict[str, Any], texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Sentences of the source that cook with one of these ingredients and that no step has."""
    steps = " ".join(str(s.get("text") or "") for s in recipe.get("steps") or []).lower()
    out = []
    for where, text in texts:
        for sentence in _sentences(text):
            words = set(re.findall(r"[a-zà-ÿ]+", sentence.lower()))
            if not 15 <= len(sentence) <= 400 or len(method.verbs(sentence)) < 1 or sentence.lower()[:40] in steps:
                continue
            if re.match(rf"[\W]*(?:{_NUMBER})\s*(?:{_UNITS})\b", sentence, re.IGNORECASE):
                continue  # an ingredient line ("2 cloves garlic, chopped")
            if any(all(any(crosscheck._alike(a, b) for b in words) for a in crosscheck._names(n)) and crosscheck._names(n) for n in names):  # noqa: SLF001
                if sentence not in [o["text"] for o in out]:
                    out.append({"text": sentence, "where": where})
    return out[:2]


# ------------------------------------------------------------------ building the sheet


def _number(value: float) -> str:
    whole, rest = int(value), value - int(value)
    for size, sign in ((0.5, "½"), (0.25, "¼"), (0.75, "¾"), (1 / 3, "⅓"), (2 / 3, "⅔"), (0.125, "⅛")):
        if abs(rest - size) < 0.006:
            return f"{whole or ''}{sign}"
    return parser._fmt(value)  # noqa: SLF001


def _line(amount: str, item: dict[str, Any]) -> str:
    return f"{amount} {item['name']}".strip() + (f", {item['note']}" if item.get("note") else "")


def _suggest(say: str, why: str, origin: str, **do: Any) -> dict[str, Any]:
    return {"say": say, "why": why, "from": origin, "do": do}


# A number five to twenty times too big for a spoon: the slash or the dot was lost.
_LOST = {12: (0.5, "1/2"), 14: (0.25, "1/4"), 34: (0.75, "3/4"), 13: (1 / 3, "1/3"), 23: (2 / 3, "2/3"), 18: (0.125, "1/8"),
         15: (1.5, "1.5"), 25: (2.5, "2.5"), 5: (0.5, "0.5"), 75: (0.75, "0.75")}


def _source_amounts(recipe: dict[str, Any], issue: dict[str, Any], texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    item = recipe["ingredient_groups"][issue["group"]]["items"][issue["item"]]
    return [
        {**_suggest(_line(f["said"], item), f"{f['where']} says “{f['quote']}”", "source",
                    line=_line(f["said"], item), group=issue["group"], item=issue["item"]), "said": f["said"]}
        for f in find_amounts(recipe, issue["group"], issue["item"], texts)
    ]


def _same(said: str, item: dict[str, Any]) -> bool:
    read = parser.parse_ingredient(f"{said} {item['name']}")
    return read.get("qty") == item.get("qty") and faithful.canon_unit(read.get("unit")) == faithful.canon_unit(item.get("unit"))


def _silent(texts: list[tuple[str, str]], what: str) -> str:
    if not texts:
        return "The source text is not saved, so it can't be looked up there."
    names = list(dict.fromkeys(name for name, _ in texts))
    where = names[0] if len(names) == 1 else "The post" if "The post" in names else "The source"
    return f"{where} doesn't say {what}."


def _where_to_add(recipe: dict[str, Any], step: str) -> int:
    """The section a new ingredient belongs to: the one the step names, else the first."""
    for g, group in enumerate(recipe.get("ingredient_groups") or []):
        if (names := crosscheck._names(group.get("name"))) and any(n in step.lower() for n in names):  # noqa: SLF001
            return g
    return 0


def _amount(recipe, issue, texts):
    item = recipe["ingredient_groups"][issue["group"]]["items"][issue["item"]]
    ideas = _source_amounts(recipe, issue, texts)
    for used in crosscheck.step_amount_for(recipe, issue["group"], issue["item"]):
        ideas.append(_suggest(_line(used["said"], item), f"Step {used['step'] + 1} uses “{used['said']}”", "recipe",
                              line=_line(used["said"], item), group=issue["group"], item=issue["item"]))
    return {"why": "No amount", "what": item["name"], "info": None if ideas else _silent(texts, "how much"),
            "fields": [{"type": "line", "group": issue["group"], "item": issue["item"]}], "suggest": ideas, "estimate": not ideas}


def _servings(recipe, issue, texts):
    ideas = [_suggest(f"{f['servings']} servings", f"{f['where']} says “{f['quote']}”", "source", servings=f["servings"])
             for f in find_servings(texts)]
    return {"why": "No number of servings", "what": "How many is it for?", "info": None if ideas else _silent(texts, "how many it serves"),
            "fields": [{"type": "servings"}], "suggest": ideas, "estimate": not ideas}


def _odd(recipe, issue, texts):
    item = recipe["ingredient_groups"][issue["group"]]["items"][issue["item"]]
    where = {"group": issue["group"], "item": issue["item"]}
    given = _source_amounts(recipe, issue, texts)
    ideas = [s for s in given if not _same(s["said"], item)]
    info = next((f"{s['why']} too, so the mistake is probably there." for s in given if _same(s["said"], item)), None)
    unit, qty = faithful.canon_unit(item.get("unit")), item["qty"]
    if not ideas and unit in ("tsp", "tbsp") and qty in _LOST:
        value, was = _LOST[qty]
        ideas.append(_suggest(_line(f"{_number(value)} {unit}", item), f"{_number(qty)} is probably {was} read wrong", "recipe",
                              line=_line(f"{_number(value)} {unit}", item), **where))
    if not ideas and unit == "l" and qty <= 3:
        fruit = re.sub(r"\s*(?:juice|sap)\b", "", item["name"]).strip() or item["name"]
        ideas.append(_suggest(f"{_number(qty)} {fruit}, juice", "Probably the fruit, not litres", "recipe", line=f"{_number(qty)} {fruit}, juice", **where))
    return {"why": "That is a lot", "what": _line(crosscheck._amount(item), {**item, "note": None}), "info": info,  # noqa: SLF001
            "fields": [{"type": "line", **where}], "suggest": ideas, "estimate": not ideas}


def _unused(recipe, issue, texts):
    names, last = issue["names"], len(recipe["steps"]) - 1
    ideas = [_suggest(f["text"], f"{f['where']} says this, as a new last step", "source", newstep=f["text"]) for f in find_step(names, recipe, texts)]
    info = "The steps probably stop too early, or a step doesn't name it." if len(names) == 1 else "The steps probably stop too early."
    return {"why": "In the list, but no step uses it" if len(names) == 1 else "In the list, but no step uses them", "what": ", ".join(names), "info": info,
            "fields": [{"type": "newstep"}, {"type": "step", "step": last}], "suggest": ideas, "estimate": not ideas}


def _unlisted(recipe, issue, texts):
    name, step = issue["name"], recipe["steps"][issue["step"]].get("text") or ""
    group = _where_to_add(recipe, step)
    # the ingredient as if it were in the list, so the same search works
    groups = [{**g, "items": list(g.get("items") or [])} for g in recipe["ingredient_groups"]]
    groups[group]["items"].append({"name": name})
    trial, index = {**recipe, "ingredient_groups": groups}, len(groups[group]["items"]) - 1
    ideas = [_suggest(f"{f['said']} {name}", f"{f['where']} says “{f['quote']}”", "source", add=f"{f['said']} {name}", group=group)
             for f in find_amounts(trial, group, index, texts)]
    if not ideas:
        ideas = [_suggest(f"{u['said']} {name}", f"Step {u['step'] + 1} says “{u['said']}”", "recipe", add=f"{u['said']} {name}", group=group)
                 for u in crosscheck.step_amount_for(trial, group, index)]
    estimate = not ideas
    if not ideas:
        ideas = [_suggest(name, "Add it without an amount", "recipe", add=name, group=group)]
    return {"why": "Used, but not in the list", "what": name, "info": None, "quote": {"step": issue["step"], "mark": name},
            "fields": [{"type": "add", "group": group, "value": name}, {"type": "step", "step": issue["step"]}], "suggest": ideas, "estimate": estimate}


def _step_amount(recipe, issue, texts):
    item = recipe["ingredient_groups"][issue["group"]]["items"][issue["item"]]
    listed = crosscheck._amount(item)  # noqa: SLF001
    where = {"group": issue["group"], "item": issue["item"]}
    return {"why": f"Step {issue['step'] + 1} uses more than the list has", "what": f"{issue['said']} or {listed} {item['name']}?", "info": None,
            "quote": {"step": issue["step"], "mark": issue["said"]},
            "fields": [{"type": "line", **where}, {"type": "step", "step": issue["step"]}],
            "suggest": [
                _suggest(_line(issue["said"], item), f"In the list, as step {issue['step'] + 1} says", "recipe", line=_line(issue["said"], item), **where),
                _suggest(f"{listed} in step {issue['step'] + 1}", "As the list says", "recipe", step=issue["step"], find=issue["said"], put=listed),
            ], "estimate": False}


def _temperature(recipe, issue, texts):
    said, step = issue["said"], issue["step"]
    numbers = [int(n) for n in re.findall(r"\d{2,3}", said)]
    ideas = []
    if len(numbers) == 2:
        c, f = numbers
        in_source = [bool(re.search(rf"(?<!\d){n}\s*(?:°|º|degrees?|graden)?\s*{u}", text, re.IGNORECASE)) for n, u in ((c, "c"), (f, "f")) for _, text in texts]
        half = len(texts)
        c_said, f_said = any(in_source[:half]), any(in_source[half:])
        real_c, real_f = parser.fahrenheit_to_celsius(f), round((c * 1.8 + 32) / 25) * 25
        ideas = [_suggest(f"{real_c} °C ({f} °F)", "The source says °F" if f_said and not c_said else f"{f} °F is {real_c} °C",
                          "source" if f_said and not c_said else "recipe", step=step, find=said, put=said.replace(str(c), str(real_c), 1)),
                 _suggest(f"{c} °C ({real_f} °F)", "The source says °C" if c_said and not f_said else f"{c} °C is {real_f} °F",
                          "source" if c_said and not f_said else "recipe", step=step, find=said, put=said[: said.rindex(str(f))] + said[said.rindex(str(f)):].replace(str(f), str(real_f), 1))]
        if c_said and not f_said:
            ideas.reverse()
    elif numbers and numbers[0] <= 550:
        real = parser.fahrenheit_to_celsius(numbers[0])
        ideas = [_suggest(f"{real} °C ({numbers[0]} °F)", "Probably °F", "recipe", step=step, find=said, put=f"{real} °C ({numbers[0]} °F)")]
    return {"why": f"Step {step + 1}", "what": issue["text"].split(": ", 1)[-1], "info": None, "quote": {"step": step, "mark": said},
            "fields": [{"type": "step", "step": step}], "suggest": ideas, "estimate": False}


def _timer(recipe, issue, texts):
    step = issue["step"]
    timers = parser.find_timers(recipe["steps"][step]["text"], 2)
    say = " and ".join(crosscheck._minutes(t["seconds"]) for t in timers)  # noqa: SLF001
    return {"why": f"Step {step + 1}", "what": f"A timer of {crosscheck._minutes(issue['seconds'])}, but the text says something else",  # noqa: SLF001
            "info": None, "quote": {"step": step, "mark": None}, "fields": [{"type": "step", "step": step}],
            "suggest": [_suggest(f"Timer of {say}", "From the text of the step", "recipe", step=step, timers="auto")] if timers else [], "estimate": False}


def _cut_off(recipe, issue, texts):
    step = issue["step"]
    text = recipe["steps"][step]["text"].strip().rstrip(".…")
    tail = " ".join(text.split()[-4:]).strip(" ,")
    ideas = []
    for where, source in texts:
        flat = " ".join(source.split())
        at = flat.lower().find(tail.lower()) if len(tail) >= 12 else -1
        if at >= 0:
            rest = re.split(r"(?<=[.!?])\s", flat[at + len(tail):], maxsplit=1)[0].strip()
            if 3 <= len(rest) <= 300:
                put = f"{tail}{'' if rest[0] in ',.;' else ' '}{rest}"
                ideas.append(_suggest(f"… {put}", f"{where} goes on like this", "source", step=step, find=text[text.lower().rfind(tail.lower()):], put=put))
                break
    return {"why": f"Step {step + 1} stops in the middle", "what": "How does it go on?", "info": None if ideas else _silent(texts, "how it goes on"),
            "fields": [{"type": "step", "step": step}], "suggest": ideas, "estimate": False}


def _double(recipe, issue, texts):
    step = issue["step"]
    return {"why": "The same step twice", "what": issue["text"], "info": None, "quote": {"step": step, "mark": None}, "fields": [{"type": "step", "step": step}],
            "suggest": [_suggest(f"Remove step {step + 1}", "The other one stays", "recipe", step=step, remove=True)], "estimate": False}


def _total_time(recipe, issue, texts):
    total = int(recipe["total_min"]) + round(issue["wait"] / 60)
    say = crosscheck._minutes(total * 60)  # noqa: SLF001
    now = crosscheck._minutes(int(recipe["total_min"]) * 60)  # noqa: SLF001
    return {"why": "The total time is too short", "what": f"{now} in total?", "info": None, "quote": {"step": issue["step"], "mark": None},
            "fields": [{"type": "total"}],
            "suggest": [_suggest(f"{say} in total", f"{now} plus the {crosscheck._minutes(issue['wait'])} the steps wait", "recipe", total_min=total)],  # noqa: SLF001
            "estimate": False}


def _match_item(recipe: dict[str, Any], name: str) -> dict[str, int] | None:
    found = [(g, i) for g, group in enumerate(recipe.get("ingredient_groups") or []) for i, item in enumerate(group.get("items") or [])
             if (item.get("name") or "").lower() == name.lower()]
    return {"group": found[0][0], "item": found[0][1]} if len(found) == 1 else None


def _source(recipe, issue, texts):
    """A line of faithful.review: "Missing: …", "No amount for … (source: …)", "Amount changed: … became …"."""
    text = issue["text"]
    out = {"why": "Differs from the source", "what": text, "info": None, "fields": [], "suggest": [], "estimate": False}
    if match := re.fullmatch(r"Missing: (.+)", text):
        out.update(why="In the source, but not in the list", what=match[1], fields=[{"type": "add", "group": 0, "value": match[1]}],
                   suggest=[_suggest(match[1], "The line in the source", "source", add=match[1], group=0)])
    elif (match := re.fullmatch(r"No amount for (.+?) \(source: (.+)\)", text)) and (where := _match_item(recipe, match[1])):
        out.update(why="No amount", what=match[1], fields=[{"type": "line", **where}],
                   suggest=[_suggest(match[2], "The line in the source", "source", line=match[2], **where)])
    elif match := re.fullmatch(r"Amount changed: (.+) became (.+)", text):
        name = parser.parse_ingredient(match[1])["name"]
        same = [(g, i) for g, i, _, item in crosscheck._items(recipe) if faithful.same_thing(name, item.get("name"))]  # noqa: SLF001
        if len(same) == 1:
            where = {"group": same[0][0], "item": same[0][1]}
            out.update(why="Another amount than the source", what=f"{match[2]} or {match[1]}?", fields=[{"type": "line", **where}],
                       suggest=[_suggest(match[1], "The line in the source", "source", line=match[1], **where)])
    elif (match := re.fullmatch(r"Not in the source: (.+)", text)) and (where := _match_item(recipe, match[1])):
        out.update(why="Not in the source", what=match[1], fields=[{"type": "line", **where}],
                   suggest=[_suggest(f"Remove {match[1]}", "The source doesn't mention it", "source", line="", **where)])
    return out


def _reread(recipe, issue, texts):
    """A line of amounts.flags: "salt: ½ tsp (AI read 5 g)" or "salt: 5 g is not in “…”"."""
    text = issue["text"]
    out = {"why": "Amount read again from the source line", "what": text, "info": None, "fields": [], "suggest": [], "estimate": False}
    if (match := re.fullmatch(r"(.+?): (.+) \(AI read (.+)\)", text)) and (where := _match_item(recipe, match[1])):
        item = recipe["ingredient_groups"][where["group"]]["items"][where["item"]]
        out.update(what=f"{match[2]} {match[1]}", info=f"The AI first read {match[3]}.", fields=[{"type": "line", **where}])
        if match[3] != "no amount":
            out["suggest"] = [_suggest(_line(match[3], item), "What the AI read first", "recipe", line=_line(match[3], item), **where)]
    elif (match := re.fullmatch(r"(.+?): (.+) is not in “(.+)”", text)) and (where := _match_item(recipe, match[1])):
        item = recipe["ingredient_groups"][where["group"]]["items"][where["item"]]
        out.update(why="This amount is not in the source", what=f"{match[2]} {match[1]}", info=f"The source says “{match[3]}”.",
                   fields=[{"type": "line", **where}],
                   suggest=[_suggest(_line("", item), "Without an amount, as in the source", "source", line=_line("", item), **where)])
    return out


def _tell(recipe, issue, texts):
    """Only the message: nothing to fill in here, the full editor is one tap away."""
    return {"why": "Check this", "what": issue["text"], "info": None, "fields": [], "suggest": [], "estimate": False}


def _no_steps(recipe, issue, texts):
    return {**_tell(recipe, issue, texts), "why": "No steps", "what": "What happens first?", "fields": [{"type": "newstep"}]}


def _made_up(recipe, issue, texts):
    return {**_tell(recipe, issue, texts), "why": "The AI wrote the steps itself", "what": "The post doesn't say how to cook it",
            "info": "Look through the steps, and change them in the full editor if they are wrong."}


_BUILD = {
    "amount": _amount, "servings": _servings, "odd_amount": _odd, "unused": _unused, "unlisted": _unlisted, "step_amount": _step_amount,
    "temperature": _temperature, "timer": _timer, "cut_off": _cut_off, "double": _double, "total_time": _total_time, "source": _source,
    "reread": _reread, "steps": _no_steps, "steps_made_up": _made_up,
}


def fixes(recipe: dict[str, Any], staples: list[str], texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """The open problems with what to do about them, in the order of check.to_fix."""
    out = []
    for issue in check.to_fix(recipe, staples):
        fix = _BUILD.get(issue["kind"], _tell)(recipe, issue, texts)
        for idea in fix["suggest"]:
            idea.pop("said", None)
        fix["suggest"] = fix["suggest"][:3]
        out.append({"id": issue["keys"][0], "keys": issue["keys"], "kind": issue["kind"], **fix})
    return out


# ------------------------------------------------------------------ the AI's estimate, when asked

ESTIMATE_PROMPT = """A recipe misses some information. Estimate it as an experienced cook would, for this \
dish and this number of servings. Answer with one line of JSON only, no markdown: the number of \
each question with its answer. Leave out a question you can't estimate sensibly.
- An amount: [number, "unit"], unit one of g, ml, tsp, tbsp, clove, can, bunch, handful, slice, \
sprig, or "" for pieces. Example: {"1": [200, "g"], "2": [2, ""]}
- A number of servings: a whole number.
- A step: one or two short sentences in the language of the recipe that use the ingredients named, \
fitting after the last step.
"""
_ESTIMATE_UNITS = {"g", "ml", "tsp", "tbsp", "clove", "can", "bunch", "handful", "slice", "sprig", ""}


def estimate_prompt(recipe: dict[str, Any], asked: list[dict[str, Any]]) -> str:
    """The question for all these problems (from ``fixes``) at once."""
    lines = [f"Title: {recipe.get('title')}", f"Servings: {recipe.get('servings') or recipe.get('servings_text') or 'unknown'}", "Ingredients:"]
    for _, _, group, item in crosscheck._items(recipe):  # noqa: SLF001
        lines.append(f"- {_line(crosscheck._amount(item) if item.get('qty') is not None else '', item)}" + (f" ({group})" if group else ""))  # noqa: SLF001
    lines += ["Steps:", *(f"{n}. {s.get('text')}" for n, s in enumerate(recipe.get("steps") or [], 1)), "", "QUESTIONS"]
    for n, fix in enumerate(asked, 1):
        lines.append(f"{n}. " + {"servings": "How many servings?", "unused": f"A step that uses: {fix['what']}"}.get(
            fix["kind"], f"How much {fix['what'] if fix['kind'] != 'odd_amount' else fix['what'] + ' should this be'}?"))
    return ESTIMATE_PROMPT + "\n" + "\n".join(lines)


def estimates(recipe: dict[str, Any], asked: list[dict[str, Any]], answer: str) -> dict[str, dict[str, Any]]:
    """{problem id: suggestion} from the AI's answer. What is not a sensible answer is left out."""
    try:
        data = json.loads(answer[answer.index("{"): answer.rindex("}") + 1])
    except ValueError:
        return {}
    out: dict[str, dict[str, Any]] = {}
    why = "by the AI, not from the source"
    for n, fix in enumerate(asked, 1):
        value = data.get(str(n)) if isinstance(data, dict) else None
        if fix["kind"] == "servings":
            if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 50:
                out[fix["id"]] = _suggest(f"{value} servings", why, "estimate", servings=value)
        elif fix["kind"] == "unused":
            if isinstance(value, str) and 10 <= len(value.strip()) <= 400:
                out[fix["id"]] = _suggest(value.strip(), why, "estimate", newstep=value.strip())
        elif isinstance(value, list) and len(value) == 2 and fix["fields"]:
            qty, unit = value[0], str(value[1] or "").strip().lower()
            if isinstance(qty, bool) or not isinstance(qty, int | float) or not 0 < qty <= 5000 or unit not in _ESTIMATE_UNITS:
                continue
            amount, field = f"{_number(float(qty))} {unit}".strip(), fix["fields"][0]
            if field["type"] == "add":
                line = f"{amount} {fix['what']}"
                out[fix["id"]] = _suggest(line, why, "estimate", add=line, group=field["group"])
            else:
                item = recipe["ingredient_groups"][field["group"]]["items"][field["item"]]
                trial = {"servings": recipe.get("servings"), "ingredient_groups": [{"items": [{**item, "qty": qty, "qty_max": None, "unit": unit or None}]}]}
                if not crosscheck._odd_amounts(trial):  # noqa: SLF001
                    line = _line(amount, item)
                    out[fix["id"]] = _suggest(line, why, "estimate", line=line, group=field["group"], item=field["item"])
    return out
