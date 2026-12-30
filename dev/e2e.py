"""End-to-end test of the Recipes integration against the dev Home Assistant.

Run dev/run.sh first (and dev/bootstrap.py once). Deletes all recipes in the dev instance!
"""

import json, os, subprocess, sys, time, urllib.error, urllib.request, uuid

from hadev import BASE as B, CONFIG, DEV, access_token, media_root

TOK = access_token()
MEDIA = media_root()
FIX = "http://127.0.0.1:8000"


def req(method, path, body=None, headers=None, auth=True, raw=False):
    h = dict(headers or {})
    if auth: h["Authorization"] = "Bearer " + TOK
    data = None
    if body is not None and not isinstance(body, (bytes, bytearray)):
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    elif body is not None: data = body
    r = urllib.request.Request(B + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            out = resp.read()
            return resp.status, (out if raw else json.loads(out or b"{}")), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:500], e.headers
def wait(rid, t=120):
    end = time.time() + t
    while time.time() < end:
        s, r, _ = req("GET", f"/api/recipes/{rid}")
        if r.get("status") in ("ready", "error"): return r
        time.sleep(1)
    raise SystemExit(f"timeout {rid} {r.get('status')} {r.get('progress')}")
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or FAIL.append(m))
FAIL = []
s, st, _ = req("GET", "/api/recipes/settings"); ok(s == 200 and st["webhook_path"].startswith("/api/webhook/"), f"settings {st}")
HOOK = st["webhook_path"]
for r0 in req("GET", "/api/recipes")[1]["recipes"]: req("DELETE", f"/api/recipes/{r0['id']}")
# A web json-ld
s, r, _ = req("POST", "/api/recipes", {"url": FIX + "/p/curry.html"}); ok(s == 201, f"create web {s} {r}")
a = wait(r["id"])
ok(a["status"] == "ready" and a["title"] == "Weeknight Chicken Curry", f"web title {a.get('title')} {a.get('error')}")
ok(a["tags"] == ["Main", "Chicken", "Asian"], f"tags filtered {a['tags']}")
ok(a["media"].get("image") == "image.jpg" and a["image_url"] and "authSig" in a["image_url"], "web image signed")
ok(a["total_min"] == 35 and a["steps"][1]["timers"][0]["seconds"] == 600, f"total+fallback timer {a['total_min']} {a['steps'][1]['timers']}")
ok("input_text" not in a, "no input_text leak")
# F duplicate
s, r2, _ = req("POST", "/api/recipes", {"url": FIX + "/p/curry.html/"}); ok(r2["created"] is False and r2["id"] == a["id"], "duplicate detected")
# F2 the share sheet sends a whole web page: its own address is found, the scripts and ads are not read
page = ('<!DOCTYPE html><html><head><script src="https://config.aps.amazon-adsystem.com/configs/abc"></script>'
        f'<link rel="canonical" href="{FIX}/p/curry.html" /></head><body><a href="https://yoast.com/product/seo/">ad</a>'
        + "<p>junk</p>" * 200 + "</body></html>")
s, r, _ = req("POST", "/api/recipes", {"text": page, "force": True}); ok(s in (200, 201), f"whole page shared {s}")
pg = wait(r["id"])
ok(pg["status"] == "ready" and pg["source"]["url"] == FIX + "/p/curry.html", f"page address found: {pg['source']} {pg.get('error')}")
ok("page_text" not in pg and "input_text" not in pg and "page_jsonld" not in pg, "no page text leak")
ok("page from the share sheet" in (pg.get("pipeline_notes") or []) and len(pg.get("shared") or "") < 200, f"page used without fetching {pg.get('pipeline_notes')}")
def stored(rid):
    time.sleep(1.5)  # the Store is written a second after a change
    return json.loads((CONFIG / ".storage" / "recipes.recipes").read_text())["data"]["recipes"][rid]
sp = stored(pg["id"])
ok("input_text" not in sp and "page_jsonld" not in sp and "page_body" not in sp and "amazon" not in sp.get("page_text", ""),
   f"a page without JSON-LD keeps only its text {sorted(sp)}")
# F2a the real page with JSON-LD: kept once, as the slim JSON-LD plus the page text next to it
html = urllib.request.urlopen(FIX + "/p/curry.html").read().decode()
s, r, _ = req("POST", "/api/recipes", {"url": FIX + "/p/curry.html", "text": html, "force": True}); jl = wait(r["id"]); sp = stored(jl["id"])
ok(jl["status"] == "ready" and "page_text" not in sp and "image" not in sp["page_jsonld"] and sp["page_jsonld"]["recipeIngredient"] and sp["page_body"].startswith("WEB PAGE TEXT (the same page"),
   f"the page is kept once: slim JSON-LD and the page text {sorted(sp)}")
req("DELETE", f"/api/recipes/{jl['id']}")
# F2b a whole page without any link to it is read as a page too, not as a note
s, r, _ = req("POST", "/api/recipes", {"text": "<!DOCTYPE html><html><body><h1>Plain soup</h1><ul><li>2 cups water</li><li>1 pinch salt</li></ul><p>Boil the water and add the salt.</p>" + "<script>var ads = 1;</script>" * 300 + "</body></html>", "force": True})
nolink = wait(r["id"]); sn = stored(nolink["id"])
ok(nolink["status"] == "ready" and "page from the share sheet" in (nolink.get("pipeline_notes") or []) and "input_text" not in sn and sn["page_text"].startswith("WEB PAGE TEXT:") and "ads" not in sn["page_text"],
   f"page without a link {nolink.get('status')} {nolink.get('pipeline_notes')} {sorted(sn)}")
req("DELETE", f"/api/recipes/{nolink['id']}")
# F3 rating and photos: a photo is the thumbnail when there is none, otherwise a slide
s, r, _ = req("PATCH", f"/api/recipes/{a['id']}", {"rating": 4}); ok(s == 200 and r["rating"] == 4, f"rating saved {s}")
s, r, _ = req("PATCH", f"/api/recipes/{a['id']}", {"rating": 9}); ok(s == 400, f"bad rating rejected {s}")
ok(next(x for x in req("GET", "/api/recipes")[1]["recipes"] if x["id"] == a["id"])["rating"] == 4, "rating in the list")
s, r, _ = req("PATCH", f"/api/recipes/{a['id']}", {"rating": None}); ok(s == 200 and r["rating"] is None, "rating cleared")
def multipart(name):
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\nContent-Type: image/jpeg\r\n\r\n").encode() + open(DEV / "fixtures" / "dish.jpg", "rb").read() + f"\r\n--{b}--\r\n".encode()
    return body, {"Content-Type": f"multipart/form-data; boundary={b}"}
