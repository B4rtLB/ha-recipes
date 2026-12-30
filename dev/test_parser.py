"""Golden tests for the deterministic part of reading a recipe (no Home Assistant needed).

Covers dev/golden/*.json: ingredient parsing and metric conversion, step text and timers,
what a page's JSON-LD says without AI (the source check's reference), and the check of
a reading against its page (faithful.py), and the amounts as the app shows them (amounts.json:
pdf.py here, the same cases against app.js in dev/test_amounts.js).
Also small checks of the other pure modules (edit.py, pdf.py, week.py).

    .venv/bin/python test_parser.py            # check
    .venv/bin/python test_parser.py --update   # rewrite "expected" after a deliberate change, then READ the diff

New fixtures: dev/make_golden.py turns a debug.json into a sanitized golden file.
"""

import asyncio, importlib.util, json, pathlib, re, sys, time, types, zlib
from datetime import UTC, date, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "recipes"
GOLDEN = pathlib.Path(__file__).resolve().parent / "golden"


def load(name):
    """Import a pure module of the integration without importing Home Assistant."""
    spec = importlib.util.spec_from_file_location(f"recipes_{name}", ROOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


parser = load("parser")


def jsonld_case(recipe):
    """What a page's JSON-LD says without AI (sources.jsonld_to_data, the source check's
    reference), with its lines read by the parser and timers found in its steps."""
    # sources.py needs aiohttp and the package for .const; import it as part of the package
    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import sources  # noqa: PLC0415

    data = sources.jsonld_to_data(recipe)
    if data is None:
        return None
    items = [parser.parse_ingredient(line) for g in data["ingredient_groups"] for line in g["items"]]
    steps = [parser.convert_text(text) for text in data["steps"]]
    return {
        "title": data["title"], "servings": data["servings"], "servings_text": data["servings_text"],
        "minutes": [data["prep_min"], data["cook_min"], data["total_min"]], "hints": data["_hints"],
        "ingredients": [[i["qty"], i["unit"], i["name"], i["note"], i["original"]] for i in items],
        "steps": [[text, [[t["seconds"], t["label"]] for t in parser.find_timers(text)]] for text in steps],
    }


def run(kind, case):
    value = case["input"]
    if kind == "ingredient":
        return parser.parse_ingredient(value)
    if kind == "step":
        text = parser.convert_text(value)
        return {"text": text, "timers": [[t["seconds"], t["label"]] for t in parser.find_timers(text)]}
    if kind == "jsonld":
        return jsonld_case(value)
    if kind == "html":
        sys.path.insert(0, str(ROOT.parent.parent))
        from custom_components.recipes import sources  # noqa: PLC0415

        return sources.html_to_text(value).split("\n")
    if kind == "faithful":
        return faithful_case(value)
    if kind == "amount":
        return amount_case(value)
    raise SystemExit(f"unknown kind {kind}")


def faithful_case(case):
    """A page with JSON-LD (as the phone sends it) and readings of it, held against the page (faithful.py)."""
    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import ai, faithful, sources  # noqa: PLC0415

    content = sources.content_from_html(case["html"], case["url"])
    ref = faithful.reference(sources.jsonld_to_data(content.jsonld))
    text = "\n\n".join(filter(None, [content.text, content.page_text]))
    readings = {}
    for name, reading in case["readings"].items():
        fields = faithful.anchor(ai.normalize(reading), ref)
        found = faithful.review(fields, ref, text, same_language=not name.startswith("translated"))
        readings[name] = {
            "problems": found.problems, "hints": found.hints,
            "times": [fields["prep_min"], fields["cook_min"], fields["total_min"], fields["estimated"]],
        }
    return {"page_text": (content.page_text or "").split("\n"), "readings": readings}


def amount_case(case):
    """formatQty / scaleOriginal / stepTexts of app.js, here their copies in pdf.py."""
    pdf = pure_package("pdf")
    factor = case.get("factor", 1)
    if "steps" in case:
        return pdf.step_texts({"ingredient_groups": case["ingredient_groups"], "steps": case["steps"]}, factor, case.get("units", "metric"))
    if "original" in case:
        return pdf.scale_original(case["original"], factor)
    return pdf.format_qty(None if case["qty"] is None else case["qty"] * factor, case.get("unit"))


def pure_package(name):
    """A module that imports a sibling (edit -> parser), without running the package's __init__."""
    if "recipes_pure" not in sys.modules:
        pkg = types.ModuleType("recipes_pure")
        pkg.__path__ = [str(ROOT)]
        sys.modules["recipes_pure"] = pkg
    return importlib.import_module(f"recipes_pure.{name}")


def edit_cases():
    """Editing by hand (edit.py) and the amounts in the PDF (pdf.py): (name, got, want)."""
    edit = pure_package("edit")
    cups = {"qty": 190, "qty_max": None, "unit": "g", "name": "flour", "note": None, "original": "1½ cups"}
    item = edit.parse_line("2 tbsp Chinese sesame paste")
    yield "typed words keep their capitals", [item["qty"], item["unit"], item["name"]], [2, "tbsp", "Chinese sesame paste"]
    same = edit.parse_line("190 g bread flour, sifted", cups)
    yield "same amount keeps the source's amount", [same["name"], same["note"], same["original"]], ["bread flour", "sifted", "1½ cups"]
    yield "a new amount drops it", edit.parse_line("200 g flour", cups)["original"], None
    typed = edit.parse_line("1 cup soy sauce")
    yield "typed cups are converted", [typed["qty"], typed["unit"], typed["original"]], [240, "ml", "1 cup"]
    groups = edit.clean_groups([{"name": " ", "items": [dict(cups), {"line": "  "}]}, {"name": "Empty", "items": []}])
    yield "untouched items stay, empty ones go", groups, [{"name": None, "items": [cups]}]
    steps = edit.clean_steps([
        {"text": "Simmer for 10 minutes.", "alt": True},
        {"text": "Or bake it.", "alt": True, "label": "Oven", "tip": "Watch it", "timers": [{"seconds": 90}]},
        {"text": " "},
    ])
    yield "steps: timers from the text, first is never an alternative", steps, [
        {"text": "Simmer for 10 minutes.", "timers": [{"seconds": 600, "label": "Simmer"}]},
        {"text": "Or bake it.", "timers": [{"seconds": 90, "label": None}], "tip": "Watch it", "label": "Oven", "alt": True},
    ]
    yield "no timers when you removed them", edit.clean_steps([{"text": "Rest 5 minutes", "timers": [], "manual_timers": True}])[0], \
        {"text": "Rest 5 minutes", "timers": [], "manual_timers": True}
    for bad in ({"title": " "}, {"servings": 0}, {"steps": "x"}, {"steps": [{"text": "a", "timers": [{"seconds": 0}]}]},
                {"ingredient_groups": [{"items": [{"name": "x", "qty": "2"}]}]}):
        try:
            edit.clean_changes(bad)
            got = "accepted"
        except ValueError:
            got = "refused"
        yield f"invalid {bad}", got, "refused"

    recipe = {"title": "A", "servings": 4, "steps": [{"text": "Fry the tofu until crisp.", "timers": []}], "ingredient_groups": []}
    yield "nothing changed is no edit", "edited" in edit.mark_edit(recipe, {"title": "A"}, "t1"), False
    yield "editing the steps ends 'differs from the source'", \
        [edit.mark_edit(recipe, {"steps": [{"text": "Fry.", "timers": []}]}, "t1").get("source_check"),
         "source_check" in edit.mark_edit(recipe, {"title": "B"}, "t1")], [[], False]
    yield "editing the steps ends 'the AI wrote these steps', editing the title doesn't", \
        [edit.mark_edit(recipe, {"steps": [{"text": "Fry.", "timers": []}]}, "t1").get("steps_check"),
         "steps_check" in edit.mark_edit(recipe, {"title": "B"}, "t1")], [False, False]
    yield "your tips are no edit", "edited" in edit.mark_edit(recipe, {"my_notes": "x"}, "t1"), False
    changes = edit.mark_edit(recipe, {"steps": [{"text": "Fry the tofu until very crisp.", "timers": [], "tip": "Press it"}]}, "t1")
    yield "first edit keeps the original", [changes["edited"], changes["versions"]["original"]["steps"]], ["t1", recipe["steps"]]
    recipe.update(changes)
    yield "can restore the original", edit.restorable(recipe), "original"
    fresh = edit.before_reread(recipe, {"title": "B", "steps": [{"text": "Fry the tofu until crisp.", "timers": []}], "ingredient_groups": []})
    yield "reading again keeps your version and moves the tip", \
        [fresh["versions"]["mine"]["title"], fresh["steps"][0].get("tip"), fresh["edited"], fresh.get("my_notes")], ["A", "Press it", None, None]
    other = edit.before_reread(recipe, {"title": "B", "steps": [{"text": "Serve with rice.", "timers": []}]})
    yield "a tip without a matching step goes to My tips", other["my_notes"], "Press it"
    recipe.update(fresh)
    yield "then your version can be put back", edit.restorable(recipe), "mine"
    recipe.update(edit.restore(recipe, "mine", "t2"))
    yield "restored", [recipe["title"], recipe["edited"], edit.restorable(recipe)], ["A", "t2", "original"]
    recipe.update(edit.restore(recipe, "original", "t3"))
    yield "and back again, the tip stays", [recipe["title"], recipe["steps"][0].get("tip"), edit.restorable(recipe)], ["B", "Press it", "mine"]

    pdf = pure_package("pdf")
    yield "alternative step numbers", pdf.step_numbers([{}, {}, {"alt": True}, {}]), ["1", "2A", "2B", "3"]
    body = pdf.recipe_pdf({"title": "T", "ingredient_groups": [{"items": [cups]}], "my_notes": "secretnote",
                           "steps": [{"text": "a", "label": "Oven", "tip": "secrettip"}, {"text": "b", "alt": True}]}, units="original")
    text = b"".join(zlib.decompress(s) for s in re.findall(rb"/FlateDecode /Length \d+ >>\nstream\n(.*?)\nendstream", body, re.S))
    yield "PDF: cups, 1A/1B, never your tips", \
        [b"1\xbd" in text, b"(1A)" in text, b"(OVEN)" in text, b"secret" in text], [True, True, True, False]


def read_cases():
    """What the AI writes about tips and alternative methods survives the clean-up."""
    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import ai, edit  # noqa: PLC0415

    steps = ai.normalize({"steps": [
        {"text": "Mix.", "tip": "null", "alt": True, "label": "Stray"},
        {"text": "Bake 20 minutes.", "label": "Oven", "tip": " Turn once. "},
        {"text": "Air fry 12 minutes.", "label": "Air fryer", "alt": True},
        {"text": "Serve.", "alt": False, "label": None},
    ]})["steps"]
    yield "AI tips and alternatives", \
        [[s.get("label"), s.get("alt"), s.get("tip")] for s in steps], \
        [[None, None, None], ["Oven", None, "Turn once."], ["Air fryer", True, None], [None, None, None]]
    yield "a read recipe can be saved by the editor", edit.clean_steps(steps), steps
    prompt = ai.build_prompt("x", "en")
    yield "no example tags for the model to copy", bool(re.search(r'"tags":\s*\["[A-Z]', prompt)), False
    yield "the prompt asks for them", [w in prompt for w in ('"tip"', '"alt"', '"label"', "{{")], [True, True, True, False]
    shape = prompt.split("OUTPUT SHAPE", 1)[1].split("If the source contains no recipe", 1)[0]
    examples = [line for line in shape.splitlines() if line.startswith("{")]
    yield "the examples of the answer are valid, on one line and without empty fields", \
        [json.dumps(json.loads(line), ensure_ascii=False, separators=(",", ":")) == line and "null" not in line for line in examples], [True] * 3
    # leaving out the empty fields (half of a long answer) must not change what is read
    item = {"qty": None, "qty_max": None, "unit": None, "name": "eggs", "note": None, "original": None, "source_line": None}
    step = {"text": "Whisk.", "timers": [], "tip": None, "alt": False, "label": None, "uses": [], "said": None}
    full = {
        "recipe_found": True, "title": "Cake", "description": None, "servings": None, "servings_text": None, "prep_min": None,
        "cook_min": None, "total_min": None, "estimated": False, "tags": [], "prep": [], "source_notes": None,
        "ingredient_groups": [{"name": None, "items": [
            item, {**item, "qty": 200, "unit": "g", "name": "flour", "source_line": "200 g flour"}]}],
        "steps": [step, {**step, "text": "Add the flour.", "uses": [{"as": "flour", "group": None, "name": "flour"}]},
                  {**step, "text": "Bake 20 min.", "label": "Oven"}, {**step, "text": "Fry 15 min.", "label": "Air fryer", "alt": True}],
    }

    def filled(value):
        if isinstance(value, dict):
            return {k: filled(v) for k, v in value.items() if v not in (None, False, "", [])}
        return [filled(v) for v in value] if isinstance(value, list) else value

    yield "an answer in a code fence is read too", ai.parse_json("```json\n" + json.dumps(full, indent=2) + "\n```"), full
    yield "an answer without empty fields reads the same", \
        ai.normalize(ai.parse_json(json.dumps(filled(full), separators=(",", ":")))), ai.normalize(ai.parse_json(json.dumps(full, indent=2)))
    own = ai.build_prompt("x", "source")
    yield "the recipe's own language: no translating", ["never translate" in own, "translate if" in own, "Starter" in own], [True, False, True]
    yield "a language setting still translates", ["Write all text in Dutch" in ai.build_prompt("x", "nl"), "never translate" in prompt], [True, False]


def week_cases():
    """The "This week" list (week.py): add, remove, expiry."""
    week = pure_package("week")
    start = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    day = timedelta(days=1)
    r = {}
    yield "not on the list", week.week_until(r, start), None
    week.set_week(r, True, start)
    yield "added: 7 days", week.week_until(r, start), "2026-01-08T12:00:00+00:00"
    yield "still on it just before", week.week_until(r, start + 7 * day - timedelta(seconds=1)) is not None, True
    yield "drops off after 7 days", week.week_until(r, start + 7 * day), None
    week.set_week(r, True, start + 3 * day)
    yield "adding again keeps the date", week.week_until(r, start + 3 * day), "2026-01-08T12:00:00+00:00"
    week.set_week(r, False, start + 3 * day)
    yield "removed", (week.week_until(r, start + 3 * day), dict(r)), (None, {})
    week.set_week(r, True, start + 3 * day)
    yield "removing and adding restarts", week.week_until(r, start + 3 * day), "2026-01-11T12:00:00+00:00"
    week.set_week(r, True, start + 20 * day)
    yield "adding after it dropped off restarts", week.week_until(r, start + 20 * day), "2026-01-28T12:00:00+00:00"
    yield "a damaged date is ignored", week.week_until({"week_added": "soon"}, start), None


def cooked_cases():
    """The cooked log (cooked.py): one entry per day, undo, what the app gets."""
    cooked = pure_package("cooked")
    today = date(2026, 3, 10)
    r: dict = {}
    yield "never made", cooked.summary(r), {"times_cooked": 0, "last_cooked": None}
    cooked.set_cooked(r, True, today, today)
    cooked.set_cooked(r, True, today, today)
    yield "twice on a day counts once", cooked.summary(r), {"times_cooked": 1, "last_cooked": "2026-03-10"}
    cooked.set_cooked(r, True, date(2026, 1, 2), today)
    yield "an earlier day is not the last", cooked.summary(r), {"times_cooked": 2, "last_cooked": "2026-03-10"}
    cooked.set_cooked(r, False, today, today)
    yield "undo", dict(r), {"cooked": ["2026-01-02"]}
    cooked.set_cooked(r, False, today, today)
    cooked.set_cooked(r, False, date(2026, 1, 2), today)
    yield "nothing left", r, {}
    yield "no date: today", cooked.parse_day(None, today), today
    for label, day, want in (("a day ahead is a time zone", date(2026, 3, 11), "ok"), ("later is refused", date(2026, 3, 12), "refused")):
        try:
            cooked.set_cooked({}, True, day, today)
            got = "ok"
        except ValueError:
            got = "refused"
        yield label, got, want
    for bad in ("yesterday", 5, "2026-13-01"):
        try:
            got = cooked.parse_day(bad, today)
        except ValueError:
            got = "refused"
        yield f"bad date {bad!r}", got, "refused"


def collection_cases():
    """Your own collections (collection.py): names, members, delete keeps the recipes."""
    collection = pure_package("collection")
    lists, a, b = [], {"title": "a"}, {"title": "b"}
    guests = collection.create(lists, "  Dinner   guests ")
    prep = collection.create(lists, "Meal prep")
    yield "created in order, spaces tidied", [c["name"] for c in lists], ["Dinner guests", "Meal prep"]
    yield "id fits a route", guests["id"].startswith("c-") and guests["id"] != prep["id"], True

    def refused(fn, *args):
        try:
            fn(*args)
        except (ValueError, KeyError) as err:
            return type(err).__name__
        return None

    yield "bad names refused", [refused(collection.create, lists, n) for n in ("", "   ", None, 5, "x" * 41, "meal PREP")], ["ValueError"] * 6
    yield "rename to a taken name", refused(collection.rename, lists, guests["id"], "Meal prep"), "ValueError"
    collection.rename(lists, guests["id"], "dinner Guests")
    yield "only the capitals changed", lists[0]["name"], "dinner Guests"
    yield "rename a missing one", refused(collection.rename, lists, "c-none", "x"), "KeyError"
    collection.set_member(a, guests["id"], True)
    collection.set_member(a, guests["id"], True)
    collection.set_member(a, prep["id"], True)
    collection.set_member(b, guests["id"], True)
    yield "in several, once each", a["collections"], [guests["id"], prep["id"]]
    collection.set_member(b, guests["id"], False)
    yield "taken out: nothing left on the recipe", b, {"title": "b"}
    collection.delete(lists, [a, b], guests["id"])
    yield "delete keeps the recipes", (a, b, [c["id"] for c in lists]), ({"title": "a", "collections": [prep["id"]]}, {"title": "b"}, [prep["id"]])
    yield "delete twice", refused(collection.delete, lists, [a], guests["id"]), "KeyError"
    for i in range(collection.MAX_COLLECTIONS - len(lists)):
        collection.create(lists, f"n{i}")
    yield "not endless", refused(collection.create, lists, "one more"), "ValueError"


def lock_cases():
    """One media lock per recipe (locks.py, store.py): no waiting across recipes, the rename
    or removal that had to wait is done on release. Runs the real store on a temp folder."""
    import asyncio, tempfile  # noqa: PLC0415

    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import store as store_mod  # noqa: PLC0415

    store_mod.Store = lambda *args: None  # no HA storage: nothing is saved here

    class Hass:  # just what the store touches
        config = types.SimpleNamespace(path=lambda *p: str(pathlib.Path(tmp, *p)))

        async def async_add_executor_job(self, fn, *args):
            return await asyncio.to_thread(fn, *args)

    async def scenario():
        st = store_mod.RecipeStore(Hass())
        st.root = pathlib.Path(tmp) / "recipes"
        st._schedule_save = lambda: None
        out = {}
        for rid, title in (("aaaa", "Soup"), ("bbbb", "Cake"), ("cccc", "Pie")):
            st.recipes[rid] = {"id": rid, "title": title, "folder": f"{title.lower()}-{rid}"}
            (st.root / st.recipes[rid]["folder"]).mkdir(parents=True)
        go, held = asyncio.Event(), asyncio.Event()

        async def reading():  # the pipeline on Soup: holds its lock until told to stop
            async with st.media_lock("aaaa"):
                held.set()
                await go.wait()
                out["write after delete"] = (st.root / "soup-aaaa").is_dir()

        task = asyncio.create_task(reading())
        await held.wait()
        async with asyncio.timeout(1):
            async with st.media_lock("bbbb"):  # a photo on Cake
                out["other recipe waits"] = False
        out["busy"] = (st._locks.busy("aaaa"), st._locks.busy("bbbb"))
        st.recipes["aaaa"]["title"] = "Tomato soup"
        await asyncio.wait_for(st.async_rename_media("aaaa"), 1)
        out["rename while busy waits"] = sorted(p.name for p in st.root.iterdir())
        st.recipes["bbbb"]["title"] = "Apple cake"
        await st.async_rename_media("bbbb")
        out["rename when free"] = st.recipes["bbbb"]["folder"]
        await asyncio.wait_for(st.async_delete("aaaa"), 1)
        out["deleted at once"] = "aaaa" in st.recipes
        go.set()
        await task
        await st.async_delete("cccc")
        await st.async_delete("cccc")  # twice: nothing happens
        out["after"] = (sorted(p.name for p in st.root.iterdir()), len(st._locks), st._deleted)

        # The same recipe still waits for itself; the rename waits for the last holder.
        order = []

        async def hold(name, pause):
            async with st.media_lock("bbbb"):
                order.append(name)
                await asyncio.sleep(pause)
                st.recipes["bbbb"]["title"] = f"Cake {name}"

        await asyncio.gather(hold("first", 0.05), hold("second", 0))
        out["same recipe in turn"] = (order, st.recipes["bbbb"]["folder"], sorted(p.name for p in st.root.iterdir()))
        return out

    with tempfile.TemporaryDirectory() as tmp:
        got = asyncio.run(scenario())
    yield "lock: another recipe does not wait", got["other recipe waits"], False
    yield "lock: busy is per recipe", got["busy"], (True, False)
    yield "lock: rename of a busy folder is left for later", got["rename while busy waits"], ["cake-bbbb", "pie-cccc", "soup-aaaa"]
    yield "lock: rename of a free folder at once", got["rename when free"], "apple-cake-bbbb"
    yield "lock: delete does not wait for the reading", got["deleted at once"], False
    yield "lock: the reading still has its folder", got["write after delete"], True
    yield "lock: no orphan folder, no leftovers", got["after"], (["apple-cake-bbbb"], 0, {})
    yield "lock: same recipe in turn, renamed by the last", got["same recipe in turn"], (["first", "second"], "cake-second-bbbb", ["cake-second-bbbb"])


def pantry_cases():
    """Which ingredients are pantry staples (pantry.py)."""
    pantry = pure_package("pantry")
    staples = pantry.DEFAULT_STAPLES
    yes = ["salt", "Sea salt", "flaky sea salt", "freshly ground black pepper", "pepper", "salt and pepper",
           "salt & freshly cracked pepper", "extra virgin olive oil", "oil for frying", "neutral oil (or butter)",
           "olive oil, divided", "warm water", "salt to taste", "vers gemalen zwarte peper", "peper en zout", "olijfolie"]
    no = ["bell pepper", "red bell peppers", "peppers", "cayenne pepper", "Sichuan peppercorns", "pepper flakes",
          "sesame oil", "chili oil", "oil or butter", "salted butter", "coconut water", "rode peper",
          "hot pepper", "fresh pepper", "salt and vinegar", ""]
    yield "staples", [n for n in yes if not pantry.is_staple(n, staples)], []
    yield "not staples", [n for n in no if pantry.is_staple(n, staples)], []
    yield "a counted pepper is the vegetable", \
        [pantry.staple_item({"name": "pepper", "qty": q, "unit": u}, staples) for q, u in ((1, None), (1, "tsp"), (None, None))], \
        [False, True, True]
    yield "your own list counts", pantry.is_staple("soy sauce", ["Soy Sauce"]), True
    yield "typed list is cleaned", pantry.clean_list(["  Salt ", "", "salt", "Soy  sauce"]), ["salt", "soy sauce"]


def check_cases():
    """The "Check this" flag (check.py)."""
    check = pure_package("check")

    def item(name, qty=None, unit=None, note=None, original=None):
        return {"name": name, "qty": qty, "qty_max": None, "unit": unit, "note": note, "original": original}

    def recipe(*items, steps=({"text": "Mix."},), servings=2, group=None, **more):
        return {"status": "ready", "servings": servings, "steps": list(steps),
                "ingredient_groups": [{"name": group, "items": list(items)}], **more}

    def texts(r, staples=()):
        return check.open_problems(r, list(staples))

    fine = [item("flour", 200, "g"), item("salt", note="to taste"), item("salt and pepper"), item("oil for frying"),
            item("coriander", note="for garnish"), item("juice of 1 lemon"), item("a handful of spinach"),
            item("basil", unit="pinch"), item("koriander", note="ter garnering"), item("ice cubes"), item("sesame seeds to serve")]
    yield "nothing to check", texts(recipe(*fine)), []
    yield "no amounts wanted under toppings", texts(recipe(item("spring onion"), group="Toppings")), []
    yield "a missing amount", texts(recipe(item("rice"), item("eggs"))), ["No amount for rice, eggs"]
    yield "no steps, no servings", texts(recipe(item("rice", 1, "cup"), steps=(), servings=None)), ["No steps", "No number of servings"]
    yield "servings in words count", texts(recipe(item("rice", 1, "cup"), servings=None, servings_text="12 cookies")), []
    yield "no ingredients", texts(recipe()), ["No ingredients"]
    yield "not while it is being read", texts({"status": "processing"}), []
    yield "your own staples need no amount", texts(recipe(item("soy sauce")), ["soy sauce"]), []

    differs = recipe(item("rice", 1, "cup"), source_check=["Missing: 2 eggs", "Time missing: 25 min in “Bake”"])
    yield "differs from the source", texts(differs), ["Differs from the source: Missing: 2 eggs; Time missing: 25 min in “Bake”"]
    check.dismiss(differs, [])
    yield "it's fine for that too", texts(differs), []
    differs["source_check"].append("Amount changed: 200 g tofu became 100 g")
    yield "a new difference brings it back", len(texts(differs)), 1

    part = recipe(item("rice", 1, "cup"), unheard=["0:50-1:40"])
    yield "part of the video not heard", texts(part), ["No speech heard at 0:50-1:40 in the video: something may be missing"]
    check.dismiss(part, [])
    yield "it's fine for that part", texts(part), []

    own = recipe(item("rice", 1, "cup"), steps_check=True)
    yield "steps the AI made up", texts(own), ["The post doesn't say how to cook it: the AI wrote these steps itself"]
    check.dismiss(own, [])
    yield "it's fine for made-up steps", texts(own), []

    r = recipe(item("rice"), servings=None)
    check.dismiss(r, [])
    yield "it's fine: gone", texts(r), []
    r["ingredient_groups"][0]["items"][0]["qty"] = 200
    yield "stays gone when part is repaired", texts(r), []
    r["ingredient_groups"][0]["items"].append(item("tofu"))
    yield "a new problem comes back alone: what was fine stays fine", texts(r), ["No amount for tofu"]
    check.dismiss(r, [], ["amount:tofu"])
    yield "fine for one problem", [texts(r), r["check_ok"]], [[], ["amount:rice", "servings", "amount:tofu"]]
    many = recipe(item("rice"), item("beans"), servings=None)
    check.dismiss(many, [], ["amount:rice"])
    yield "the others stay", texts(many), ["No amount for beans", "No number of servings"]

    def refused(value):
        try:
            return check.clean_keys(value) and False
        except ValueError:
            return True
    yield "bad keys refused", [refused(v) for v in ("yes", [1], [""], ["x" * 1001], ["servings"])], [True, True, True, True, False]


def crosscheck_cases():
    """The steps against the ingredient list and against themselves (crosscheck.py). Mostly what must NOT be flagged."""
    check = pure_package("check")
    parse = pure_package("parser").parse_ingredient

    def recipe(groups, *steps, servings=4, **more):
        groups = groups if isinstance(groups, dict) else {None: groups}
        return {"status": "ready", "servings": servings, "title": more.pop("title", "Dish"),
                "steps": [s if isinstance(s, dict) else {"text": s} for s in steps],
                "ingredient_groups": [{"name": n, "items": [parse(line) for line in lines]} for n, lines in groups.items()], **more}

    def texts(r, staples=()):
        return check.open_problems(r, list(staples))

    base = ["200 g red lentils", "1 onion", "2 carrots", "400 ml coconut milk"]
    cook = "Fry the onion and carrots, add the lentils and coconut milk and simmer for 20 minutes."
    yield "all used", texts(recipe(base, cook)), []

    # listed, but no step uses it
    yield "an ingredient no step uses", texts(recipe([*base, "300 g kale", "1 can white beans"], cook)), ["No step uses kale, white beans"]
    quiet = {
        "plurals, both ways": (["2 tomatoes", "1 egg", "3 cherries", "200 g mushroom", "1 onion"], "Fry the tomato, eggs, cherry, mushrooms and onions."),
        "British and American": (["1 aubergine", "2 courgettes", "10 g coriander", "4 spring onions", "200 g prawns"], "Grill the eggplant, zucchini, cilantro, scallions and shrimp."),
        "pasta by its shape": (["400 g rigatoni", "2 onions", "200 g cream"], "Cook the pasta. Fry the onions and add the cream."),
        "only half the name": (["2 tbsp Korean chili flakes", "500 g boneless chicken thighs", "1 tbsp dark soy sauce"], "Toss the chicken with the soy sauce and flakes."),
        "all ingredients": ([*base, "1 tsp mustard"], "Put all the ingredients in a pot and simmer."),
        "everything": ([*base, "100 g cheddar"], "Fry the onion and carrots. Layer everything in a dish."),
        "the spices": ([*base, "2 tsp ground cumin", "1 tsp turmeric"], cook + " Stir in the spices."),
        "the herbs": ([*base, "10 g parsley", "10 g mint"], cook + " Scatter the herbs on top."),
        "the seeds": ([*base, "2 tbsp sesame seeds"], cook + " Finish with the seeds."),
        "a section by its name": ({"Curry": base, "Spice mix": ["2 tsp cumin", "1 tsp paprika"]}, cook + " Add the spice mix."),
        "a section by a word of it": ({None: base, "Tahini dressing": ["3 tbsp tahini", "1 lemon"]}, cook + " Drizzle with the dressing."),
        "to serve and optional": ([*base, "100 g rice, to serve", "10 g dill, optional"], cook),
        "a section to serve": ({"Curry": base, "To serve": ["200 g rice", "4 naan"]}, cook),
        "salt, water and oil": ([*base, "1 tsp salt", "2 tbsp olive oil", "100 ml water"], cook),
        "no amount wanted: something on the side": ([*base, "chili crisp for garnish"], cook),
        "steps that name nothing": (base, "Mix.", "Cook until done."),
        "Dutch": (["1 ui", "2 wortels", "400 ml kokosmelk", "200 g rode linzen"], "Snijd de ui en de wortel. Voeg de linzen en de kokosmelk toe."),
        "Dutch, all of it": (["1 ui", "2 wortels", "200 g tofu"], "Doe alle ingrediënten in een kom en meng."),
    }
    for name, (items, *steps) in quiet.items():
        yield f"used: {name}", texts(recipe(items, *steps)), []
    linked = recipe([*base, "1 tbsp gochujang"], {"text": cook + " Stir in the red paste.", "uses": [{"as": "red paste", "group": None, "name": "gochujang"}]})
    yield "used: linked by the reading", texts(linked), []
    yield "used: in a tip", texts(recipe([*base, "1 lime"], {"text": cook, "tip": "Lime is nice with it."})), []
    yield "your own staples", texts(recipe([*base, "1 tsp mustard"], cook), ["mustard"]), []

    # used, but not in the list
    yield "a step uses more than the list", texts(recipe(base, cook, "Stir in the tomato paste and 2 tbsp honey.")), \
        ["Step 2 uses tomato paste, which is not in the list", "Step 2 uses honey, which is not in the list"]
    yield "Dutch, not in the list", texts(recipe(["1 ui", "2 wortels"], "Bak de ui en de wortels met de knoflook.")), ["Step 1 uses knoflook, which is not in the list"]
    for name, step in {
        "to serve with": "Serve with rice and lemon.", "if you like": "Add some honey if you like.", "or": "Fry it in butter or ghee.", "such as": "Top with herbs such as dill.",
        "a rice cooker": "Put it in the rice cooker.", "as thick as": "Whisk to the thickness of beaten egg.", "another word for it": "Pour in the coconut milk and the vegetables.",
        "optional": "Optionally add feta.", "Dutch or": "Voeg wat boter of ghee toe.",
    }.items():
        yield f"not missing: {name}", texts(recipe(base, cook, step)), []

    # amounts
    yield "too many teaspoons", texts(recipe([*base, "12 tsp cumin"], cook + " Add the cumin.")), ["12 tsp cumin is a lot"]
    yield "a pint of lemon juice", texts(recipe([*base, "0.5 l lemon juice"], cook + " Add the lemon juice.")), ["0.5 l lemon juice is a lot"]
    yield "not odd", texts(recipe([*base, "4 tsp cumin", "6 tsp sugar", "5 tsp fresh thyme leaves", "2 tbsp paprika", "1 l stock"],
                                  cook + " Add the cumin, sugar, thyme, paprika and stock.")), []
    yield "a big pot may have more", texts(recipe([*base, "8 tsp cumin"], cook + " Add the cumin.", servings=16)), []
    yield "a step uses more than there is", texts(recipe(["200 g flour", "2 eggs"], "Mix 300 g flour with the eggs.")), ["Step 1 uses 300 g flour, the list has 200 g"]
    for name, items, step in (
        ("part of it", ["200 g flour", "2 eggs"], "Mix 150 g flour with the eggs."),
        ("the same in another unit", ["1 kg flour", "2 eggs"], "Mix 1000 g flour with the eggs."),
        ("spoons and ml", ["30 ml soy sauce", "2 eggs"], "Beat the eggs with 2 tbsp soy sauce."),
        ("can't compare", ["2 onions", "2 eggs"], "Fry 150 g onions, add the eggs."),
        ("two of them together", ["100 g butter", "50 g butter", "2 eggs"], "Beat 150 g butter with the eggs."),
        ("another thing", ["50 g butter", "400 g butter beans"], "Fry 400 g butter beans in the butter."),
        ("staple without an amount", ["salt", "2 eggs"], "Beat the eggs with 1 tsp salt."),
    ):
        yield f"amount in a step: {name}", texts(recipe(items, step)), []

    # the steps themselves
    yield "°C and °F apart", texts(recipe(base, cook, "Bake at 180 °C (400 °F).")), ["Step 2: 180 °C and 400 °F are not the same"]
    yield "°C and °F rounded", texts(recipe(base, cook, "Bake at 180 °C (350 °F), then at 220°C (425°F).", "Heat to 74 °C (165 °F).")), []
    yield "too hot", texts(recipe(base, cook, "Bake at 400 °C.")), ["Step 2: 400 °C is too hot for an oven"]
    yield "a pizza oven", texts(recipe(base, cook, "Bake at 250-300 °C.")), []
    yield "stops in the middle", texts(recipe(base, cook, "Take the pan off the heat and")), ["Step 2 stops in the middle"]
    yield "no full stop is fine", texts(recipe(base, cook, "Season to taste", "Serve hot 😋", "Enjoy (warm)")), []
    yield "a timer that is not in the text", texts(recipe(base, {"text": cook, "timers": [{"seconds": 7200}]})), ["Step 1 has a timer of 2 h, the text says 20 min"]
    for name, text, seconds in (("a range", "Fry the onion and carrots with the lentils and coconut milk for 8-10 minutes.", 600), ("your own", cook, 300), ("the sum", cook + " Rest 5 min.", 1500),
                                ("no time in the text", "Fry the onion, carrots, lentils and coconut milk.", 300)):
        yield f"timer: {name}", texts(recipe(base, {"text": text, "timers": [{"seconds": seconds}], "manual_timers": name == "your own"})), []
    twice = "Cover the pan and let it simmer over low heat until the lentils are soft."
    yield "a step twice", texts(recipe(base, cook, twice, twice)), ["Step 3 says the same as step 2"]
    yield "alike, not the same", texts(recipe(base, cook, "Cover with a towel and let the dough rest for 30 minutes.", "Knead again, cover and let it rest for another 30 minutes.")), []
    yield "a step longer than the total", texts(recipe(base, cook, "Leave it in the fridge for 4 hours.", total_min=50)), ["Step 2 alone takes 4 h, the recipe says 50 min in total"]
    yield "the shortest way counts", texts(recipe(base, cook, "Leave it overnight, or 30 minutes in the freezer.", total_min=60)), []
    yield "keeps for days", texts(recipe(base, cook, "It keeps 3 to 4 days in the fridge.", total_min=30)), []

    yield "fine stays fine when a step moves", *((lambda r: (check.dismiss(r, []), r["steps"].insert(0, {"text": "Heat the oven."}), texts(r))[-1])(
        recipe(["200 g flour", "2 eggs"], "Mix 300 g flour with the eggs. Bake at 180 °C (400 °F).")), [])
    changed = {**recipe([*base, "300 g kale"], cook), "id": "one"}
    first = texts(changed)
    changed["steps"][0]["text"] += " Stir in the kale."
    yield "worked out again after a change", [first, texts(changed)], [["No step uses kale"], []]


def suggest_cases():
    """What a flagged thing could be instead (suggest.py)."""
    suggest, check, edit = pure_package("suggest"), pure_package("check"), pure_package("edit")
    parse = pure_package("parser").parse_ingredient

    def recipe(lines, *steps, servings=4, **more):
        return {"status": "ready", "servings": servings, "title": "Stew", "steps": [{"text": s} for s in steps],
                "ingredient_groups": [{"name": None, "items": [parse(line) for line in lines]}], **more}

    def ideas(r, source=None, **debug):
        return [[f["kind"], [(s["from"], s["do"]) for s in f["suggest"]]] for f in suggest.fixes(r, [], suggest.sources_of({"caption": source, **debug}))]

    def amounts(name, text):
        r = recipe([name, "2 onions", "1 tsp black pepper", "50 g butter"], "Mix.")
        return [f["said"] for f in suggest.find_amounts(r, 0, 0, suggest.sources_of({"caption": text}))]

    for name, text, want in (
        ("red lentils", "Ingredients: 200 g red lentils, 2 onions", ["200 g"]),
        ("red lentils", "2 onions 1 1/2 cups red lentils 1 tsp salt", ["1 1/2 cups"]),
        ("red lentils", "onions, sliced1 1/2 cups red lentils1 tsp salt", ["1 1/2 cups"]),
        ("red lentils", "Now add two cups of red lentils and stir", ["two cups"]),
        ("red lentils", "Onions - 2 Red lentils - 200g Salt", ["200g"]),
        ("rice", "Rice (1 cup)", ["1 cup"]),
        ("rice", "Chili 3 tsp Rice - 1 cup", ["1 cup"]),
        ("lentils", "¹⁄₂ cup lentils", ["1/2 cup"]),
        ("eggs", "beat 3 eggs", ["3"]),
        ("rode linzen", "200 gram rode linzen en 1 ui", ["200 gram"]),
        ("red lentils", "Red lentils are great. Simmer 20 minutes.", []),
        ("coconut", "400 ml coconut milk", []),
        ("beans", "Serves 4 people. Beans!", []),
        ("pepper", "1 tsp black pepper", []),
        ("beans", "cook for 5 min beans first", []),
    ):
        yield f"amount in the source: {text}", amounts(name, text), want
    servings = lambda text: [f["servings"] for f in suggest.find_servings(suggest.sources_of({"caption": text}))]
    yield "servings in the source", [servings(t) for t in ("Serves 4!", "Dinner voor 2 personen", "Servings: 6", "12 porties", "Servings: unknown (est. 2)", "voor 20 minuten", "makes 200 g")], \
        [[4], [2], [6], [12], [], [], []]
    yield "a whole web page is no source", suggest.sources_of({"input_text": "<html>" + "x" * 50, "caption": "y" * 30000, "transcript": " "}), []

    r = recipe(["red lentils", "2 onions"], "Fry the onions. Add 200 g lentils.")
    yield "amount: from the source first, then the step", ideas(r, "250 g red lentils"), [["amount", [
        ("source", {"line": "250 g red lentils", "group": 0, "item": 0}), ("recipe", {"line": "200 g red lentils", "group": 0, "item": 0})]]]
    silent = suggest.fixes(recipe(["red lentils", "2 onions"], "Fry the onions and lentils."), [], [("The post", "Lentils! Comment STEW for the recipe")])[0]
    yield "the source never says it", [silent["info"], silent["suggest"], silent["estimate"]], ["The post doesn't say how much.", [], True]
    unsaved = suggest.fixes(recipe(["red lentils", "2 onions"], "Fry the onions and lentils."), [], [])[0]
    yield "nothing saved to look in", unsaved["info"], "The source text is not saved, so it can't be looked up there."

    pinch = recipe(["12 tsp cumin", "2 onions"], "Fry the onions with the cumin.")
    yield "½ read as 12", ideas(pinch), [["odd_amount", [("recipe", {"line": "½ tsp cumin", "group": 0, "item": 0})]]]
    yield "the source is right", ideas(pinch, "1/2 tsp cumin"), [["odd_amount", [("source", {"line": "1/2 tsp cumin", "group": 0, "item": 0})]]]
    both = suggest.fixes(pinch, [], [("The post", "12 tsp cumin")])[0]
    yield "the source has it wrong too", [both["info"], both["suggest"][0]["do"]["line"]], ["The post says “12 tsp cumin” too, so the mistake is probably there.", "½ tsp cumin"]

    used = recipe(["200 g red lentils", "2 onions", "300 g kale"], "Fry the onions. Add the lentils.")
    yield "a sentence of the source as a step", ideas(used, "300 g kale, chopped\nFry the onions. Add the lentils. Stir in the kale and cook until soft."), \
        [["unused", [("source", {"newstep": "Stir in the kale and cook until soft."})]]]
    yield "used but not listed: amount in the step", ideas(recipe(["2 onions"], "Fry the onions with 2 tbsp honey.")), [["unlisted", [("recipe", {"add": "2 tbsp honey", "group": 0})]]]
    yield "used but not listed: no amount anywhere", ideas(recipe(["2 onions"], "Fry the onions with the honey.")), [["unlisted", [("recipe", {"add": "honey", "group": 0})]]]
    yield "°F wins when the source says it", ideas(recipe(["2 onions"], "Bake the onions at 180 °C (400 °F)."), "bake at 400°F"), [["temperature", [
        ("source", {"step": 0, "find": "180 °C (400 °F)", "put": "200 °C (400 °F)"}), ("recipe", {"step": 0, "find": "180 °C (400 °F)", "put": "180 °C (350 °F)"})]]]
    yield "cut off: the source goes on", ideas(recipe(["2 onions"], "Fry the onions until golden and"), "Fry the onions until golden and sweet. Serve."), \
        [["cut_off", [("source", {"step": 0, "find": "onions until golden and", "put": "onions until golden and sweet."})]]]
    yield "total time", ideas(recipe(["2 onions"], "Fry the onions.", "Chill for 4 hours.", total_min=50)), [["total_time", [("recipe", {"total_min": 290})]]]
    yield "step against list", ideas(recipe(["200 g flour", "2 eggs"], "Mix 300 g flour with the eggs.")), [["step_amount", [
        ("recipe", {"line": "300 g flour", "group": 0, "item": 0}), ("recipe", {"step": 0, "find": "300 g", "put": "200 g"})]]]
    told = recipe(["200 g flour", "2 eggs", "1 tsp salt"], "Mix the flour, eggs and salt.", source_check=["Missing: 50 g sugar", "Time missing: 25 min in “Bake”", "Amount changed: 250 g flour became 200 g"],
                  amount_check=["salt: 1 tsp (AI read 5 g)"])
    yield "what the reading reported", ideas(told), [["source", [("source", {"add": "50 g sugar", "group": 0})]], ["source", []],
        ["source", [("source", {"line": "250 g flour", "group": 0, "item": 0})]], ["reread", [("recipe", {"line": "5 g salt", "group": 0, "item": 2})]]]
    many = recipe(["200 g lentils", "2 onions", "1 carrot", "300 g kale", "100 g feta"], "Fry the onions, carrot and lentils.")
    yield "unused ones go together, with all their keys", [(f["what"], f["keys"]) for f in suggest.fixes(many, [], [])], [("kale, feta", ["unused:kale", "unused:feta"])]
    yield "every kind that can be flagged is one the sheet knows or tells", set(suggest._BUILD) >= {"amount", "servings", "odd_amount", "unused", "unlisted", "step_amount", "temperature", "timer", "cut_off", "double", "total_time"}, True

    # the AI's estimate: asked in one go, checked before it is shown
    ask = recipe(["red lentils", "smoked paprika", "2 onions", "300 g kale"], "Fry the onions with the paprika. Add the lentils and stock.", servings=None)
    fixes = suggest.fixes(ask, [], [])
    prompt = suggest.estimate_prompt(ask, fixes)
    yield "estimate: the questions", prompt.split("QUESTIONS\n")[1], "1. How much red lentils?\n2. How much smoked paprika?\n3. How many servings?\n4. A step that uses: kale"
    answer = lambda text: [(k, s["from"], s["do"]) for k, s in suggest.estimates(ask, fixes, text).items()]
    yield "estimate: the answers", answer('```json\n{"1": [200, "g"], "2": [1.5, "tsp"], "3": 4, "4": "Stir in the kale and cook until soft."}\n```'), [
        ("amount:red lentils", "estimate", {"line": "200 g red lentils", "group": 0, "item": 0}), ("amount:smoked paprika", "estimate", {"line": "1½ tsp smoked paprika", "group": 0, "item": 1}),
        ("servings", "estimate", {"servings": 4}), ("unused:kale", "estimate", {"newstep": "Stir in the kale and cook until soft."})]
    yield "estimate: nonsense is left out", answer('{"1": [200, "buckets"], "2": [12, "tsp"], "3": 400, "4": 5, "9": [1, "g"]}'), []
    yield "estimate: no answer", [answer(t) for t in ("Sorry, no.", "[]", "{", '{"1": null}')], [[]] * 4

    # saving from the guided flow
    now = "2026-12-30T10:00:00+00:00"
    read = recipe(["200 g flour"], "Mix.", total_min=20, tags=["Main", "Quick"], source_check=["Missing: 50 g sugar"])
    changes = edit.clean_changes({"total_min": 290.0, "ingredient_groups": [{"items": [{"line": "250 g flour"}]}]})
    guided, full = edit.mark_edit(read, changes, now, guided=True), edit.mark_edit(read, changes, now)
    yield "guided: what is not dealt with stays flagged", ["source_check" in guided, full["source_check"]], [False, []]
    yield "guided: an edit like any other", [guided["edited"], guided["versions"]["original"]["total_min"], guided["total_min"]], [now, 20, 290]
    yield "longer than 30 minutes is not Quick", guided["tags"], ["Main"]

    def refused(value):
        try:
            return edit.clean_changes({"total_min": value}) and False
        except ValueError:
            return True
    yield "bad total time refused", [refused(v) for v in ("50", 0, -5, 10**6, None, 45)], [True, True, True, True, False, False]


def method_cases():
    """Does a post say how to cook it, or only what goes in? (method.py)"""
    method = pure_package("method")
    only_list = ("Cheesy potatoes, full recipe in bio! For the onions: 3 lbs yellow onions 4 tbsp olive oil 2 tbsp water, plus "
                 "more for deglazing 4 garlic cloves, minced 1/2 tsp thyme, finely chopped 12 oz diced bacon 2 tbsp brown sugar "
                 "1 tbsp spice mix 1 cup stir-fry sauce. Serve with toast. #dip #recipe")
    dutch_list = "Curry\n* 2 el gember, geraspt\n* 400 ml kokosmelk\n* 1 ui, gesneden\n* 100 g sla\nBereidingstijd: 30 min"
    english = "200 g tofu, 1 tbsp oil. Fry the tofu until crisp, add the sauce and simmer for 5 minutes."
    dutch = "Snijd de ui, bak hem 5 minuten en voeg de kokosmelk toe. 400 ml kokosmelk"
    yield "an ingredient list is no method", [method.explains(only_list), method.explains(dutch_list)], [False, False]
    yield "a method, English and Dutch", [method.explains(english), method.explains(dutch)], [True, True]
    yield "the caption and your own note count together", method.explains("Fry the onion.", None, "Add water and simmer."), True
    yield "nothing to read", method.explains(None, ""), False
    padding = " So good, save this one for the weekend and tell me what you think of it below!" * 3
    full = "200 g tofu, 1 tbsp oil, 2 tsp soy sauce. Fry the tofu, add the sauce and simmer. " + padding * 2
    yield "listen: amounts but no method", method.needs_listening(only_list + padding), True
    yield "listen: a method but no amounts", method.needs_listening("Fry the tofu, add sauce and simmer." + padding * 2), True
    yield "listen: a short caption", method.needs_listening(full[:100]), True
    yield "don't listen: amounts and a method", method.needs_listening(full), False
    yield "don't listen: your own note has the method", method.needs_listening(only_list + padding, "Fry, add water, simmer."), False
    steps = [{"text": "Slice and fry the onions."}, {"text": "Add the sauce and bake 30 min."}]
    french = [{"text": "Émincer les oignons et les faire revenir."}, {"text": "Enfourner 30 minutes."}]
    yield "steps without a source for them", method.steps_made_up(only_list, steps), True
    yield "steps from the source", method.steps_made_up(english, steps), False
    yield "two instructions in the source: no warning", method.steps_made_up("Just fry it and add sauce", steps), False
    yield "a language it doesn't know: no warning", method.steps_made_up("3 oignons, 200 g de fromage", french), False
    yield "no steps: that is 'No steps'", method.steps_made_up(only_list, []), False


def sound_cases():
    """Long videos go to speech-to-text in pieces (video.cut_times, pipeline._listen)."""
    from homeassistant.components import stt  # noqa: PLC0415

    from custom_components.recipes.pipeline import RecipeProcessor  # noqa: PLC0415

    video = pure_package("video")
    loud = lambda seconds: [100.0] * (seconds * 10)  # noqa: E731
    yield "a short video stays whole", [video.cut_times(loud(55)), video.cut_times([])], [[], []]
    talk = loud(121)
    talk[430:434] = [5.0] * 4  # a pause at 43 s
    talk[900:904] = [5.0] * 4  # and at 90 s
    yield "cut at the pauses", [round(c) for c in video.cut_times(talk)], [43, 90]
    talk[470] = 0.0  # one quiet instant is no pause
    yield "a click is no pause", round(video.cut_times(talk)[0]), 43
    edges = [0, *video.cut_times(loud(480)), 480]
    yield "never longer than the service takes", max(b - a for a, b in zip(edges, edges[1:])) <= 55, True

    class Engine:
        def __init__(self, *answers):
            self.answers = list(answers)

        async def internal_async_process_audio_stream(self, metadata, stream):
            async for _ in stream:
                pass
            answer = self.answers.pop(0)
            if answer is None:
                raise RuntimeError("busy")
            return stt.SpeechResult(answer or None, stt.SpeechResultState.SUCCESS if answer else stt.SpeechResultState.ERROR)

    def listen(engine, *ends):
        edges = [0, *ends]
        return asyncio.run(RecipeProcessor._listen(engine, None, [(a, b, b"x", []) for a, b in zip(edges, edges[1:])]))

    yield "the pieces become one text", listen(Engine("Fry it.", "Add water."), 50, 100)[:2], ("Fry it. Add water.", [])
    yield "a failed piece is tried again", listen(Engine("Fry it.", None, "Add water."), 50, 100)[:2], ("Fry it. Add water.", [])
    yield "a piece without speech is named", listen(Engine("Fry it.", None, "", "Done."), 50, 100, 121)[:2], ("Fry it. Done.", ["0:50-1:40"])
    yield "a short outro is not", listen(Engine("Fry it.", "", ""), 50, 56)[:2], ("Fry it.", [])
    yield "no speech at all", listen(Engine("", "", "", ""), 50, 100)[:2], (None, [])
    yield "one piece is tried once", listen(Engine(""), 30)[:2], (None, [])
    yield "every word gets a time, counted from its own piece", listen(Engine("Fry it.", "Add water."), 50, 100)[2], [0.0, 25.0, 50.0, 68.2]


def moment_cases():
    """Where in the video a step is explained (moments.py)."""
    moments = load("moments")
    yield "words are spread over the sound, not over the silence", \
        moments.word_times("aaa bbb", 10, 20, [9.0] * 20 + [0.0] * 60 + [9.0] * 20), [10.0, 18.0]
    yield "no loudness known: spread evenly", moments.word_times("aaa bbb ccc ddd", 0, 8, []), [0.0, 2.0, 4.0, 6.0]
    yield "equally loud all along: spread evenly", moments.word_times("aaa bbb", 0, 4, [100.0, 98.0, 99.0, 100.0]), [0.0, 2.0]
    yield "no words", moments.word_times(" ", 0, 8, [1.0]), []

    spoken = ("Hey guys welcome back. First press the tofu and tear it up. Then fry it in a pan until golden. "
              "Now mix the soy sauce with mirren and sugar. Toss it all together and enjoy.")
    times = [float(k) for k in range(len(spoken.split()))]  # a word per second

    def clips(*said, transcript=spoken, at=times, duration=40.0):
        steps = [{"text": "x", "said": {"from": s[0], "to": s[1]} if s else None} for s in said]
        moments.place(steps, transcript, at, duration)
        assert not any("said" in step for step in steps)
        return [(c["start"], c["end"]) if (c := step.get("clip")) else None for step in steps]

    press, fry = ("First press the tofu", "and tear it up."), ("then fry it in", "until golden")
    mix, toss = ("now mix the soy sauce", "mirren and sugar"), ("Toss it all together", "")
    yield "each step its own part, two seconds early", clips(press, fry, mix, toss), [(2.0, 13.0), (10.0, 21.0), (18.0, 30.0), (27.0, 40.0)]
    yield "a step the video doesn't talk about has none", clips(press, None, mix), [(2.0, 13.0), None, (18.0, 30.0)]
    yield "words that are not in the transcript: nothing made up", clips(("Bake it in the oven", "for 20 minutes")), [None]
    yield "one word copied differently is still found", clips(("Now mix the soya sauce with", "mirin and sugar")), [(18.0, 40.0)]
    yield "out of order in the video: that step has none", clips(press, toss, fry, mix), [(2.0, 13.0), None, (10.0, 21.0), (18.0, 30.0)]
    yield "words said twice: the next place after the step before", \
        clips(("add the salt now", ""), ("add the salt now", ""), transcript="add the salt now stir add the salt now", at=[float(k * 5) for k in range(9)], duration=60.0), [(0.0, 25.0), (23.0, 60.0)]
    yield "two common words are not a place", clips(("add the", ""), transcript="add the oil add the salt", at=[0.0, 1, 2, 3, 4, 5]), [None]
    yield "never past the end of the video", clips(toss, duration=30.0), [(27.0, 30.0)]
    yield "a video without a transcript", clips(press, transcript=None, at=[]), [None]
    yield "an older record without times", clips(press, at=None), [None]
    odd = [{"text": "x", "said": "First press the tofu"}, {"text": "y", "said": {"from": 3}}]
    moments.place(odd, spoken, times, 40.0)
    yield "an odd answer from the AI", odd, [{"text": "x"}, {"text": "y"}]

    edit = pure_package("edit")
    clip = {"start": 2.0, "end": 9.5}
    recipe = {"title": "A", "steps": [{"text": "Fry.", "timers": [], "clip": clip}]}
    sent = edit.clean_changes({"steps": [{"text": "Fry it.", "clip": {"start": 2, "end": 9.5}}, {"text": "Pasted.", "clip": {"start": 4, "end": 8}},
                                         {"text": "Odd.", "clip": {"start": "1", "end": True}}]})
    yield "an edited step keeps its part of the video, a step from another recipe doesn't", \
        [step.get("clip") for step in edit.mark_edit(recipe, sent, "t1")["steps"]], [clip, None, None]


PAGE = """<!DOCTYPE html><html><head><title>Soup</title><meta property="og:image" content="/og.jpg">
<script type="application/ld+json">{"@context": "https://schema.org", "@type": "Recipe", "name": "Soup",
"image": ["https://example.org/a.jpg"], "recipeIngredient": ["2 cups water", "1 pinch salt"],
"recipeInstructions": [{"@type": "HowToStep", "text": "Boil the water."}], "aggregateRating": {"ratingValue": 5},
"review": [{"reviewBody": "Lovely soup, made it twice."}], "nutrition": {"calories": "10 kcal"}}</script>
<script>var ads = 1;</script></head><body><h1>Soup</h1><p>Boil 2 cups of water for 10 minutes.</p></body></html>"""


def debuglog_cases():
    """debug.json keeps each text once and gives the same record back (debuglog.py)."""
    log = load("debuglog")
    rules, note = "RULES\n" + "x" * 50 + "\nSOURCE MATERIAL:\n", "\n\nIT DIFFERED: look again."

    def reading(**pieces):
        data = {"started": "t", "timings": {"ai": 1.0}, "errors": [], **pieces}
        data["material"] = log.material(data)
        prompt = rules + "\n\n".join(data["material"]) + "\nEND"
        data["ai"] = {"entity": "ai_task.x", "prompt": prompt, "output": "{}", "retry": {"prompt": prompt + note, "output": "{}"}}
        return data

    def roundtrip(data):
        return log.unpack(json.loads(json.dumps(log.pack(data))))

    web = reading(input_text=None, url="https://example.org", web_text="SCHEMA.ORG RECIPE (JSON-LD):\n{}", page_text="WEB PAGE TEXT (the same page…):\nBoil.")
    packed = log.pack(web)
    yield "debug: the material is not written", "material" in packed, False
    yield "debug: the prompt holds a mark instead of the material", (packed["ai"]["prompt_template"], packed["ai"]["prompt_holds"]), (rules + log.MARK + "\nEND", "material")
    yield "debug: the retry prompt is only the note", (packed["ai"]["retry"].get("prompt"), packed["ai"]["retry"]["prompt_after"]), (None, note)
    yield "debug: pack leaves its input alone", web["ai"]["prompt"].endswith("END") and "material" in web, True
    yield "debug: read back the same (web)", roundtrip(web), web
    video = reading(caption="2 eggs", transcript="spoken words", shared="https://tiktok.com/x")
    yield "debug: material order", log.material(video), ["SOCIAL MEDIA CAPTION:\n2 eggs", "SPEECH TRANSCRIPT OF THE VIDEO:\nspoken words"]
    yield "debug: read back the same (video)", roundtrip(video), video
    lean = {"web_text": "WEB PAGE TEXT:\nSoup", "material": ["WEB PAGE TEXT:\nSoup"],
            "ai": {"prepared": ["Soup", "Boil."], "prompt": "Extract ONE recipe\nSoup\n\nBoil.\n"}, "prepared": ["Soup", "Boil."]}
    packed = log.pack(lean)
    yield "debug: lean prompt holds the prepared material", (packed["ai"]["prompt_holds"], "prepared" in packed), ("prepared", False)
    yield "debug: read back the same (lean)", roundtrip(lean), {k: v for k, v in lean.items() if k != "prepared"}
    odd = {"web_text": "A", "material": ["A", "B"], "ai": {"prompt": "P A\n\nB"}}
    yield "debug: material that differs from its pieces is kept", (log.pack(odd)["material"], roundtrip(odd)), (["A", "B"], odd)
    old = {**reading(web_text="W"), "prepared": None}
    yield "debug: a file from before packing reads as it was", log.unpack(old), old
    marked = {"web_text": "W", "material": ["W"], "ai": {"prompt": f"{log.MARK} W"}}
    yield "debug: a prompt with the mark in it is kept whole", log.pack(marked)["ai"], marked["ai"]
    edited = {"web_text": "W", "material": ["W"], "ai": {"prompt": "my own prompt"}}
    yield "debug: an edited prompt without the material is kept whole", roundtrip(edited), edited
    small, lengths = log.cut({"a": "x" * 10, "b": {"c": ["y" * 5, "ok"]}, "n": 3}, 4)
    yield "debug: long texts cut", (small, lengths), ({"a": "xxxx", "b": {"c": ["yyyy", "ok"]}, "n": 3}, {"a": 10, "b.c.0": 5})
    yield "debug: pick one in full", [log.pick(web, "ai.retry.prompt") == web["ai"]["prompt"] + note, log.pick(web, "material.1"), log.pick(web, "material.7"), log.pick(web, "ai.x.y")], [True, web["page_text"], None, None]


def page_cases():
    """What a recipe keeps of a shared page, and the one-off slimming of older records (sources.py)."""
    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import sources  # noqa: PLC0415

    url = "https://example.org/soup"
    content = sources.content_from_html(PAGE, url)
    fields = sources.page_fields(PAGE, url)
    yield "page: slim JSON-LD, the page text and the photo", sorted(fields), ["page_body", "page_image", "page_jsonld"]
    yield "page: no reviews, ratings, nutrition or images kept", sorted(fields["page_jsonld"]), ["name", "recipeIngredient", "recipeInstructions"]
    page = sources.stored_page({"source": {"url": url}, **fields})
    yield "page: rebuilt as it was read", (page.text, page.page_text, page.image_url, page.canonical_url), (content.text, content.page_text, "https://example.org/a.jpg", url)
    yield "page: nothing for a social post", sources.page_fields(PAGE, "https://www.tiktok.com/@a/video/1"), {}
    plain = sources.page_fields(PAGE.replace("application/ld+json", "text/plain"), None)
    yield "page: without JSON-LD the page text", (sorted(plain), plain["page_text"].startswith("WEB PAGE TEXT:\nSoup\nBoil 2 cups")), (["page_image", "page_text"], True)
    yield "page: none kept", sources.stored_page({"source": {"url": url}}), None

    full = content.jsonld
    old = {"source": {"url": url, "platform": "web"}, "page_text": content.text, "page_jsonld": full, "page_body": content.page_text, "page_image": "i.jpg"}
    before = sources.stored_page(dict(old))
    yield "page: an old record is slimmed", (sources.slim_stored_page(old), sorted(old), "review" in old["page_jsonld"]), (True, ["page_body", "page_image", "page_jsonld", "source"], False)
    after = sources.stored_page(old)
    yield "page: and reads the same as before", (after.text, after.page_text, after.jsonld == sources.slim_jsonld(before.jsonld)), (before.text, before.page_text, True)
    yield "page: slimming twice changes nothing", sources.slim_stored_page(old), False
    social = {"source": {"url": "https://instagram.com/p/x", "platform": "instagram"}, "page_text": "SCHEMA.ORG", "page_image": "i.jpg"}
    yield "page: an old social post keeps none", (sources.slim_stored_page(social), sorted(social)), (True, ["source"])
    no_ld = {"source": {"url": url, "platform": "web"}, "page_text": "WEB PAGE TEXT:\nSoup"}
    yield "page: an old page without JSON-LD stays", (sources.slim_stored_page(no_ld), no_ld["page_text"]), (False, "WEB PAGE TEXT:\nSoup")


def payload_cases():
    """What a share keeps (pipeline.read_payload, run in an executor by the webhook)."""
    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import pipeline  # noqa: PLC0415

    def read(**payload):
        return pipeline.read_payload(payload)["fields"]

    canonical = PAGE.replace("<title>", '<link rel="canonical" href="https://example.org/soup"><title>')
    got = read(url="https://example.org/soup", text=canonical)
    yield "share: page with its link", (got["source"], got["shared"], "input_text" in got, sorted(k for k in got if k.startswith("page_"))), (
        {"url": "https://example.org/soup", "platform": "web"}, "https://example.org/soup", False, ["page_body", "page_image", "page_jsonld"])
    got = read(text=PAGE)
    yield "share: page without a link is read as a page", (sorted(got), got["page_jsonld"]["name"]), (["page_body", "page_image", "page_jsonld", "status"], "Soup")
    got = read(url="https://www.tiktok.com/@a/video/1", text=PAGE)
    yield "share: social post with a page keeps none of it", sorted(got), ["shared", "source", "status"]
    got = read(text="Soup\n" + "2 cups water\n" * 3000)
    yield "share: long text is capped", (len(got["input_text"]), len(got["shared"])), (pipeline.INPUT_TEXT_MAX, 6000)
    yield "share: a plain link", read(url="https://example.org/soup"), {"status": "queued", "shared": "https://example.org/soup", "source": {"url": "https://example.org/soup", "platform": "web"}}


def reread_cases():
    """The AI's amounts read again from its source lines (amounts.py). Lines made up for the test."""
    from custom_components.recipes import ai, amounts, check  # noqa: PLC0415

    def one(line, qty, unit, qty_max=None, name="x"):
        item = {"name": name, "qty": qty, "qty_max": qty_max, "unit": unit, "note": None, "original": None,
                "source_line": line}
        found = amounts.check([{"name": None, "items": [item]}])
        kind = found[0]["kind"] if found else None
        return kind, item.get("qty"), item.get("qty_max"), item.get("unit"), "source_line" in item

    yield "a teaspoon read as 5 tsp", one("1 tl suiker", 5, "tsp"), ("fixed", 1, None, "tsp", False)
    yield "an eighth read as a quarter", one("1/8 tl Sichuan peper", 0.25, "tsp"), ("fixed", 0.125, None, "tsp", False)
    yield "half a teaspoon as 5 g is too heavy", one("1/2 tl gember, geraspt", 5, "g"), ("fixed", 0.5, None, "tsp", False)
    yield "spoons back from grams, quietly", one("2 tsp garlic powder", 10, "g"), ("spoons", 2, None, "tsp", False)
    yield "spoons back from ml, quietly", one("4 tbsp olive oil", 60, "ml"), ("spoons", 4, None, "tbsp", False)
    yield "the unit the line names", one("2 stengels bosui", 2, "bunch"), ("fixed", 2, None, "stalk", False)
    yield "clove in the name is fine", one("3 garlic cloves", 3, "clove"), (None, 3, None, "clove", False)
    yield "an emoji in front", one("🧄 3 teentjes knoflook", 3, "clove"), (None, 3, None, "clove", False)
    yield "a dropped amount comes back", one("een snuf MSG", 0, None), ("fixed", 1, None, "pinch", False)
    yield "a handful in words", one("Handje basilicum", 1, "handful"), (None, 1, None, "handful", False)
    yield "no amount, none given", one("Handje basilicum", None, None), (None, None, None, None, False)
    yield "an amount the line doesn't have", one("Maldon sea salt", 2, "tsp"), ("not_in_line", 2, None, "tsp", False)
    yield "two cans of 400 g", one("2 x 400 g tomatenblokjes", 800, "g"), ("unit", 800, None, "g", False)
    yield "US mixed number", one("1-1/2 cups milk", 360, "ml"), (None, 360, None, "ml", False)
    yield "cups of flour in grams", one("1 cup flour", 120, "g"), (None, 120, None, "g", False)
    yield "ounces in grams", one("7 oz chicken thigh", 198, "g"), (None, 198, None, "g", False)
    yield "a stick of butter", one("1 stick butter", 113, "g"), ("unit", 113, None, "g", False)
    yield "two amounts in one line", one("1 tbsp plus 1 tsp sugar", 4, "tsp"), ("complex", 4, None, "tsp", False)
    yield "a Dutch range", one("1 à 2 rode pepers", 1, None, qty_max=2), (None, 1, 2, None, False)
    yield "a range with spoons", one("6-7 tbsp olive oil", 90, "ml"), ("spoons", 6, 7, "tbsp", False)

    # ½ written with raised and lowered digits and a fraction slash (Dutch captions)
    yield "a built-up half", one("¹⁄₂ tl gember geraspt", 0.5, "tsp"), (None, 0.5, None, "tsp", False)
    yield "a built-up eighth, read wrong", one("¹⁄₈  tl Sichuan peper", 0.25, "tsp"), ("fixed", 0.125, None, "tsp", False)
    yield "a built-up mixed number", one("1¹⁄₂ el sojasaus", 1.5, "tbsp"), (None, 1.5, None, "tbsp", False)
    yield "plain digits with a fraction slash", one("1⁄2 tl suiker", 0.5, "tsp"), (None, 0.5, None, "tsp", False)
    parser = pure_package("parser")
    yield "only fractions change", [parser.plain_fractions(x) for x in ("20 cm² deeg", "½ tl", "1/2 tl", "10²/₃ g")], ["20 cm² deeg", "½ tl", "1/2 tl", "10 2/3 g"]
    yield "Dutch spoons and written-out weights", [parser.metric_unit(x) for x in ("el", "TL", "eetlepels", "el.", "gram", "tbsp", "stengel", "teen", "", None)], \
        ["tbsp", "tsp", "tbsp", "tbsp", "g", "tbsp", "stengel", "teen", None, None]
    dutch = ai.normalize({"title": "T", "ingredient_groups": [{"items": [
        {"qty": 0.5, "unit": "tl", "name": "gember", "source_line": "¹⁄₂ tl gember geraspt"},
        {"qty": 4, "unit": "el", "name": "hoisin", "source_line": "4 el hoisin"},
        {"qty": 120, "unit": "ml", "name": "melk", "original": "¹⁄₂ cup"}]}]})
    yield "a Dutch reading keeps the app's spoons, without a flag", \
        [[(x["qty"], x["unit"], x["original"]) for x in dutch["ingredient_groups"][0]["items"]], dutch["amount_check"]], \
        [[(0.5, "tsp", None), (4, "tbsp", None), (120, "ml", "1/2 cup")], []]

    item = {"name": "rice", "qty": 200, "qty_max": None, "unit": "g", "note": None, "original": None}
    yield "no line: nothing to check", (amounts.check([{"items": [item]}]), item["qty"]), ([], 200)

    got = ai.normalize({"title": "T", "ingredient_groups": [{"name": None, "items": [
        {"qty": 5, "unit": "tsp", "name": "sugar", "source_line": "1 tl suiker"},
        {"qty": 30, "unit": "ml", "name": "soy sauce", "source_line": "2 el sojasaus"},
        {"qty": 2, "unit": "tsp", "name": "salt", "source_line": "Zeezout"},
    ]}]})
    items = got["ingredient_groups"][0]["items"]
    yield "normalize: items fixed, line gone", [(i["qty"], i["unit"], "source_line" in i) for i in items], \
        [(1, "tsp", False), (2, "tbsp", False), (2, "tsp", False)]
    yield "normalize: what shows in Check this", got["amount_check"], \
        ["sugar: 1 tsp (AI read 5 tsp)", "salt: 2 tsp is not in “Zeezout”"]
    yield "normalize: the log", [e["kind"] for e in got["amount_log"]], ["fixed", "spoons", "not_in_line"]
    recipe = {"status": "ready", "servings": 2, "steps": [{"text": "Mix."}],
              "ingredient_groups": got["ingredient_groups"], "amount_check": got["amount_check"]}
    yield "Check this", check.open_problems(recipe, []), \
        ["Amounts read again from the source line: sugar: 1 tsp (AI read 5 tsp); salt: 2 tsp is not in “Zeezout”"]
    check.dismiss(recipe, [])
    yield "it's fine", check.open_problems(recipe, []), []


def prep_cases():
    from custom_components.recipes import ai  # noqa: PLC0415

    got = ai.normalize({"prep": [
        "Chop the onion.",
        {"text": " Mix the sauce ", "uses": [{"as": "sauce", "name": "soy sauce"}, {"as": "x"}]},
        {"text": ""}, 5,
    ]})["prep"]
    assert got == [
        {"text": "Chop the onion."},
        {"text": "Mix the sauce", "uses": [{"as": "sauce", "group": None, "name": "soy sauce"}]},
    ], got
    assert ai.normalize({})["prep"] == []
    print("get ready first: ok")


def export_cases():
    export = pure_package("export")
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    item = lambda **kw: {"qty": None, "qty_max": None, "unit": None, "name": "x", "note": None, "original": None, **kw}
    steps = [
        {"text": "Fry.", "timers": [{"seconds": 60, "label": None}], "tip": "Hot pan", "label": "Pan",
         "uses": [{"as": "tofu", "group": None, "name": "tofu"}], "manual_timers": True, "new_field": 1},
        {"text": "Bake.", "timers": [], "label": "Oven", "alt": True},
    ]
    private = {key: "PRIVATE" for key in ("shared", "input_text", "page_text", "page_body", "page_jsonld", "page_image",
                                          "upload", "folder", "my_notes", "pipeline_notes", "error", "something_new")}
    recipe = {
        "id": "a1", "title": "Tofu", "status": "ready", "updated": "2026-12-09T10:00:00+00:00", "servings": 4,
        "servings_text": None, "total_min": 30, "tags": ["Main"], "week_added": "2026-12-09T12:00:00+00:00",
        "source": {"url": "https://example.com/tofu", "platform": "web", "author": "PRIVATE"},
        "media": {"image": "PRIVATE"}, "versions": {"original": "PRIVATE"},
        "ingredient_groups": [
            {"name": None, "items": [
                item(qty=200, unit="g", name="tofu", note="cubed", original="7 oz", source_line="PRIVATE"),
                item(qty=0.3333333333, qty_max=1.5, unit="tsp", name="chili flakes")]},
            {"name": "Sauce", "items": [item(name="salt"), item(qty=1, name="pepper"), {"name": "sesame oil"}]},
        ],
        "steps": steps, "prep": [{"text": "Cut.", "uses": [{"as": "tofu", "group": None, "name": "tofu"}], "x": "PRIVATE"}],
        **private,
    }
    before = json.dumps(recipe)
    got = export.recipe_data(recipe, ["salt", "pepper"], now=now)
    yield "get: the whole mapping", got, {
        "id": "a1", "title": "Tofu", "status": "ready", "updated": "2026-12-09T10:00:00+00:00", "servings": 4,
        "servings_text": None, "total_min": 30, "tags": ["Main"], "source_url": "https://example.com/tofu",
        "week_until": "2026-12-16T12:00:00+00:00", "check": ["No amount for sesame oil"],
        "ingredient_groups": [
            {"name": None, "items": [
                item(qty=200, unit="g", name="tofu", note="cubed", original="7 oz", staple=False),
                item(qty=0.3333333333, qty_max=1.5, unit="tsp", name="chili flakes", staple=False)]},
            {"name": "Sauce", "items": [
                item(name="salt", staple=True), item(qty=1, name="pepper", staple=False), item(name="sesame oil", staple=False)]},
        ],
        "steps": [{k: v for k, v in steps[0].items() if k not in ("manual_timers", "new_field")}, steps[1]],
        "prep": [{"text": "Cut.", "uses": [{"as": "tofu", "group": None, "name": "tofu"}]}],
    }
    yield "get: nothing private", "PRIVATE" in json.dumps(got), False
    yield "get: without steps", export.recipe_data(recipe, ["salt", "pepper"], include_steps=False, now=now), \
        {k: v for k, v in got.items() if k not in ("steps", "prep")}

    # change everything that can be changed in the answer: the recipe stays as it was
    def spoil(value):
        for child in list(value.values() if isinstance(value, dict) else value):
            if isinstance(child, (dict, list)):
                spoil(child)
        value.clear()

    spoil(export.recipe_data(recipe, ["salt", "pepper"], now=now))
    yield "get: only copies", json.dumps(recipe), before

    yield "get: an old or unread recipe", export.recipe_data({"id": "b2", "status": "queued"}, []), {
        "id": "b2", "title": None, "status": "queued", "updated": None, "servings": None, "servings_text": None,
        "total_min": None, "tags": [], "source_url": None, "week_until": None, "check": [],
        "ingredient_groups": [], "steps": [], "prep": [],
    }
    store = {rid: {"id": rid} for rid in ("a", "b", "c")}
    yield "get: order, doubles, unknown", export.by_ids(store, ["c", "zz", "a", "c", "zz", "yy"]), \
        ([{"id": "c"}, {"id": "a"}], ["zz", "yy"])
    week = [{"id": "late", "week_added": "2026-12-09T12:00:00+00:00"}, {"id": "off"},
            {"id": "gone", "week_added": "2026-12-03T12:00:00+00:00"}, {"id": "soon", "week_added": "2026-12-04T12:00:00+00:00"}]
    yield "get: this week, soonest first", [r["id"] for r in export.on_this_week(week, now)], ["soon", "late"]
    yield "get: nothing this week", export.on_this_week([{"id": "off"}], now), []


def ah_cases():
    """Albert Heijn: the download, pack sizes, search (ah_products.py), matching and packs (ah_match.py).
    Only the invented products of dev/fixtures/ah.json."""
    products, match = pure_package("ah_products"), pure_package("ah_match")
    raw = (GOLDEN.parent / "fixtures" / "ah.json").read_bytes()
    shelf = products.read_products(raw, 20)
    index = products.Index(shelf)
    yield "ah: a product", shelf[0], [900001, "Proef Gele uien", "3 stuks", 0.95]
    yield "ah: only the AH shop", len(shelf), 42

    def refused(data, minimum=1):
        try:
            products.read_products(data, minimum)
        except ValueError:
            return True
        return False

    yield "ah: a bad download is refused", [refused(raw, 5000), refused(raw[:900]), refused(b"[]"), refused(b'{"a": 1}'), refused(b'[{"n": "ah", "d": null}]'),
                                            refused(b'[{"n": "ah", "d": [{"n": "x"}, 5, {"n": "y", "l": "nr7"}]}]')], [True] * 6

    size = lambda text: (lambda s: s and [s["kind"], s["amount"], s["packs"], s["about"], s["loose"]])(products.parse_size(text))
    for text, want in {
        "0,75 l": ["ml", 750, 1, False, False], "6 x 0,33 l": ["ml", 1980, 6, False, False], "ca. 700 g": ["g", 700, 1, True, False],
        "70 cl": ["ml", 700, 1, False, False], "50.4 g": ["g", 50.4, 1, False, False], "2 stuks": ["count", 2, 1, False, False],
        "per stuk": ["count", 1, 1, False, False], "per bosje": ["count", 1, 1, False, False], "los per kilo": ["g", 1000, 1, False, True],
        "per 100 gram": ["g", 100, 1, False, True], "1,5 kg": ["g", 1500, 1, False, False], "4X50 gr": ["g", 200, 4, False, False],
        "20 wasbeurten": None, "2 pers | 20 min": None, "per pakket": None, "2 + 1 stuks": None, "0 g": None, "": None, None: None,
    }.items():
        yield f"ah size: {text}", size(text), want

    names = lambda *terms: [index.get(pid)[1].removeprefix("Proef ") for pid in index.search(list(terms))]
    yield "ah search: the plain product first", names("knoflook")[0], "Knoflook"
    yield "ah search: plural and singular", [names(w)[0] for w in ("ui", "tomaat", "citroenen", "ei")], ["Gele uien", "Tomaten", "Citroen", "Scharreleieren"]
    yield "ah search: a compound is the thing, its first part is not", [names("rijst")[0], names("citroen")[0]], ["Basmatirijst", "Citroen"]
    yield "ah search: every word has to be there", names("rode ui"), ["Rode uien"]
    yield "ah search: written apart", names("basmati rijst"), ["Basmatirijst"]
    yield "ah search: a later word counts less", names("basilicum", "peterselie")[:2], ["Basilicum", "Peterselie"]
    yield "ah search: nothing", [names("kabeljauw"), names(""), names("%")], [[], [], []]
    many = products.Index([[i, f"Merk{i} kaas", "1 kg", 1.0] for i in range(1, 40)])
    yield "ah search: at most 12", len(many.search(["kaas"])), 12

    keys = [match.key_of(n) for n in ("Large Onions, chopped", "onion", "tomatoes", "fresh basil", "dried basil", "Teentjes knoflook", "cherries", "the")]
    yield "ah key", keys, ["onion", "onion", "tomato", "fresh basil", "dried basil", "teentje knoflook", "cherry", "the"]

    # saved matches: yours always win
    saved = {}
    yield "ah saved: the AI's", [match.remember(saved, "onion", 900001, "ai", True, ["ui"]), match.saved(saved, "onion", index)["product"]], [True, 900001]
    yield "ah saved: the AI may correct itself", [match.remember(saved, "onion", 900002, "ai"), saved["onion"]], \
        [True, {"product": 900002, "by": "ai", "sure": True, "words": ["ui"]}]
    match.remember(saved, "onion", None, "you")
    yield "ah saved: not at AH stays", [match.remember(saved, "onion", 900001, "ai"), match.saved(saved, "onion", index)["product"]], [False, None]
    match.remember(saved, "leek", 5, "you")
    yield "ah saved: a product that is gone", [match.saved(saved, "leek", index), match.remember(saved, "leek", 900001, "ai"), saved["leek"]["product"]], [None, False, 5]
    yield "ah saved: the AI's null is not kept", match.remember(saved, "water", None, "ai"), False

    # the AI's answers
    yield "ah words", match.read_words({"1": [" gele  ui ", 5, ""], "2": "prei", "3": [], "5": {}}, 5), [["gele ui"], ["prei"], [], None, None]
    yield "ah picks: only from its own shortlist", match.read_picks(
        {"1": [10, 1], "2": [10, 1], "3": None, "4": [30, 0], "5": ["30", True], "6": 30, "7": [True, 1], "8": []}, [[10], [20], [30], [30], [30], [30], [1], [1]]
    ), [(10, True), None, None, (30, False), (30, True), (30, False), None, None]
    yield "ah answer in a code block", match.parse_answer('```json\n{"1":null}\n```'), {"1": None}

    # amounts for the chosen servings
    item = lambda name, qty=None, unit=None, **kw: {"name": name, "qty": qty, "qty_max": None, "unit": unit, "note": None, "original": None, **kw}

    def used(*items, servings=4, base=4, group=None):
        recipe = {"updated": "now", "servings": base, "ingredient_groups": [{"name": group, "items": list(items)}]}
        return match.lines(recipe, [{"i": i, "name": x["name"]} for i, x in enumerate(items)], servings, "now")

    yield "ah amount: servings", used(item("rice", 200, "g"), servings=6)[0]["qty"], 300
    yield "ah amount: the top of a range", used(item("onion", 2, qty_max=3))[0]["qty"], 3
    for name in ("Per bowl", "per kom", "Per person", "Topping (per portion)", "Per persoon"):
        yield f"ah amount: {name} counts per serving, once", [used(item("noodles", 100, "g"), servings=6, group=name)[0][k] for k in ("qty", "per_portion")], [600, 6]
    noted = item("noedels", 75, "g", qty_max=100, note="per persoon")
    yield "ah amount: per persoon in the note", [[x["qty"], x["per_portion"]] for x in (used(noted, group="Overig")[0], used(noted, servings=2, group="Per kom")[0])], [[400, 4], [200, 2]]
    yield "ah amount: another note", used(item("rice", 200, "g", note="persoonlijk favoriet"), servings=6)[0]["per_portion"], None
    yield "ah amount: super bowl is no portion", used(item("noodles", 100, "g"), servings=8, group="Super bowl")[0]["qty"], 200
    yield "ah amount: no servings", [used(item("rice", 200, "g"), servings=None, base=None)[0]["qty"],
                                     bool(used(item("rice", 200, "g"), servings=None, base=None, group="per bowl")[0]["warn"])], [200, True]
    rice = [{"i": 0, "name": "rice"}]
    for wanted, updated, want in (
        (rice, "now", "ok"), (rice, "then", "RecipeChanged"), ([{"i": 0, "name": "x"}], "now", "RecipeChanged"), (rice, None, "ValueError"),
        *((bad, "now", "ValueError") for bad in ([], None, "x", ["x"], [{"i": 9, "name": "rice"}], [{"i": -1, "name": "rice"}], [{"i": True, "name": "rice"}], rice * 2)),
    ):
        try:
            match.lines({"updated": "now", "ingredient_groups": [{"items": [item("rice")]}]}, wanted, 4, updated)
            got = "ok"
        except ValueError as err:
            got = type(err).__name__
        yield f"ah lines: {wanted} {updated}", got, want
    warn = lambda *a, **kw: bool(used(item(*a, **kw))[0]["warn"])
    yield "ah amount: contradicts the source", [
        warn("chili flakes", 5, "tsp", original="1 tsp"), warn("milk", 1000, "ml", original="1 cup"), warn("sugar", 500, "g", original="1 tbsp"),
    ], [True, True, True]
    yield "ah amount: fits the source", [
        warn("chicken", 500, "g", original="1.1 lb"), warn("flour", 190, "g", original="1½ cups"), warn("soy sauce", 60, "ml", original="4 tbsp"),
        warn("tomatoes", 800, "g", original="2 cans"), warn("spinach", 30, "g", original="1 cup"), warn("soy sauce", 1, "tbsp", original="1 el"),
    ], [False] * 6

    # packs
    packs = lambda text, *items, **kw: (lambda got: [got[0], bool(got[1])])(match.packs(used(*items, **kw), text))
    yield "ah packs: rounded up", [packs("400 ml", item("m", 500, "ml")), packs("400 ml", item("m", 400, "ml")), packs("1 kg", item("m", 2.5, "kg")), packs("6 stuks", item("egg", 8))], \
        [[2, False], [1, False], [3, False], [2, False]]
    yield "ah packs: added up before rounding", packs("500 g", item("m", 300, "g"), item("n", 0.2, "kg")), [1, False]
    yield "ah packs: a multipack", packs("6 x 0,33 l", item("beer", 2, "l")), [2, True]  # just over one
    yield "ah packs: just over", packs("ca. 480 g", item("m", 500, "g")), [2, True]
    yield "ah packs: cans are packs", [packs("400 g", item("t", 2, "can")), packs("4 x 400 g", item("t", 2, "can"))], [[2, True], [1, True]]
    yield "ah packs: a little from a jar", [packs("25 g", item("c", 1, "tsp")), packs("250 ml", item("c", 4, "tbsp")), packs("500 g", item("c", 1, "pinch")), packs("500 g", item("salt", note="to taste"))], [[1, False]] * 4
    yield "ah packs: one, to check", [packs(*x) for x in (
        ("250 ml", item("c", 20, "tbsp")), ("2 stuks", item("garlic", 3, "clove")), ("per stuk", item("lemon", 2, "tbsp")), ("400 ml", item("m", 200, "g")),
        ("1 kg", item("onion", 3)), ("500 g", item("rice")), ("per pakket", item("x", 3)), ("los per kilo", item("t", 500, "g")), ("30 g", item("p", 1, "bunch")),
    )], [[1, True]] * 9
    yield "ah packs: 2 bunches", packs("per bosje", item("b", 2, "bunch")), [2, False]
    yield "ah packs: old units", packs("400 ml", item("m", 2, "cup")), [2, False]

    chosen = used(item("onion", 2), item("red onion", 2), item("water", 1, "l"))
    got = match.plan(chosen, {0: {"product": 900001, "sure": True}, 1: {"product": 900001, "sure": False}, 2: {"product": None, "why": "none"}}, index)
    yield "ah plan", got, {"products": [{"id": 900001, "name": "Proef Gele uien", "size": "3 stuks", "price": 0.95, "packs": 2, "lines": [0, 1], "unsure": True, "check": []}],
                           "missing": [{"i": 2, "why": "none"}]}

    # the prompts hold the shortlist, and a name can't break the rows
    asked = used(item("spring | onion\n9 | x", 2, "bunch", original="2 bunches"), servings=8)
    yield "ah prompt: words", match.words_prompt(asked).splitlines()[-1], "1 | spring / onion 9 / x |  | 4 bunches (2 bunches) | "
    yield "ah prompt: pick", match.pick_prompt(asked, [[900024]], index).splitlines()[-1], "900024 | Proef Bosui | per bosje | 0.85"


def ah_look_cases():
    """The pictures you import and the icons for the rest (ah_look.py). Invented links and names."""
    look = pure_package("ah_look")
    good = "https://static.ah.nl/dam/product/AHI_TEST"

    def clean(value):
        try:
            return look.clean_pictures(value)
        except ValueError as err:
            return f"refused: {err}"

    yield "ah pictures: good ones", clean({"wi1": good, "wi123456789": good + "?revLabel=1&rendition=800x800_JPG_Q90&fileType=binary", "wi7": None}), \
        {"1": good, "123456789": good + "?revLabel=1&rendition=800x800_JPG_Q90&fileType=binary", "7": None}
    yield "ah pictures: none", clean({}), {}
    for key in ("1", "wi", "wi0", "wi012", "WI1", "wi1 ", "wi1\n", "wi-1", "wi1x", "wi1234567890", "wi\u0661", "", 5):
        yield f"ah pictures: ID {key!r} refused", str(clean({"wi2": good, key: good})).startswith("refused: Not a product ID"), True
    for link in ("http://static.ah.nl/dam/product/A", "https://www.ah.nl/dam/product/A", "https://static.ah.nl/dam/product/", "https://static.ah.nl/dam/other/A",
                 "https://static.ah.nl.example.com/dam/product/A", "https://static.ah.nl@example.com/dam/product/A", "https://static.ah.nl:8443/dam/product/A",
                 "https://static.ah.nl/dam/product/../x", "https://static.ah.nl/dam/product/a/%2e%2e/x", "https://static.ah.nl/dam/product/a/%252e%252e/x",
                 good + '"onerror="x', good + " x", good + "\n", good + "#x", good + "<b>", good + "a" * 500, "//static.ah.nl/dam/product/A", "javascript:x", "", 5, False, [good]):
        got = str(clean({"wi2": good, "wi3": link}))
        yield f"ah pictures: link {str(link)[:60]!r} refused, by name", got.startswith("refused: wi3: not a link"), True
    yield "ah pictures: not an object", [str(clean(x))[:7] for x in ([], None, "x", 5)], ["refused"] * 4
    yield "ah pictures: at most 500", [str(clean({f"wi{i}": good for i in range(1, n + 1)}))[:7] == "refused" for n in (500, 501)], [False, True]
    saved = {"1": "a", "2": "b"}
    yield "ah pictures: added to what is there", look.merge(saved, {"2": "c", "3": "d", "1": None, "9": None}), ({"2": "c", "3": "d"}, {"saved": 2, "removed": 1, "total": 2})
    yield "ah pictures: the old ones are not touched", saved, {"1": "a", "2": "b"}

    image = lambda w, name="A": {"url": f"{good}_{name}{w}", "width": w, "height": w}
    row = lambda pid, *images, **kw: {"webshopId": pid, "images": list(images), **kw}
    yield "ah photos: the size that fits", look.read_pictures([row(1, image(800), image(48), image(200), image(400)), row(2, image(48), image(80)), row(3)], [1, 2, 3]), \
        {1: good + "_A200", 2: good + "_A80", 3: None}
    yield "ah photos: in an object, other ID fields", look.read_pictures({"products": [{"id": "wi7", "images": [image(200)]}, {"productId": "8", "images": None}]}, [7, 8]), {7: good + "_A200", 8: None}
    yield "ah photos: only products asked for, only good links", look.read_pictures(
        [row(1, {"url": "https://example.com/x.jpg", "width": 200}, "x", {"url": None}), row(9, image(200)), "x", row(2, {"url": good})], [1, 2]), {1: None, 2: good}
    yield "ah photos: nothing found", look.read_pictures([], [1]), {}

    def unreadable(answer):
        try:
            return look.read_pictures(answer, [1])
        except ValueError as err:
            return str(err)

    yield "ah photos: another answer is refused, with its fields", [unreadable(None), unreadable({"error": 1}), unreadable([{"sku": 1, "pics": []}])], \
        ["no list of products in the answer"] * 2 + ["none of the products asked for in the answer, its fields: ['pics', 'sku']"]

    for icon, names in {
        "onion": ["Proef Knoflook", "Proef Gele uien", "Proef Gebakken uitjes"], "jar": ["Proef Knoflooksaus", "Proef Kokosmelk", "Proef Pindakaas", "Proef Miso pasta"], "soup": ["Proef Tomatensoep", "Proef Soep kip"],
        "bag": ["Proef Chips paprika", "Proef Tarwebloem"], "pepper": ["Proef Paprika rood", "Proef Rode peper"], "spice": ["Proef Zwarte peper", "Proef Komijn gemalen"],
        "chicken": ["Proef Kipdijfilet", "Proef Kipdijfiletreepjes", "Proef Kip gehakt"], "meat": ["Proef Gehakt met ui"], "fish": ["Proef Zalmfilet", "Proef Tonijn in olijfolie"],
        "bottle": ["Proef Olijfolie mild"], "drink": ["Proef Citroenthee", "Proef Citroensap"], "citrus": ["Proef Citroen"], "bowl": ["Proef Basmatirijst", "Proef Verse noedels"],
        "milk": ["Proef Roomboter ongezouten", "Proef Yoghurt 0% suiker"], "beans": ["Proef Gezouten cashewnoten", "Proef Zwarte bonen"], "egg": ["Proef Scharreleieren"],
        "cheese": ["Proef Mozzarella", "Proef Jong komijn 48+ plakken"], "leaf": ["Proef Basilicum", "Proef Babyspinazie"], "carrot": ["Proef Worteltjes", "Proef Champignons", "Proef Courgette"],
        "tomato": ["Proef Trostomaten"], "potato": ["Proef Aardappelen kruimig"], "apple": ["Proef Mango", "Proef Granaatappel"], "sweet": ["Proef Rietsuiker", "Proef Speculaaskoek"], "bread": ["Proef Stokbrood"],
        "block": ["Proef Zachte tofu"], "general": ["Proef Iets", "", "Proef Afwasmiddel citroen", "Proef Knoflookpers", "Proef Hapje kip 8m+", "Proef Handzeep melk"],
    }.items():
        for name in names:
            yield f"ah icon: {name}", look.icon_of(name), icon
    yield "ah icon: not food by its size", look.icon_of("Proef Citroen", "20 wasbeurten"), "general"
    drawn = set(re.findall(r"^  (\w+): '<", re.search(r"const AH_ICONS = \{\n(.*?)\n\};", (ROOT / "frontend" / "app.js").read_text(), re.S)[1], re.M))
    yield "ah icon: the app draws every one", drawn, set(look.ICONS)


def ah_store_cases():
    """The product list (ah.py) against a local web server: download, ETag, and keeping the old copy."""
    import tempfile  # noqa: PLC0415

    from aiohttp import ClientSession, web  # noqa: PLC0415

    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import ah, ah_products  # noqa: PLC0415

    good = (GOLDEN.parent / "fixtures" / "ah.json").read_bytes()
    disk, served = {}, {"body": good, "etag": '"1"', "status": 200, "asked": []}

    class FakeStore:
        def __init__(self, *args): pass
        async def async_load(self): return json.loads(json.dumps(disk["data"])) if "data" in disk else None
        async def async_save(self, data): disk["data"] = data

    class Hass:
        async def async_add_executor_job(self, fn, *args): return await asyncio.to_thread(fn, *args)
        def async_create_background_task(self, coro, name): return asyncio.create_task(coro)

    async def answer(request):
        served["asked"].append(request.headers.get("If-None-Match"))
        if served["status"] == 200 and request.headers.get("If-None-Match") == served["etag"]:
            return web.Response(status=304)
        return web.Response(status=served["status"], body=served["body"], headers={"ETag": served["etag"]})

    async def scenario():
        out = {}
        app = web.Application()
        app.router.add_get("/ah.json", answer)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        session = ClientSession()
        old = (ah.Store, ah.PRODUCTS_URL, ah.async_get_clientsession, ah_products.MIN_PRODUCTS, ah.MAX_BYTES)
        ah.Store, ah.async_get_clientsession, ah_products.MIN_PRODUCTS = FakeStore, lambda hass: session, 20
        ah.PRODUCTS_URL = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/ah.json"

        async def opened(age_days=0):
            """A fresh start with the copy on disk this old; waits for a background refresh."""
            if age_days:
                disk["data"]["checked"] = (datetime.now(UTC) - timedelta(days=age_days)).isoformat()
            served["asked"].clear()
            shop = ah.AhProducts(Hass())
            index = await shop.async_index()
            at_once = len(index.products)
            if shop._refreshing:
                await shop._refreshing
            return at_once, len((await shop.async_index()).products), list(served["asked"])

        try:
            served["status"] = 500
            try:
                await opened()
                out["no copy and no download"] = "went on"
            except ah.HomeAssistantError:
                out["no copy and no download"] = "said so"
            served["status"] = 200
            out["first download"] = await opened()
            out["kept fields"] = sorted(disk["data"]), len(disk["data"]["products"])
            out["within a week"] = await opened(6)
            out["after a week, unchanged"] = await opened(8)
            out["checked again"] = await opened()
            disk["data"]["fetched"] = "2026-01-01T00:00:00+00:00"
            smaller = json.loads(good)
            smaller[0]["d"] = smaller[0]["d"][:30]
            few = json.dumps([{"n": "ah", "d": smaller[0]["d"][:5]}]).encode()
            ah.MAX_BYTES = 1_000_000
            for name, status, body in (("error", 503, good), ("malformed", 200, good[:500]), ("too few", 200, few), ("too big", 200, b" " * 2_000_000)):
                served.update(status=status, etag='"2"', body=body)
                out[f"kept: {name}"] = (await opened(8))[:2], disk["data"]["fetched"][:4], disk["data"]["etag"]
            served.update(status=200, etag='"3"', body=json.dumps(smaller).encode())
            out["a new list"] = await opened(8), disk["data"]["etag"], disk["data"]["fetched"][:10] != "2026-01-01"
        finally:
            ah.Store, ah.PRODUCTS_URL, ah.async_get_clientsession, ah_products.MIN_PRODUCTS, ah.MAX_BYTES = old
            await session.close()
            await runner.cleanup()
        return out

    got = asyncio.run(scenario())
    want = {
        "no copy and no download": "said so", "first download": (42, 42, [None]),
        "kept fields": (["checked", "etag", "fetched", "products"], 42), "within a week": (42, 42, []),
        "after a week, unchanged": (42, 42, ['"1"']), "checked again": (42, 42, []),
        **{f"kept: {name}": ((42, 42), "2026", '"1"') for name in ("error", "malformed", "too few", "too big")},
        "a new list": ((42, 30, ['"1"']), '"3"', True),
    }
    for name, value in want.items():
        yield f"ah list: {name}", got.get(name), value


def ah_photo_cases():
    """Asking Albert Heijn for picture links (ah.AhPictures) against a local web server that pretends."""
    from aiohttp import ClientSession, web  # noqa: PLC0415

    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import ah  # noqa: PLC0415

    disk, api = {}, {"status": 200, "tokens": 0, "good_from": 1, "asked": [], "body": None}
    link = lambda pid: f"https://static.ah.nl/dam/product/AHI_TEST_{pid}"

    class FakeStore:
        def __init__(self, *args): pass
        async def async_load(self): return json.loads(json.dumps(disk["data"])) if "data" in disk else None
        async def async_save(self, data): disk["data"] = json.loads(json.dumps(data))

    async def token(request):
        api["tokens"] += 1
        return web.json_response({"access_token": f"t{api['tokens']}", "expires_in": 7200})

    async def products(request):
        ids = [int(i) for i in request.query.getall("ids")]
        api["asked"].append(ids)
        if int(request.headers["Authorization"].removeprefix("Bearer t")) < api["good_from"]:
            return web.Response(status=401)
        if api["body"] is not None:
            return web.Response(body=api["body"])
        return web.json_response([{"webshopId": i, "images": [{"url": link(i), "width": 200}] if i < 100 else []} for i in ids], status=api["status"])

    async def scenario():
        out = {}
        app = web.Application()
        app.router.add_post("/token", token)
        app.router.add_get("/products", products)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        session = ClientSession()
        old = (ah.Store, ah.async_get_clientsession, ah.TOKEN_URL, ah.PHOTOS_URL, ah.PHOTOS_MAX_BYTES)
        ah.Store, ah.async_get_clientsession, ah.TOKEN_URL, ah.PHOTOS_URL = FakeStore, lambda hass: session, base + "/token", base + "/products"

        async def look(shop, *pids):
            api["asked"].clear()
            return await shop.async_lookup(list(pids)), list(api["asked"])

        def age(pid, days):
            disk["data"]["found"][str(pid)]["at"] = (datetime.now(UTC) - timedelta(days=days)).isoformat()

        try:
            shop = ah.AhPictures(None)
            await shop.async_set({"wi1": link("MINE")})
            out["asks what is not known"] = await look(shop, 1, 2, 100, 2)
            out["asks once, also without a picture"] = await look(shop, 2, 100)
            shop = ah.AhPictures(None)
            out["kept after a restart"] = await look(shop, 2, 100)
            out["yours survive, in their own part"] = disk["data"]["pictures"], sorted(disk["data"]["found"])
            out["yours replaces a found one"] = await shop.async_set({"wi2": link("MINE2")}), (await look(shop, 2))[0]
            out["taking yours away brings back the found one"] = await shop.async_set({"wi2": None}), (await look(shop, 2))[0]
            out["many: 25 at a time, one token"] = [len(x) for x in (await look(shop, *range(10, 70)))[1]], api["tokens"]
            api["good_from"] = 3
            out["an expired token is renewed once"] = await look(shop, 3), api["tokens"]
            for pid, days in ((2, 200), (3, 100), (100, 8)):
                age(pid, days)
            shop = ah.AhPictures(None)
            api["status"] = 500
            out["old ones are asked again, a failure keeps them"] = await look(shop, 2, 3, 100)
            out["and then it is quiet"] = await look(shop, 4)
            api["status"] = 200
            shop._quiet_until = 0
            out["until later"] = await look(shop, 4)
            for name, change in {"no JSON": {"body": b"<html>"}, "another shape": {"body": b'[{"sku": 5}]'}, "too big": {"body": b" " * 3000}, "refused": {"status": 403}, "too many": {"status": 429}, "a bad token": {"good_from": 99}}.items():
                api.update({"status": 200, "body": None, "good_from": 1, **change})
                ah.PHOTOS_MAX_BYTES = 2000
                shop._quiet_until = 0
                got, asked = await look(shop, 5)
                out[f"nothing on {name}"] = got, len(asked), shop._quiet_until - time.monotonic() > 3600
        finally:
            ah.Store, ah.async_get_clientsession, ah.TOKEN_URL, ah.PHOTOS_URL, ah.PHOTOS_MAX_BYTES = old
            await session.close()
            await runner.cleanup()
        return out

    got = asyncio.run(scenario())
    want = {
        "asks what is not known": ({"1": link("MINE"), "2": link(2)}, [[2, 100]]), "asks once, also without a picture": ({"2": link(2)}, []),
        "kept after a restart": ({"2": link(2)}, []), "yours survive, in their own part": ({"1": link("MINE")}, ["100", "2"]),
        "yours replaces a found one": ({"saved": 1, "removed": 0, "total": 2}, {"2": link("MINE2")}),
        "taking yours away brings back the found one": ({"saved": 0, "removed": 1, "total": 1}, {"2": link(2)}),
        "many: 25 at a time, one token": ([25, 25, 10], 2), "an expired token is renewed once": (({"3": link(3)}, [[3], [3]]), 3),
        "old ones are asked again, a failure keeps them": ({"2": link(2), "3": link(3)}, [[2, 100]]), "and then it is quiet": ({}, []),
        "until later": ({"4": link(4)}, [[4]]),
        "nothing on no JSON": ({}, 1, False), "nothing on another shape": ({}, 1, False), "nothing on too big": ({}, 1, False),
        "nothing on refused": ({}, 1, True), "nothing on too many": ({}, 1, True), "nothing on a bad token": ({}, 2, True),
    }
    for name, value in want.items():
        yield f"ah photos: {name}", got.get(name), value


def usage_cases():
    """Counting which functions are used (usage.py), and its Store."""
    usage = pure_package("usage")
    now = date(2026, 6, 20)
    fresh = lambda: usage.load(None, now)
    body = lambda days, bid="batch0001": {"id": bid, "days": days}

    def refused(value):
        try:
            usage.read_batch(value, now)
        except ValueError:
            return True
        return False

    one = {"2026-06-20": {"phone": {"recipe.week": 2}, "wide": {"recipe.week": 1, "video.pull": 1}}}
    yield "usage: a batch", usage.read_batch(body(one), now), ("batch0001", {"2026-06-20": {"recipe.week": [2, 1], "video.pull": [0, 1]}}, 0)
    yield "usage: unknown names are left out", usage.read_batch(body({"2026-06-20": {"phone": {"Chicken curry": 1, "recipe.week": 1}}}), now)[1:], ({"2026-06-20": {"recipe.week": [1, 0]}}, 1)
    yield "usage: only days in the window", list(usage.read_batch(body({d: {"phone": {"app.open": 1}} for d in ("2026-06-22", "2026-06-21", "2026-04-21", "2026-04-20")}), now)[1]), ["2026-06-21", "2026-04-21"]
    side = lambda counts, name="phone": body({"2026-06-20": {name: counts}})
    bad = [None, [], {}, {"id": "batch0001"}, {**body({}), "user": "x"}, body({}, "short"), body({}, "Not An Id!"), body({}, 12345678), body([]), body({"20260620": {}}), body({"x": {}}),
           body({"2026-06-20": []}), side({}, "tablet"), side([]), *(side({"app.open": n}) for n in (0, -1, 1.5, True, "1", None, usage.MAX_COUNT + 1)),
           body({(now - timedelta(days=i)).isoformat(): {} for i in range(usage.MAX_DAYS + 1)})]
    yield "usage: anything else is refused", [refused(b) for b in bad], [True] * len(bad)

    data = fresh()
    count = lambda bid, day, counts, today=now: usage.add(data, bid, {day: counts}, today)
    yield "usage: a batch sent twice counts once", [count("batch0001", "2026-06-20", {"recipe.week": [2, 1]}), count("batch0001", "2026-06-20", {"recipe.week": [2, 1]}), json.loads(json.dumps(data["days"]))], \
        [True, False, {"2026-06-20": {"recipe.week": [2, 1]}}]
    count("batch0002", "2026-06-10", {"recipe.week": [1, 0], "video.pull": [4, 0]})
    yield "usage: last used is the latest day, in any order", dict(data["last"]), {"recipe.week": "2026-06-20", "video.pull": "2026-06-10"}

    def shown(today):
        view = usage.overview(data, today)
        return {f["id"]: [f["counts"][p] for p in ("7", "30", "all")] + [f["last"]] for g in view["groups"] for f in g["functions"] if f["last"]}

    yield "usage: per period", shown(now), {"recipe.week": [[2, 1], [3, 1], [3, 1], "2026-06-20"], "video.pull": [[0, 0], [4, 0], [4, 0], "2026-06-10"]}
    yield "usage: 7 days are today and the six before", [shown(date(2026, 6, 26))["recipe.week"][0], shown(date(2026, 6, 27))["recipe.week"][0]], [[2, 1], [0, 0]]
    view = usage.overview(data, now)
    rows = [f for g in view["groups"] for f in g["functions"]]
    yield "usage: never used is there too, as 0", [len(rows) == len(usage.NAMES), next(f for f in rows if f["id"] == "menu.pdf")["counts"]], [True, {"7": [0, 0], "30": [0, 0], "all": [0, 0]}]
    later = date(2026, 10, 1)
    count("batch0003", "2026-10-01", {"app.open": [1, 0]}, later)
    yield "usage: old days are combined into months", [list(data["days"]), data["months"]], [["2026-10-01"], {"2026-06": {"recipe.week": [3, 1], "video.pull": [4, 0]}}]
    yield "usage: and still count in All", shown(later)["recipe.week"], [[0, 0], [0, 0], [3, 1], "2026-06-20"]
    for i in range(usage.MAX_BATCHES + 50):
        usage.add(data, f"many{i:06}", {}, later)
    yield "usage: only the last batch ids are kept", len(data["batches"]), usage.MAX_BATCHES
    old = {**data, "since": {k: v for k, v in data["since"].items() if k != "menu.pdf"}}
    view = usage.overview(usage.load(old, later), later)
    yield "usage: a function added later counts from then", [view["since"], next(f for g in view["groups"] for f in g["functions"] if f["id"] == "menu.pdf")["since"]], ["2026-06-20", "2026-10-01"]
    # ten years of using everything every day
    big = fresh()
    for i in range(3650):
        day = now + timedelta(days=i)
        usage.add(big, f"day{i:08}", {day.isoformat(): {n: [9, 9] for n in usage.NAMES}}, day)
    yield "usage: small over the years", [len(big["days"]) <= usage.KEEP_DAYS + 1, len(json.dumps(big)) < 1_200_000], [True, True]

    # the Store: one planned write for many batches, and a write when the integration stops
    sys.path.insert(0, str(ROOT.parent.parent))
    from custom_components.recipes import store  # noqa: PLC0415

    disk, planned = {}, []

    class FakeStore:
        def __init__(self, hass, version, key): disk.setdefault("key", key)
        async def async_load(self): return json.loads(disk["data"]) if "data" in disk else None
        async def async_save(self, value): disk["data"] = json.dumps(value)
        def async_delay_save(self, value, delay): planned.append((value, delay))

    async def scenario():
        real, store.Store = store.Store, FakeStore
        try:
            log = store.UsageLog(None)
            await log.async_load(now)
            answers = [log.async_add(body(one, f"batch000{i}"), now) for i in (1, 1, 2)]
            writes = len(planned)
            disk["data"] = json.dumps(planned[0][0]())  # Home Assistant writes
            log.async_add(body(one, "batch0003"), now)
            again = len(planned)
            await log.async_stop()
            back = store.UsageLog(None)
            await back.async_load(now)
            repeated = back.async_add(body(one, "batch0003"), now)
            return answers, writes, again, repeated, back._data["days"], len(planned)
        finally:
            store.Store = real

    yield "usage: the Store", (disk, asyncio.run(scenario()))[1], (
        [{"counted": True, "refused": 0}, {"counted": False, "refused": 0}, {"counted": True, "refused": 0}], 1, 2,
        {"counted": False, "refused": 0}, {"2026-06-20": {"recipe.week": [6, 3], "video.pull": [0, 3]}}, 2)
    yield "usage: its own file", disk["key"], "recipes.usage"


def usage_name_cases():
    """Every button in the app says what it counts as (data-use), and app and usage.py have the same names."""
    names = pure_package("usage").NAMES
    code = {f: (ROOT / "frontend" / f).read_text() for f in ("app.js", "edit.js")}
    both = "\n".join([*code.values(), (ROOT / "frontend" / "usage.js").read_text()])
    both = re.sub(r"(?m)^\s*//.*", "", both)  # an example in a comment counts nothing
    for file, text in code.items():
        # the first attribute of everything you can tap, so a missing one is easy to see and to find
        bare = [f"{file}:{text.count(chr(10), 0, m.start()) + 1} {text[m.start():m.start() + 70]}"
                for m in re.finditer(r'<(?:button|a|select|summary|li class="ing)\b(?! data-use=")(?=[\s>"])', text)]
        yield f"usage: every button in {file} has a name (data-use)", bare, []
    prefixes = "|".join(sorted({n.split(".")[0] for n in names}))
    in_code = set(re.findall(rf'"\??((?:{prefixes})\.[a-z0-9-]+)"', both))
    yield "usage: names in the app that are not in usage.py", sorted(in_code - names), []
    yield "usage: names in usage.py that the app never counts", sorted(names - in_code), []
    values = re.findall(r'data-use="([^"$]*)"', both)
    yield "usage: only names, ?names and -", [v for v in values if v != "-" and v.removeprefix("?") not in names], []
    counted = set(re.findall(r'(?<!data-use=)"([a-z]+\.[a-z0-9-]+)"', both))
    yield "usage: a ?name is counted by its handler", sorted({v[1:] for v in values if v[0] == "?"} - counted), []


def main():
    update = "--update" in sys.argv
    failed = total = 0
    for path in sorted(GOLDEN.glob("*.json")):
        doc = json.loads(path.read_text())
        for case in doc["cases"]:
            total += 1
            got = run(doc["kind"], case)
            label = f"{path.stem}: {case.get('name') or str(case['input'])[:60]!r}"
            if update:
                case["expected"] = got
            elif "expected" not in case:
                failed += 1
                print(f"FAIL {label}: no expected result yet (run --update and read it)")
            elif got != case["expected"]:
                failed += 1
                print(f"FAIL {label}\n  want {json.dumps(case['expected'], ensure_ascii=False)}\n  got  {json.dumps(got, ensure_ascii=False)}")
        if update:
            path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    prep_cases()
    for label, got, want in [*edit_cases(), *read_cases(), *week_cases(), *cooked_cases(), *pantry_cases(), *check_cases(), *crosscheck_cases(), *suggest_cases(), *method_cases(), *sound_cases(), *moment_cases(), *collection_cases(),
                            *debuglog_cases(), *page_cases(), *payload_cases(), *lock_cases(), *reread_cases(), *export_cases(), *ah_cases(), *ah_look_cases(), *ah_store_cases(), *ah_photo_cases(), *usage_cases(), *usage_name_cases()]:
        total += 1
        if got != want:
            failed += 1
            print(f"FAIL edit: {label}\n  want {want!r}\n  got  {got!r}")
    print(f"{'updated' if update else 'checked'} {total} golden cases, {failed} failed")
    sys.exit(1 if failed else 0)


main()
