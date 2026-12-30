import json, re, uuid
from homeassistant.components.ai_task import AITaskEntity, AITaskEntityFeature, GenDataTaskResult
async def async_setup_entry(hass, entry, add):
    add([FakeAI(hass)])
from homeassistant.exceptions import HomeAssistantError
SHELF = {"onion": ["gele uien"], "red onion": ["rode uien", "uien"], "garlic": ["knoflook"], "chicken thighs": ["kipdijfilet"], "coconut milk": ["kokosmelk"],
         "chili flakes": ["chilivlokken"], "thai basil": ["thaise basilicum", "peterselie"], "soy sauce": ["sojasaus"], "eggs": ["eieren"],
         "chopped tomatoes": ["tomatenblokjes"], "fresh noodles": ["noedels"], "spring onions": ["bosui"], "salt": ["zout"], "water": [], "unicorn": ["knoflook"]}
def shelf(name):
    """Tests add " k<6 hex>" to a name, so no earlier run saved a match for it."""
    name = re.sub(r" k[0-9a-f]{6}$", "", name.strip().lower())
    return next((SHELF[n] for n in (name, name + "s", name[:-1]) if n in SHELF), ["bestaat niet"])
def ah_answer(prompt):
    """The two questions of ah_match.py: search words, then the first of each shortlist (thai basil: not sure)."""
    if "AI_FAILS" in prompt:
        raise HomeAssistantError("OpenAI response incomplete: max output tokens reached")
    if "INGREDIENTS (number" in prompt:
        rows = [r.split(" | ") for r in prompt.split("group):\n", 1)[1].splitlines()]
        return {r[0]: shelf(r[1]) for r in rows}
    out = {}
    for block in re.split(r"\n(?=\d+\. )", prompt.split("\n\n", 1)[1]):
        head, *rows = block.splitlines()
        number, name = head.split(". ", 1)
        if "unicorn" in name:
            out[number] = [123456789, 1]  # not in the shortlist
            continue
        out[number] = [int(rows[0].split(" | ")[0]), 0 if name.lower().startswith("thai basil") else 1] if rows else None
    return out

def _filled(value):
    """As the prompt asks: without empty fields."""
    if isinstance(value, dict):
        return {k: _filled(v) for k, v in value.items() if v not in (None, False, "", [])}
    return [_filled(v) for v in value] if isinstance(value, list) else value


class FakeAI(AITaskEntity):
    _attr_name = "Fake AI"
    _attr_unique_id = "fake_ai_task"
    _attr_supported_features = AITaskEntityFeature.GENERATE_DATA | AITaskEntityFeature.SUPPORT_ATTACHMENTS
    def __init__(self, hass): self.hass_ = hass
    async def _async_generate_data(self, task, chat_log):
        if "Albert Heijn" in task.instructions[:200]:
            self.hass_.data["fake_ai_last"]["ah_calls"] = self.hass_.data["fake_ai_last"].get("ah_calls", 0) + 1
            return GenDataTaskResult(conversation_id=str(uuid.uuid4()), data=json.dumps(ah_answer(task.instructions)))
        if task.instructions.startswith("A recipe misses some information"):  # suggest.py's estimate
            if "AI_FAILS" in task.instructions:
                raise HomeAssistantError("OpenAI response incomplete: max output tokens reached")
            out = {}
            for row in task.instructions.split("QUESTIONS\n", 1)[1].splitlines():
                number, question = row.split(". ", 1)
                out[number] = 4 if "servings" in question else "Stir it in and cook until soft." if "A step" in question else [150, "g"]
            return GenDataTaskResult(conversation_id=str(uuid.uuid4()), data=json.dumps(out))
        src = task.instructions.split("SOURCE MATERIAL", 1)[-1]
        self.hass_.data["fake_ai_last"]["prompt"] = task.instructions
        self.hass_.data["fake_ai_last"]["attachments"] = [str(a.path) for a in (task.attachments or [])]
        title = "Test Dish"
        m = re.search(r'"name":\s*"([^"]+)"', src) or re.search(r"RECIPE TEXT:\n(.+)", src)
        if m: title = m.group(1).strip()
        if "NO_RECIPE" in src:
            return GenDataTaskResult(conversation_id=str(uuid.uuid4()), data='{"recipe_found": false, "title": "A dance video"}')
        data = {"recipe_found": True, "title": title, "description": "A quick test dish.", "servings": 4,
          "prep_min": 10, "cook_min": 25, "estimated": False,
          "ingredient_groups": [{"name": None, "items": [
             {"qty": 500, "unit": "g", "name": "chicken thighs", "note": "boneless", "original": "1.1 lb",
              "source_line": "1.1 lb chicken thighs, boneless"},
             {"qty": 2, "qty_max": 3, "unit": "clove", "name": "garlic", "source_line": "2-3 cloves garlic"},
             {"qty": 0.5, "unit": "tsp", "name": "chili flakes", "source_line": "½ tsp chili flakes"},
             {"qty": None, "unit": None, "name": "salt", "note": "to taste", "source_line": "salt to taste"}]},
             {"name": "Sauce", "items": [{"qty": 200, "unit": "ml", "name": "coconut milk", "source_line": "200 ml coconut milk"}]}],
          "steps": [{"text": "Fry the chicken with the garlic and chili flakes for 5 minutes until golden.", "timers": [{"seconds": 300, "label": "Fry chicken"}]},
                    {"text": "Add the sauce and simmer 10-15 minutes.", "timers": [],
                     "said": {"from": "Two cups of rice", "to": "cups of rice"} if "SPEECH TRANSCRIPT" in src else None},
                    {"text": "Serve with rice."}],
          "prep": [{"text": "Cut the chicken thighs into pieces.", "uses": [{"as": "chicken thighs", "group": None, "name": "chicken thighs"}]},
                   {"text": "Finely chop the garlic."}],
          "tags": ["Main", "Chicken", "#Asian", "Bogus"], "source_notes": None}
        return GenDataTaskResult(conversation_id=str(uuid.uuid4()), data=json.dumps(_filled(data), ensure_ascii=False, separators=(",", ":")))