body, hdr = multipart("cooked.jpg")
s, r, _ = req("POST", f"/api/recipes/{a['id']}/photos", body, headers=hdr)
ok(s == 201 and len(r["photos"]) == 1 and r["media"]["image"] == "image.jpg", f"photo added as a slide {s} {r.get('photos') if isinstance(r, dict) else r}")
s, pb, _ = req("GET", r["photos"][0]["url"], auth=False, raw=True); ok(s == 200 and pb[:2] == b"\xff\xd8", "photo is served signed")
s, r2, _ = req("DELETE", f"/api/recipes/{a['id']}/photos/{r['photos'][0]['name']}"); ok(s == 200 and r2["photos"] == [], f"photo removed {s}")
s, r3, _ = req("DELETE", f"/api/recipes/{a['id']}/photos/image.jpg"); ok(s == 404, f"downloaded image cannot be removed here {s}")
s, r3, _ = req("POST", f"/api/recipes/{a['id']}/photos", b"not an image"); ok(s == 400, f"not an image rejected {s}")
# a recipe without any picture: the first photo becomes its thumbnail
s, t, _ = req("POST", "/api/recipes", {"text": "Plain soup\n2 cups water\n1 pinch salt\nBoil the water, add salt and serve warm please enjoy this soup.", "force": True}); nt = wait(t["id"])
body, hdr = multipart("first.jpg")
s, r4, _ = req("POST", f"/api/recipes/{nt['id']}/photos", body, headers=hdr)
ok(s == 201 and r4["image_is_photo"] and r4["image_url"] and r4["photos"] == [], f"first photo becomes the thumbnail {s}")
# G signed media + range, no auth
s, body, h = req("GET", a["image_url"], auth=False, raw=True); ok(s == 200 and body[:2] == b"\xff\xd8", f"signed image no-auth {s}")
s, body, h = req("GET", a["image_url"].split("?")[0], auth=False, raw=True); ok(s == 401, f"unsigned media blocked {s}")
# B social video via webhook (no auth)
s, r, _ = req("POST", HOOK, {"url": "http://tiktok.com.localhost:8000/video.mp4"}, auth=False); ok(s == 200 and r["ok"], f"webhook {r}")
b = wait(r["id"], 180)
ok(b["status"] == "ready", f"video recipe {b.get('status')} {b.get('error')} {b.get('pipeline_notes')}")
ok(b["media"].get("video") == "video.mp4" and b["video_url"], f"video stored {b['media']}")
ok(b["media"].get("poster") == "poster.jpg", "poster from frame")
ok(b["media"].get("width") == 720 and b["media"].get("height") == 1280, "dims")
ok("transcribed" in (b.get("pipeline_notes") or []), f"transcribed {b.get('pipeline_notes')}")
s, body, h = req("GET", b["video_url"], auth=False, raw=True, headers={"Range": "bytes=0-99"}); ok(s == 206 and len(body) == 100, f"range {s}")
MADE_UP = "The post doesn't say how to cook it: the AI wrote these steps itself"
ok(MADE_UP not in b["check"], f"translated steps are not compared {b['check']}")
# C hevc (in the recipe's own language: the speech has no method, the recipe has steps)
req("POST", "/api/recipes/settings", {"options": {"language": "source"}})
s, r, _ = req("POST", HOOK, {"url": "http://tiktok.com.localhost:8000/hevc.mp4"}, auth=False)
c = wait(r["id"], 180)
req("POST", "/api/recipes/settings", {"options": {"language": "en"}})
ok(MADE_UP in c["check"] and "steps_check" not in c, f"made-up steps flagged {c['check']}")
cdir = next(MEDIA.glob("*" + c["id"]))
p = str(cdir / "video.mp4")
tag = subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=codec_tag_string","-of","csv=p=0",p],capture_output=True,text=True).stdout.strip()
ok(tag == "hvc1", f"hevc retagged {tag}")
# C2 a video longer than speech-to-text takes at once: heard in two pieces
long = DEV / "fixtures" / "long.mp4"
if not long.exists():
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=5", "-f", "lavfi", "-i", "sine=frequency=330",
                    "-t", "70", "-af", "volume=0:enable='between(t,44,45)'", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(long)], check=True)
s, r, _ = req("POST", HOOK, {"url": "http://tiktok.com.localhost:8000/long.mp4"}, auth=False)
c2 = wait(r["id"], 180)
heard = req("GET", f"/api/recipes/{c2['id']}/debug?full=1")[1]["debug"]
ok(heard["transcript"] == "spoken: two cups of rice spoken: two cups of rice" and heard["transcript_gaps"] == [] and "unheard" not in c2, f"long video in pieces {heard.get('transcript')}")
clip = c2["steps"][1].get("clip") or {}
ok(len(heard["transcript_times"]) == 10 and 10 < clip.get("start", 0) < 15 and 40 < clip.get("end", 0) < 48 and not any("said" in x or "clip" in x for x in (c2["steps"][0], c2["steps"][2])),
   f"a step knows its part of the video {clip}")
s, r, _ = req("PATCH", f"/api/recipes/{c2['id']}", {"steps": [c2["steps"][1], {"text": "From another recipe.", "clip": {"start": 1, "end": 5}}]})
ok(s == 200 and r["steps"][0].get("clip") == clip and "clip" not in r["steps"][1], "editing keeps the step's part, a step from elsewhere has none")
req("DELETE", f"/api/recipes/{c2['id']}")
# D upload multipart via webhook
bnd = uuid.uuid4().hex
img = open(DEV / "fixtures" / "dish.jpg","rb").read()
mp = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"shot.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n").encode()+img+f"\r\n--{bnd}--\r\n".encode()
s, r, _ = req("POST", HOOK, mp, auth=False, headers={"Content-Type": f"multipart/form-data; boundary={bnd}"}); ok(s == 200 and r["created"], f"upload {s} {r}")
d = wait(r["id"])
ok(d["status"] == "ready" and d["media"].get("image") == "image.jpg", f"upload recipe {d.get('status')} {d.get('error')}")
# D2 raw jpeg body (Shortcuts "File" body)
s, r, _ = req("POST", HOOK, img, auth=False, headers={"Content-Type": "image/jpeg"}); ok(s == 200 and r["created"], f"raw upload {s} {r}")
d2 = wait(r["id"]); ok(d2["status"] == "ready" and d2["media"].get("image") == "image.jpg", f"raw upload recipe {d2.get('error')}")
last = json.load(urllib.request.urlopen(urllib.request.Request(B + "/api/states/ai_task.fake_ai", headers={"Authorization": "Bearer " + TOK})))
# H no recipe
s, r, _ = req("POST", HOOK, {"text": "NO_RECIPE just a dance video with lots of words to exceed forty characters"}, auth=False)
h_ = wait(r["id"]); ok(h_["status"] == "error" and "No recipe" in h_["error"], f"no recipe -> error {h_.get('error')}")
# retry endpoint
s, _, _ = req("POST", f"/api/recipes/{h_['id']}/retry"); ok(s == 200, "retry")
# I cookies
s, r, _ = req("POST", "/api/recipes/settings", {"instagram_cookies": "sessionid=abc%3A123; csrftoken=xyz"}); ok(s == 200 and r["instagram_cookies"], f"cookies {r}")
txt = open(CONFIG / ".storage" / "recipes_instagram_cookies.txt").read(); ok("\tsessionid\tabc%3A123" in txt, "netscape cookie file")
s, r, _ = req("POST", "/api/recipes/settings", {"instagram_cookies": "garbage"}); ok(s == 400, f"bad cookies rejected {s}")
# list
s, l, _ = req("GET", "/api/recipes"); ok(s == 200 and len(l["recipes"]) >= 6, f"list {len(l['recipes'])}")
ok(l.get("is_admin") is True, "the list says the dev user is an admin (no /settings call at start)")
# PATCH + DELETE
s, r, _ = req("PATCH", f"/api/recipes/{a['id']}", {"favorite": True, "status": "hacked"}); ok(r["favorite"] and r["status"] == "ready", "patch whitelist")
s, r, _ = req("DELETE", f"/api/recipes/{c['id']}"); ok(not cdir.exists() and not list(MEDIA.glob("*" + c["id"])), "delete removes media")
# J readable media folders: <slug-of-title>-<id>, renamed when the title changes
ok((MEDIA / f"weeknight-chicken-curry-{a['id']}" / "image.jpg").is_file(), f"folder named after title {[x.name for x in MEDIA.iterdir()]}")
s, body, h = req("GET", a["image_url"], auth=False, raw=True); ok(s == 200, f"media still served after rename {s}")
s, r, _ = req("PATCH", f"/api/recipes/{a['id']}", {"title": "Bart's Curry!"}); time.sleep(0.5)
ok((MEDIA / f"bart-s-curry-{a['id']}" / "image.jpg").is_file(), f"folder follows a new title {[x.name for x in MEDIA.iterdir()]}")
# K integration options in the app
s, st, _ = req("GET", "/api/recipes/settings")
ok(st["options"]["ai_task_entity"] == "ai_task.fake_ai" and st["options"]["language"] == "en" and st["options"]["transcribe"] is True, f"options {st.get('options')}")
ok({"id": "stt.fake_stt", "name": "Fake STT"} in st["choices"]["stt_entity"] and [c["id"] for c in st["choices"]["language"]] == ["source", "en", "nl"], f"choices {st.get('choices')}")
s, r, _ = req("POST", "/api/recipes/settings", {"options": {"language": "nl", "transcribe": False, "notify_service": "notify.mobile_app_test"}})
ok(s == 200 and r["options"]["language"] == "nl" and r["options"]["transcribe"] is False, f"options saved {s} {r}")
ok(os.path.exists(CONFIG / ".storage" / "recipes_instagram_cookies.txt"), "saving options keeps the cookies")
s, r, _ = req("POST", "/api/recipes", {"url": FIX + "/p/curry.html", "force": True}); nl = wait(r["id"])
dbg = req("GET", f"/api/recipes/{nl['id']}/debug?full=1")[1]
ok("in Dutch" in dbg["debug"]["ai"]["prompt"], "new language used without a restart")
s, r, _ = req("POST", "/api/recipes/settings", {"options": {"language": "source"}}); ok(s == 200, f"no translation {s}")
s, r, _ = req("POST", "/api/recipes", {"url": FIX + "/p/curry.html", "force": True}); own = wait(r["id"])
ok("never translate" in req("GET", f"/api/recipes/{own['id']}/debug?full=1")[1]["debug"]["ai"]["prompt"], "the recipe's own language")
req("DELETE", f"/api/recipes/{own['id']}")
s, r, _ = req("POST", "/api/recipes/settings", {"options": {"ai_task_entity": "ai_task.nope"}}); ok(s == 400, f"unknown entity rejected {s}")
s, r, _ = req("POST", "/api/recipes/settings", {"options": {"bogus": 1}}); ok(s == 400, f"unknown option rejected {s}")
s, r, _ = req("POST", "/api/recipes/settings", {"options": {"language": "en", "transcribe": True, "notify_service": ""}})
ok(s == 200 and r["options"]["notify_service"] is None and r["options"]["language"] == "en", f"options reset {r.get('options')}")
# L developer view: debug record, AI re-run, save on confirm
d = dbg["debug"]
ok(dbg["available"] and dbg["folder"] == f"weeknight-chicken-curry-{nl['id']}", f"debug available {dbg.get('folder')}")
ok(d["web_text"].startswith("SCHEMA.ORG") and d["material"] == [d["web_text"], d["page_text"]] and d["platform"] == "web", "debug has the web material")
ok(d["page_text"].startswith("WEB PAGE TEXT (the same page") and "Story..." in d["page_text"], f"the page text next to its JSON-LD {d.get('page_text')!r}")
# checked against the JSON-LD: the fake AI's "simmer 10-15 minutes" lost the page's 20 min; read again, then flagged
ok(d["ai"]["check"]["first"] == ["Time missing: 20 min in “Simmer 20 min.”"] and d["ai"]["retry"]["prompt"].endswith("nothing the source doesn't mention.")
   and d["ai"]["check"]["kept"] == "retry" and d["ai"]["output"] == d["ai"]["retry"]["output"] and d["ai"]["first_output"], f"checked against the source, read again {d['ai'].get('check')}")
ok(nl["check"] == ["Differs from the source: Time missing: 20 min in “Simmer 20 min.”"] and "source_check" not in nl, f"flagged {nl.get('check')}")
# the parser read every source line again and agreed with the fake AI; the log service answers
ok(d["ai"]["amounts"] == [] and "amount_check" not in nl, f"amounts read again {d['ai'].get('amounts')}")
s, log, _ = req("POST", "/api/services/recipes/amount_log?return_response", {"kind": ["fixed"]})
ok(s == 200 and log["service_response"]["count"] == 0, f"amount log {s} {log}")
ok(d["ai"]["entity"] == "ai_task.fake_ai" and d["ai"]["output"].startswith('{"recipe_found":true') and "SOURCE MATERIAL" in d["ai"]["prompt"], "debug has prompt and raw output")
ok(d["timings"].get("ai") is not None and d["timings"].get("web") is not None and d["status"] == "ready", f"timings {d['timings']}")
# debug.json holds each text once, without indentation; the developer view gets long texts cut
raw = (MEDIA / f"weeknight-chicken-curry-{nl['id']}" / "debug.json").read_text(); rd = json.loads(raw)
ok("material" not in rd and "prompt" not in rd["ai"] and "⟦material⟧" in rd["ai"]["prompt_template"] and rd["ai"]["retry"]["prompt_after"] and "\n " not in raw[:200],
   f"debug.json packed {sorted(rd)} {sorted(rd['ai'])}")
light = req("GET", f"/api/recipes/{nl['id']}/debug")[1]
ok(light["cut"].get("ai.prompt") == len(d["ai"]["prompt"]) and len(light["debug"]["ai"]["prompt"]) == 3000 and "material" not in light["debug"], f"long texts cut {light.get('cut')}")
ok(req("GET", f"/api/recipes/{nl['id']}/debug?field=ai.prompt")[1]["value"] == d["ai"]["prompt"], "one text in full")
vd = req("GET", f"/api/recipes/{b['id']}/debug")[1]["debug"]
ok(vd["transcript"] == "spoken: two cups of rice" and "download" in vd["timings"] and "transcribe" in vd["timings"] and vd["shared"], f"video debug {vd.get('transcript')} {vd.get('timings')}")
ed = req("GET", f"/api/recipes/{h_['id']}/debug")[1]["debug"]
ok(ed["status"] == "error" and "NO_RECIPE" in ed["input_text"], f"debug kept for a failed recipe {ed.get('status')}")
s, x, _ = req("POST", f"/api/recipes/{nl['id']}/debug/rerun", {"instruction": "Always say hello"})
ok(s == 200 and x["fields"]["title"] == "Weeknight Chicken Curry" and x["prompt"].rstrip().endswith("Always say hello"), f"rerun with instruction {s}")
s, x, _ = req("POST", f"/api/recipes/{nl['id']}/debug/rerun", {"prompt": d["ai"]["prompt"].replace("Weeknight Chicken Curry", "Renamed Curry")})
ok(s == 200 and x["fields"]["title"] == "Renamed Curry", f"rerun with edited prompt {s} {x if s != 200 else ''}")
ok(req("GET", f"/api/recipes/{nl['id']}")[1]["title"] == "Weeknight Chicken Curry", "rerun saves nothing")
s, r, _ = req("POST", f"/api/recipes/{nl['id']}/debug/apply"); time.sleep(0.5)
ok(s == 200 and r["title"] == "Renamed Curry" and (MEDIA / f"renamed-curry-{nl['id']}" / "debug.json").is_file(), f"apply saves and renames {s}")
s, r, _ = req("POST", f"/api/recipes/{nl['id']}/debug/apply"); ok(s == 400, f"apply needs a new run {s}")
s, _, _ = req("GET", f"/api/recipes/media/{nl['id']}/debug.json"); ok(s == 404, f"debug.json is not served as media {s}")
req("DELETE", f"/api/recipes/{nl['id']}")
# M lean mode is gone (Dec 2026): its option is refused, a re-run reads the classic way
s, r, _ = req("POST", "/api/recipes/settings", {"options": {"extraction_mode": "lean"}}); ok(s == 400, f"the old extraction option is refused {s}")
s, x, _ = req("POST", f"/api/recipes/{b['id']}/debug/rerun", {})
ok(s == 200 and "CRITICAL RULES" in x["prompt"] and "mode" not in x and "prepared" not in x, f"re-run reads the classic way {s}")
# share as PDF: text, source link, scaled amounts, nothing personal
import re, zlib
def pdf_content(data):
    return b"".join(zlib.decompress(m) for m in re.findall(rb"/Filter /FlateDecode /Length \d+ >>\nstream\n(.*?)\nendstream", data, re.S))
req("PATCH", f"/api/recipes/{a['id']}", {"my_notes": "SECRETNOTE", "rating": 5})
s, doc, h = req("GET", f"/api/recipes/{a['id']}/pdf", raw=True)
ok(s == 200 and doc.startswith(b"%PDF") and doc.rstrip().endswith(b"%%EOF") and h.get("Content-Type") == "application/pdf", f"pdf {s}")
ok(".pdf" in h.get("Content-Disposition", "") and b"/DCTDecode" in doc and b"/URI (" + FIX.encode() in doc, "pdf has a file name, the picture and the source link")
text = pdf_content(doc)
now = req("GET", f"/api/recipes/{a['id']}")[1]  # earlier checks renamed it
base = int(now["servings"])
ok(b"(Ingredients)" in text and f"({now['title'].split()[0]})".encode() in text and f"({base} servings)".encode() in text and b"SECRETNOTE" not in text, "pdf text, without personal notes")
s, doc2, _ = req("GET", f"/api/recipes/{a['id']}/pdf?servings={base * 2}", raw=True)
ok(s == 200 and f"({base * 2} servings)".encode() in pdf_content(doc2), "pdf follows the chosen servings")
s, _, _ = req("GET", f"/api/recipes/{a['id']}/pdf", auth=False, raw=True); ok(s == 401, f"pdf needs a token {s}")
s, _, _ = req("GET", "/api/recipes/nope/pdf", raw=True); ok(s == 404, f"pdf of an unknown recipe {s}")
# N editing by hand: ingredients, steps, tips, alternatives, and getting versions back
s, r, _ = req("POST", "/api/recipes", {"url": FIX + "/p/curry.html", "force": True}); e = wait(r["id"])
url = f"/api/recipes/{e['id']}"
ok(e.get("restore") is None and "versions" not in e, "nothing to restore yet")
items = e["ingredient_groups"][0]["items"]
groups = [{"name": "Curry", "items": [items[0], {"line": "1 cup Thai basil, torn"}]}, {"name": "Salad", "items": [{"line": "2 tbsp rice vinegar"}]}]
steps = [dict(e["steps"][0], tip="Use the big pan"),
         {"text": "Simmer on the stove for 25 minutes.", "label": "Stove"},
         {"text": "Or put it in the oven.", "label": "Oven", "alt": True, "manual_timers": True, "timers": [{"seconds": 2400}]}]
s, pre, _ = req("POST", "/api/recipes/parse", {"lines": [{"line": "1 cup Thai basil"}], "texts": ["Fry for 3 minutes."]})
ok(s == 200 and pre["items"][0]["unit"] == "ml" and pre["timers"][0][0]["seconds"] == 180, f"parse preview {s} {pre}")
s, r, _ = req("PATCH", url, {"ingredient_groups": groups, "steps": steps, "my_notes": "Less salt", "base_updated": e["updated"]})
ok(s == 200 and r["restore"] == "original" and "versions" not in r, f"edit saved {s} {r if s != 200 else ''}")
new = r["ingredient_groups"][0]["items"]
ok(new[0] == items[0] and new[1]["name"] == "Thai basil" and new[1]["qty"] == 240 and new[1]["original"] == "1 cup" and r["ingredient_groups"][1]["name"] == "Salad", f"ingredients {new}")
ok(r["steps"][1]["timers"][0]["seconds"] == 1500 and r["steps"][2]["alt"] and r["steps"][2]["timers"][0]["seconds"] == 2400 and r["steps"][0]["tip"] == "Use the big pan", f"steps {r['steps']}")
s, _, _ = req("PATCH", url, {"title": "x", "base_updated": "2000-01-01T00:00:00+00:00"}); ok(s == 409, f"stale edit refused {s}")
s, _, _ = req("PATCH", url, {"steps": [{"text": "a", "timers": [{"seconds": -1}]}]}); ok(s == 400, f"bad edit refused {s}")
s, doc, _ = req("GET", url + "/pdf?units=original", raw=True); text = pdf_content(doc)
ok(b"(2A)" in text and b"(2B)" in text and b"(OVEN)" in text and b"(cup)" in text and b"big pan" not in text and b"(Less)" not in text, "pdf: 2A/2B, cups, no tips of your own")
s, r, _ = req("POST", url + "/restore", {"which": "original"})
ok(s == 200 and r["ingredient_groups"] == e["ingredient_groups"] and r["restore"] == "mine" and r["my_notes"] == "Less salt", f"original restored {s}")
ok(r["steps"][0].get("tip") == "Use the big pan", "a step tip stays on the restored step")
s, r, _ = req("POST", url + "/restore", {"which": "mine"}); ok(s == 200 and r["ingredient_groups"][1]["name"] == "Salad" and r["restore"] == "original", f"my version restored {s}")
s, _, _ = req("POST", url + "/restore", {"which": "mine"}); ok(s == 400, f"nothing else to restore {s}")
req("POST", url + "/retry"); time.sleep(1); r = wait(e["id"])
ok(r["status"] == "ready" and r["restore"] == "mine" and r["ingredient_groups"] == e["ingredient_groups"], f"read again replaces, keeps your version {r.get('restore')}")
ok(r["my_notes"] == "Less salt" and r["steps"][0].get("tip") == "Use the big pan", f"tips survive reading again {r['my_notes']} {r['steps'][0]}")
s, r, _ = req("POST", url + "/restore", {"which": "mine"}); ok(s == 200 and r["ingredient_groups"][1]["name"] == "Salad", "and your version comes back")
s, _, _ = req("POST", url + "/debug/rerun", {}); s, r, _ = req("POST", url + "/debug/apply")
ok(s == 200 and r["restore"] == "mine" and r["my_notes"] == "Less salt", f"developer apply keeps your version too {s} {r.get('restore') if s == 200 else r}")

# tags set through the service
svc = lambda tags: req("POST", "/api/services/recipes/set_tags", {"id": e["id"], "tags": tags})[0]
ok(svc(["Asian", "Main", "Vegetarian"]) == 200 and req("GET", url)[1]["tags"] == ["Main", "Vegetarian", "Asian"], "set_tags saves in chip order")
ok(svc(["Chicken", "Pork"]) != 200 and svc(["Nope"]) != 200 and req("GET", url)[1]["tags"] == ["Main", "Vegetarian", "Asian"], "set_tags refuses bad tags")

# "This week": add, keep the date, remove, restart (expiry itself is in test_parser.py)
from datetime import datetime, timedelta, timezone
in_list = lambda: next(x for x in req("GET", "/api/recipes")[1]["recipes"] if x["id"] == e["id"])
week = lambda on: req("PATCH", url, {"this_week": on})
before = req("GET", url)[1]
ok(before["week_until"] is None and in_list()["week_until"] is None, "not on This week")
s, r, _ = week(True)
left = datetime.fromisoformat(r["week_until"]) - datetime.now(timezone.utc)
ok(s == 200 and timedelta(days=7, minutes=-1) < left <= timedelta(days=7), f"added for 7 days {s} {left}")
ok(r["updated"] == before["updated"] and "week_added" not in r and in_list()["week_until"] == r["week_until"], "in the list, not counted as an edit")
time.sleep(1.1)
ok(week(True)[1]["week_until"] == r["week_until"], "adding again keeps the date")
ok(week(False)[1]["week_until"] is None and in_list()["week_until"] is None, "removed")
ok(week(True)[1]["week_until"] > r["week_until"], "adding again after removing restarts the count")
ok(week("yes")[0] == 400 and req("PATCH", "/api/recipes/nope", {"this_week": True})[0] == 404, "bad This week requests refused")
s, r, _ = req("PATCH", url, {"this_week": False, "favorite": True}); ok(s == 200 and r["week_until"] is None and r["favorite"], "together with another change")
ok(req("GET", url)[1]["title"] == before["title"], "the recipe itself is untouched")

# recipes.get: the stored ingredients and steps for the MCP connector, read only
get = lambda **body: req("POST", "/api/services/recipes/get?return_response", body)
time.sleep(1.5)  # earlier changes are written by now
store_file = CONFIG / ".storage" / "recipes.recipes"
store_was = (store_file.stat().st_mtime_ns, store_file.read_bytes())
full = req("GET", url)[1]
s, r, _ = get(id=e["id"]); r = r["service_response"] if s == 200 else r
ok(s == 200 and r["count"] == 1 and r["not_found"] == [], f"get one recipe {s} {r if s != 200 else ''}")
one = r["recipes"][0]
ok(sorted(one) == sorted(["id", "title", "status", "updated", "servings", "servings_text", "total_min", "tags", "source_url",
                          "week_until", "check", "ingredient_groups", "steps", "prep"]), f"get: only the listed fields {sorted(one)}")
ok(all(one[k] == full.get(k) for k in ("id", "title", "status", "updated", "servings", "total_min", "tags", "check", "week_until")), "get: same as the app")
ok([{k: v for k, v in i.items() if k != "staple"} for g in one["ingredient_groups"] for i in g["items"]] == [i for g in full["ingredient_groups"] for i in g["items"]]
   and {i["name"] for g in one["ingredient_groups"] for i in g["items"] if i["staple"]} == set(full["staple_names"]), "get: amounts as stored, staples marked")
ok([x["text"] for x in one["steps"]] == [x["text"] for x in full["steps"]] and one["steps"], "get: steps")
s, r, _ = get(id=[e["id"], "nope", a["id"], e["id"], "nope"], include_steps=False); r = r["service_response"]
ok([x["id"] for x in r["recipes"]] == [e["id"], a["id"]] and r["count"] == 2 and r["not_found"] == ["nope"], f"get: order kept, doubles dropped, unknown listed {r['not_found']}")
ok(all("steps" not in x and "prep" not in x and x["ingredient_groups"] for x in r["recipes"]), "get: without steps")
ok(HOOK not in json.dumps(r) and "authSig" not in json.dumps(r), "get: no webhook or signed links")
s, r, _ = get(this_week=True); ok(s == 200 and r["service_response"] == {"count": 0, "not_found": [], "recipes": []}, f"get: empty This week {s} {r}")
bad = [get(), get(this_week=False), get(id=[]), get(id=e["id"], this_week=True), get(id=["x"] * 101)]
ok(all(x[0] >= 400 for x in bad), f"get: bad selectors refused {[(x[0], x[1]) for x in bad]}")
ok(req("POST", "/api/services/recipes/get", {"id": e["id"]})[0] == 400, "get: only with a response")
time.sleep(1.5)
ok((store_file.stat().st_mtime_ns, store_file.read_bytes()) == store_was, "get: nothing saved or changed")
added = week(True)[1]
s, r, _ = get(this_week=True); r = r["service_response"]
ok(r["count"] == 1 and r["recipes"][0]["id"] == e["id"] and r["recipes"][0]["week_until"] == added["week_until"], f"get: This week {r['count']}")
week(False)

# cooked log: once per day, undo, shared through the list, not an edit
from datetime import date
log = lambda body: req("PATCH", url, body)
before = req("GET", url)[1]
ok(before["times_cooked"] == 0 and before["last_cooked"] is None and in_list()["times_cooked"] == 0, "never cooked")
s, r, _ = log({"cooked": True}); today = r["last_cooked"]
ok(s == 200 and r["times_cooked"] == 1 and abs((date.fromisoformat(today) - date.today()).days) <= 1, f"logged today {s} {today}")
ok(r["updated"] == before["updated"] and "cooked" not in r and in_list()["times_cooked"] == 1 and in_list()["last_cooked"] == today, "in the list, not counted as an edit")
ok(log({"cooked": True})[1]["times_cooked"] == 1, "twice on a day counts once")
s, r, _ = log({"cooked": True, "date": "2025-01-05"}); ok(s == 200 and r["times_cooked"] == 2 and r["last_cooked"] == today, "an earlier day")
s, r, _ = log({"cooked": False, "date": today}); ok(s == 200 and r["times_cooked"] == 1 and r["last_cooked"] == "2025-01-05", "undo takes out that day")
ok(log({"cooked": False, "date": "2025-01-05"})[1]["times_cooked"] == 0, "back to never")
ok([log(b)[0] for b in ({"cooked": "yes"}, {"cooked": True, "date": "soon"}, {"cooked": True, "date": "2099-01-01"}, {"cooked": True, "favorite": True})] == [400] * 4
   and req("PATCH", "/api/recipes/nope", {"cooked": True})[0] == 404, "bad cooked requests refused")

# pantry staples: a list on the server, the recipe says which of its ingredients are in it
s, r, _ = req("GET", "/api/recipes/staples"); ok(s == 200 and "salt" in r["staples"], f"starting staples {s}")
start = r["staples"]
ok(in_list()["ingredients"] == [i["name"] for g in before["ingredient_groups"] for i in g["items"]], f"ingredient names in the list {in_list()['ingredients']}")
name = before["ingredient_groups"][0]["items"][0]["name"]
s, r, _ = req("POST", "/api/recipes/staples", {"staples": [" " + name.upper(), "salt", "salt", ""]}); ok(s == 200 and r["staples"] == [name.lower(), "salt"], f"own staples {r}")
ok(name in req("GET", url)[1]["staple_names"], "recipe names its staples")
s, _, _ = req("POST", "/api/recipes/staples", {"staples": "salt"}); ok(s == 400, f"bad staples refused {s}")
s, r, _ = req("POST", "/api/recipes/staples", {"staples": None}); ok(s == 200 and r["staples"] == start, "back to the starting list")
whole = {k: v for k, v in req("GET", url)[1].items() if k in ("title", "servings", "ingredient_groups", "steps")}
# "Check this": no servings and a missing amount are flagged, "It's fine" is not an edit
req("PATCH", url, {"servings": None, "ingredient_groups": [{"items": [{"line": "tofu"}, {"line": "salt to taste"}]}], "steps": [{"text": "Fry the tofu."}]})
r = req("GET", url)[1]
ok(r["check"] == ["No amount for tofu", "No number of servings"] and in_list()["check"] == r["check"], f"flagged {r['check']}")
s, f_, _ = req("PATCH", url, {"check_ok": True}); ok(s == 200 and f_["check"] == [] and f_["updated"] == r["updated"] and "check_ok" not in f_ and in_list()["check"] == [], f"dismissed {s}")
ok(req("PATCH", url, {"check_ok": "yes"})[0] == 400, "bad check_ok refused")

# guided fixing: suggestions, an estimate only when asked, fine per problem, everything saved as one edit
ck = url + "/check"
s, r, _ = req("PATCH", url, {"servings": 4, "ingredient_groups": [{"items": [{"line": x} for x in ("red lentils", "smoked paprika", "12 tsp cumin", "2 onions", "300 g kale")]}],
    "steps": [{"text": "Fry the onions with the cumin and paprika. Add the lentils."}, {"text": "Bake at 180 °C (400 °F)."}]})
ok(s == 200 and r["to_fix"] == 5 and r["check"] == ["No amount for red lentils, smoked paprika", "12 tsp cumin is a lot", "No step uses kale", "Step 2: 180 °C and 400 °F are not the same"], f"new checks {r['check']} {r.get('to_fix')}")
s, c, _ = req("GET", ck)
fixes = {f["id"]: f for f in c["fixes"]}
ok(s == 200 and c["updated"] == r["updated"] and list(fixes) == ["amount:red lentils", "amount:smoked paprika", "odd:12 tsp cumin", "unused:kale", "temperature:180 °c (400 °f)"], f"one by one {s} {list(fixes)}")
ok(fixes["odd:12 tsp cumin"]["suggest"][0]["do"]["line"] == "½ tsp cumin" and not any(x["from"] == "estimate" for f in c["fixes"] for x in f["suggest"]), "suggested without the AI")
s, est, _ = req("POST", ck, {}); ok(s == 200 and set(est["estimates"]) == {"amount:red lentils", "amount:smoked paprika", "unused:kale"}
   and est["estimates"]["amount:red lentils"]["do"] == {"line": "150 g red lentils", "group": 0, "item": 0} and est["estimates"]["amount:red lentils"]["from"] == "estimate", f"estimated {s} {est}")
ok(req("GET", url)[1]["updated"] == r["updated"], "looking and estimating changes nothing")
s, f_, _ = req("PATCH", url, {"check_ok": ["amount:smoked paprika"]}); ok(s == 200 and f_["updated"] == r["updated"] and f_["to_fix"] == 4 and f_["check"][0] == "No amount for red lentils", f"fine for one {f_['check']}")
ok([req("PATCH", url, {"check_ok": k})[0] for k in ([1], [""], {"a": 1}, False)] == [400] * 4, "bad keys refused")
groups = json.loads(json.dumps(r["ingredient_groups"]))
groups[0]["items"][0] = {"line": "200 g red lentils", "was": groups[0]["items"][0]}
groups[0]["items"] += [{"line": "dill"}]
edit_ = {"ingredient_groups": groups, "total_min": 95, "guided": True, "check_ok": ["unused:kale"]}
ok(req("PATCH", url, {**edit_, "base_updated": "2020-01-01T00:00:00+00:00"})[0] == 409 and req("GET", url)[1]["to_fix"] == 4, "changed meanwhile: refused, and nothing is marked fine")
s, f_, _ = req("PATCH", url, {**edit_, "base_updated": r["updated"]})
ok(s == 200 and f_["check"] == ["12 tsp cumin is a lot", "Step 2: 180 °C and 400 °F are not the same"] and f_["total_min"] == 95 and f_["restore"] == "original", f"one edit; dill without an amount is not a new problem {s} {f_ if s != 200 else f_['check']}")
ok(req("PATCH", url, {"total_min": "long"})[0] == 400 and req("GET", "/api/recipes/nope/check")[0] == 404 and req("POST", "/api/recipes/nope/check", {})[0] == 404, "bad requests refused")
req("PATCH", url, {"title": "AI_FAILS stew", "ingredient_groups": [{"items": [{"line": "tempeh"}, {"line": "2 onions"}]}], "steps": [{"text": "Fry the tempeh and onions."}]})
s, m, _ = req("POST", ck, {}); ok(s == 502 and "No estimate" in str(m), f"the AI fails: says so {s} {m}")
req("PATCH", url, whole)  # as it was, for the checks after this and ui_check.js

# your own collections: create, rename, members, delete keeps the recipes
coll = "/api/recipes/collections"
for c in req("GET", coll)[1]["collections"]:
    req("DELETE", f"{coll}/{c['id']}")
before = req("GET", url)[1]
s, r, _ = req("POST", coll, {"name": " Guests "}); ok(s == 201 and r["collections"] == [{"id": r["id"], "name": "Guests"}], f"created {s} {r}")
guests = r["id"]
prep = req("POST", coll, {"name": "Meal prep"})[1]["id"]
ok([req("POST", coll, {"name": n})[0] for n in ("", "guests")] + [req("POST", coll, {})[0]] == [400] * 3, "bad names refused")
member = lambda cid, on: req("PATCH", url, {"collection": cid, "member": on})
s, r, _ = member(guests, True); ok(s == 200 and r["collections"] == [guests] and r["updated"] == before["updated"], f"added, not an edit {s}")
member(prep, True)
listed = req("GET", "/api/recipes")[1]
ok(in_list()["collections"] == [guests, prep] and [c["name"] for c in listed["collections"]] == ["Guests", "Meal prep"], "in several, and in the list")
ok(req("GET", url)[1]["all_collections"] == listed["collections"], "a recipe carries the names")
ok(member(prep, False)[1]["collections"] == [guests], "taken out")
ok(member("c-none", True)[0] == 404 and req("PATCH", url, {"collection": guests})[0] == 400 and member(guests, "yes")[0] == 400, "bad member requests refused")
s, r, _ = req("PATCH", f"{coll}/{guests}", {"name": "Friends"}); ok(s == 200 and r["collections"][0] == {"id": guests, "name": "Friends"}, f"renamed {s}")
ok(req("PATCH", f"{coll}/{guests}", {"name": "Meal prep"})[0] == 400 and req("PATCH", f"{coll}/c-none", {"name": "x"})[0] == 404, "bad renames refused")
n = len(req("GET", "/api/recipes")[1]["recipes"])
s, r, _ = req("DELETE", f"{coll}/{guests}"); ok(s == 200 and [c["id"] for c in r["collections"]] == [prep], f"deleted {s}")
ok(len(req("GET", "/api/recipes")[1]["recipes"]) == n and req("GET", url)[1]["collections"] == [], "the recipe stays, out of the collection")
ok(req("DELETE", f"{coll}/{guests}")[0] == 404, "delete twice")
req("DELETE", f"{coll}/{prep}")

# Albert Heijn: products for the ticked ingredients (the invented list of dev/fixtures/ah.json, fake AI answers)
kept = req("GET", url)[1]
with_updated = lambda body: {"updated": req("GET", url)[1]["updated"], **body}
plan = lambda body: req("POST", url + "/ah/plan", with_updated(body))
def ah_test(**data):
    s, r, _ = req("POST", "/api/services/fake_ai/ah_test?return_response", data)
    return r["service_response"]
def ah(path, body):
    body = with_updated(body)
    end = time.time() + 60
    while time.time() < end:
        s, r, _ = req("POST", path, body)
        if s != 200 or not r.get("pending"): return s, r
    raise SystemExit("AH products: timeout")
key = "k" + uuid.uuid4().hex[:6]  # names no earlier run saved a match for (the fake AI ignores it)
def groups(*names):
    req("PATCH", url, {"servings": 4, "ingredient_groups": [{"items": [{"line": x} for x in names]}]})
    items = [i for g in req("GET", url)[1]["ingredient_groups"] for i in g["items"]]
    return [{"i": n, "name": i["name"]} for n, i in enumerate(items)]
lines = groups(*(f"{x} {key}" for x in ("400 ml coconut milk", "3 onions", "2 cloves garlic", "200 g mystery", "1 bunch thai basil")))
asked = ah_test(forget_pictures=True)["ai_calls"]
s, r = ah(url + "/ah", {"servings": 8, "lines": lines})
ok(ah_test()["ai_calls"] - asked == 2, "a first match takes two AI calls")
ok(s == 200 and r["ai"] == "ok" and r["fetched"], f"AH products {s} {str(r)[:200]}")
prod = {p["lines"][0]: p for p in r["products"]}
ok(prod[0]["name"] == "Proef Kokosmelk" and prod[0]["size"] in ("400 ml", "200 ml") and prod[0]["packs"] * int(prod[0]["size"][:3]) == 800, f"packs for 8 servings {prod.get(0)}")
ok(prod[1]["packs"] == 2 and not prod[1]["check"] and prod[2]["packs"] == 1 and prod[2]["check"], f"6 onions are 2 packs, cloves are to check {prod[1]} {prod[2]}")
ok(prod[4]["unsure"] and r["missing"] == [{"i": 3, "why": "none"}], f"a substitute is not sure, no product {r['missing']}")
ok(len(r["shortlists"]["2"]) <= 12 and r["shortlists"]["2"][0][1] == "Proef Knoflook", "shortlist")
milk = r["shortlists"]["0"][1][0]
s, c, _ = plan({"servings": 8, "lines": r["lines"], "choice": {"lines": [0], "product": milk}})
ok(s == 200 and next(p for p in c["products"] if p["lines"] == [0])["id"] == milk, f"another product {s}")
s, c, _ = plan({"servings": 8, "lines": c["lines"], "choice": {"lines": [1], "product": None}})
ok(s == 200 and {"i": 1, "why": "not_at_ah"} in c["missing"], f"not at AH {s}")
asked = ah_test()["ai_calls"]
s, r = ah(url + "/ah", {"servings": 4, "lines": lines[:3]})
ok(ah_test()["ai_calls"] == asked, "saved matches need no AI call")
ok([p["id"] for p in r["products"]][0] == milk and r["missing"] == [{"i": 1, "why": "not_at_ah"}], f"your choices are remembered {r['products'][0]}")
bad = [{"lines": lines}, {"lines": lines, "choice": {"lines": [0], "product": 5}}, {"lines": lines, "choice": {"lines": [99], "product": None}}, {"lines": lines, "choice": {"lines": [0]}}]
ok([plan(b)[0] for b in bad] == [400] * 4, "bad choices refused")
ok([req("POST", url + "/ah", b)[0] for b in ({}, {"lines": lines}, [], with_updated({"lines": [{"i": 99, "name": "x"}]}))] == [400] * 4 and req("POST", "/api/recipes/nope/ah", {"lines": lines})[0] == 404, "bad lines refused")
s, r, _ = req("POST", "/api/recipes/ah/search", {"q": "kokosmelk"}); ok(s == 200 and r["products"][0][1] == "Proef Kokosmelk", f"AH search {s}")
ok(req("POST", "/api/recipes/ah/search", {"q": 5})[0] == 400 and req("POST", "/api/recipes/ah/search", {"q": "x"}, auth=False)[0] == 401, "AH search: bad and signed out")
lines = groups(f"200 g AI_FAILS {key}", "1 rijpe citroen")
s, r = ah(url + "/ah", {"servings": 4, "lines": lines})
ok(s == 200 and r["ai"] == "failed" and not r["products"] and {"i": 1, "why": "choose"} in r["missing"] and r["shortlists"]["1"][0][1] == "Proef Citroen",
   f"the AI failed: nothing is guessed, the search results are there {r['missing']}")
old = with_updated({"servings": 4, "lines": lines[1:]})
time.sleep(1.1)  # "updated" counts in seconds
s, r = ah(url + "/ah", {"servings": 4, "lines": groups(f"1 unicorn {key}")})
ok(s == 200 and r["ai"] == "ok" and not r["products"] and r["missing"] == [{"i": 0, "why": "none"}], f"an ID outside the shortlist is refused {r['missing']}")
ok([req("POST", url + p, {**old, **b})[0] for p, b in (("/ah", {}), ("/ah/plan", {"choice": {"lines": [1], "product": None}}))] == [409, 409], "409 when the recipe changed")
# the download fails: an old copy goes on, without one it says so
lines = groups(f"1 garlic {key}")
before = ah_test(file="gone.json", old=True)
s, r = ah(url + "/ah", {"lines": lines}); ok(s == 200 and r["products"] and ah_test()["checked"] == before["checked"], f"download failed, the old copy is used {s}")
ah_test(forget=True)
s, r = ah(url + "/ah", {"lines": lines}); ok(s == 502 and "download" in r, f"download failed, no copy {s} {r}")
ah_test(file="ah.json")
s, r = ah(url + "/ah", {"lines": lines}); ok(s == 200 and r["products"], f"the next try downloads it {s}")
time.sleep(1.5)
disk = json.loads((CONFIG / ".storage" / "recipes.recipes").read_text())["data"]
ok(disk["ah_matches"][f"coconut milk {key}"]["by"] == "you" and disk["ah_matches"][f"garlic {key}"]["by"] == "ai" and "products" not in disk, "matches saved, products not in the recipes' Store")
# product pictures: links you import yourself, sent with the products (only their text, nothing is fetched)
def pictures(value, token=None):
    s, r, _ = req("POST", "/api/services/recipes/set_ah_pictures?return_response", {"pictures": value}, headers={"Authorization": "Bearer " + token} if token else None, auth=not token)
    return s, r["service_response"] if s == 200 else r
photo = lambda name: f"https://static.ah.nl/dam/product/AHI_TEST_{name}?fileType=binary"
garlic = r["products"][0]["id"]
ok(r["products"][0]["icon"] == "onion" and r["products"][0]["picture"] is None, f"an icon without a picture {r['products'][0]}")
s, p = pictures({f"wi{garlic}": photo("A"), "wi900013": photo("B")}); ok(s == 200 and p == {"saved": 2, "removed": 0, "total": 2}, f"pictures imported {s} {p}")
s, p = pictures({"wi900032": photo("C")}); ok(p == {"saved": 1, "removed": 0, "total": 3}, f"a second import adds {p}")
s, p = pictures({"wi900032": None, "wi5": None}); ok(p == {"saved": 0, "removed": 1, "total": 2}, f"null removes one {p}")
s, p = pictures({"wi900001": photo("D"), "wi900002": "https://example.com/x.jpg"}); ok(s == 400 and pictures({})[1]["total"] == 2, f"one bad link: nothing saved {s}")
guest = req("POST", "/api/services/fake_ai/guest_token?return_response", {})[1]["service_response"]["token"]
ok(req("GET", "/api/recipes", headers={"Authorization": "Bearer " + guest}, auth=False)[0] == 200, "the guest can use the app")
s, p = pictures({"wi900001": photo("D")}, guest); ok(s == 401 and pictures({})[1]["total"] == 2, f"only an admin can import {s}")
ah_test(old=True)
s, r = ah(url + "/ah", {"lines": lines}); now = ah_test()["checked"]
ok(now > "2026-01-02" and pictures({})[1]["total"] == 2, f"the pictures survive a product refresh {now}")
s, r = ah(url + "/ah", {"lines": lines})
ok(r["products"][0]["picture"] == photo("A") and r["shortlists"]["0"][0][4:] == ["onion", photo("A")], f"picture with the product and the shortlist {r['products'][0]}")
s, c, _ = plan({"lines": r["lines"], "choice": {"lines": [0], "product": garlic}}); ok(s == 200 and c["products"][0]["picture"] == photo("A"), "and after a choice")
s, r, _ = req("POST", "/api/recipes/ah/search", {"q": "kokosmelk"}); ok({x[0]: x[5] for x in r["products"]}[900013] == photo("B"), "and in the search")
time.sleep(1.5)
# photos of the other products: asked at Albert Heijn (a pretend one) and kept, yours first
def photos(ids, **kw): return req("POST", "/api/recipes/ah/photos", {"ids": ids}, **kw)
ah_test(photos={"900001": "X", str(garlic): "Y"})
s, r, _ = photos([900001, 900002, garlic, 5]); link = "https://static.ah.nl/dam/product/AHI_TEST_X?rendition=200"
ok(s == 200 and r["photos"] == {"900001": link, str(garlic): photo("A")} and ah_test()["photos_asked"] == [["900001", "900002"]], f"photos asked for what is not known {s} {r}")
s, r, _ = photos([900001, 900002]); ok(r["photos"] == {"900001": link} and len(ah_test()["photos_asked"]) == 1, "and only once, also when there is none")
s, r, _ = req("POST", "/api/recipes/ah/search", {"q": "gele ui"}); ok({x[0]: x[5] for x in r["products"]}[900001] == link, "a found photo comes with the search")
ok(pictures({})[1]["total"] == 2, "an import counts only yours")
ah_test(status=500)
s, r, _ = photos([900003, 900001]); ok(s == 200 and r["photos"] == {"900001": link}, f"Albert Heijn down: what we have {s}")
ah_test(status=200); photos([900003]); ok(len(ah_test()["photos_asked"]) == 2, "and it is left alone for a while")
ok([photos(x)[0] for x in (None, "x", ["1"], [True], [1.5], list(range(61)))] == [400] * 6 and photos([1], auth=False)[0] == 401, "bad photo requests refused")
time.sleep(0.5)
kept_pictures = json.loads((CONFIG / ".storage" / "recipes.ah_pictures").read_text())["data"]["pictures"]
ok(kept_pictures == {str(garlic): photo("A"), "900013": photo("B")}, f"in their own Store {kept_pictures}")
ah_test(forget_pictures=True)
req("PATCH", url, {"ingredient_groups": kept["ingredient_groups"], "servings": kept["servings"]})

# which functions are used: only names from the list, only counts (usage.py)
def usage_of(name):
    view = req("GET", "/api/recipes/usage")[1]
    return next(f for g in view["groups"] for f in g["functions"] if f["id"] == name)
day, run = time.strftime("%Y-%m-%d"), uuid.uuid4().hex[:12]
batch = lambda counts, i=1, side="phone": {"id": f"{run}{i}", "days": {day: {side: counts}}}
before = usage_of("menu.pdf")["counts"]
s, r, _ = req("POST", "/api/recipes/usage", batch({"menu.pdf": 2, "Weeknight Chicken Curry": 1})); ok(s == 200 and r == {"counted": True, "refused": 1}, f"usage counted, an unknown name refused {s} {r}")
s, r, _ = req("POST", "/api/recipes/usage", batch({"menu.pdf": 2})); ok(s == 200 and r["counted"] is False, f"the same batch again counts once {r}")
s, r, _ = req("POST", "/api/recipes/usage", batch({"menu.pdf": 1}, 2, "wide"), headers={"Authorization": "Bearer " + guest}, auth=False); ok(s == 200, f"anyone's use counts {s}")
now = usage_of("menu.pdf")
ok([now["counts"][p][i] - before[p][i] for p in ("7", "30", "all") for i in (0, 1)] == [2, 1] * 3 and now["last"], f"usage in the overview {now}")
ok("Curry" not in json.dumps(req("GET", "/api/recipes/usage")[1]), "no recipe in the overview")
ok(req("GET", "/api/recipes/usage", headers={"Authorization": "Bearer " + guest}, auth=False)[0] == 403, "the overview is for admins")
ok(req("POST", "/api/recipes/usage", batch({"menu.pdf": 1}, 3), auth=False)[0] == 401, "usage: signed out")
ok([req("POST", "/api/recipes/usage", b)[0] for b in ([], {}, batch({"menu.pdf": -1}, 4), batch({"menu.pdf": "x"}, 5), {"id": "x", "days": {}}, b"{nope")] == [400] * 6, "usage: bad batches refused")
ok(req("POST", "/api/recipes/usage", {**batch({}, 6), "x": "y" * 70000})[0] == 413, "usage: too big refused")

# app shell
s, html, _ = req("GET", "/recipes/", auth=False, raw=True); ok(s == 200 and b"app.js?v=" in html and b"__VERSION__" not in html, "index served")
s, js, h = req("GET", "/recipes/sw.js", auth=False, raw=True); ok(s == 200 and h.get("Service-Worker-Allowed") == "/recipes/", "sw headers")
for name in ("app.css", "edit.css", "edit.js", "usage.js"):
    s, _, _ = req("GET", f"/recipes/static/{name}", auth=False, raw=True); ok(s == 200, f"static {name}")
s, _, _ = req("GET", "/recipes/manifest.webmanifest", auth=False, raw=True); ok(s == 200, "manifest")
s, _, _ = req("GET", "/api/recipes", auth=False); ok(s == 401, "api requires auth")
print("FAILED:", FAIL if FAIL else "none")
sys.exit(1 if FAIL else 0)
