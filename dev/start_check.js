// Checks the start-up pieces that need no browser and no Home Assistant:
//   - sw.js: a fresh list prunes cached pictures and recipe JSON of recipes that are gone
//   - app.js: the saved list copy (ListCopy, applyList) and GlassLight's mutation filter
// Run: node dev/start_check.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const FRONT = path.join(__dirname, "..", "custom_components", "recipes", "frontend");
let failed = 0;
const ok = (cond, what) => { console.log((cond ? "ok   " : "FAIL ") + what); if (!cond) failed++; };

// ------------------------------------------------------------------ sw.js
async function checkServiceWorker() {
  const caches = new Map(); // name -> Map(url -> Response)
  const cacheApi = (name) => {
    if (!caches.has(name)) caches.set(name, new Map());
    const m = caches.get(name), abs = (k) => new URL(typeof k === "string" ? k : k.url, "https://ha.test").href;
    return {
      async match(k) { return m.get(abs(k)); },
      async put(k, res) { m.set(abs(k), res); },
      async keys() { return [...m.keys()].map((url) => ({ url })); },
      async delete(k) { return m.delete(abs(k)); },
      async addAll() {},
    };
  };
  const handlers = {};
  let listBody = { recipes: [{ id: "aaaaaaaaaaaa" }, { id: "bbbbbbbbbbbb" }] };
  const ctx = {
    URL, Response, console, Date, setTimeout,
    self: { location: { origin: "https://ha.test" }, addEventListener: (t, f) => { handlers[t] = f; }, skipWaiting() {}, clients: { claim() {} } },
    caches: { open: async (n) => cacheApi(n), keys: async () => [...caches.keys()], delete: async (n) => caches.delete(n) },
    fetch: async (req) => new Response(JSON.stringify(listBody), { status: 200, headers: { "Content-Type": "application/json" } }),
  };
  vm.runInNewContext(fs.readFileSync(path.join(FRONT, "sw.js"), "utf8"), ctx);

  const img = cacheApi("recipes-img-v1"), data = cacheApi("recipes-data-v1");
  const seed = async () => {
    for (const id of ["aaaaaaaaaaaa", "cccccccccccc"]) {
      await img.put(`/api/recipes/media/${id}/poster.jpg`, new Response("x"));
      await data.put(`/api/recipes/${id}`, new Response("{}"));
      await data.put(`/api/recipes/${id}/pdf`, new Response("%PDF"));
    }
    await data.put("/api/recipes/settings", new Response("{}"));
    await data.put("/api/recipes/staples", new Response("{}"));
    await data.put("/api/recipes", new Response("{}"));
  };
  const fetchList = async (pathname = "/api/recipes") => {
    const waits = [];
    let response;
    handlers.fetch({
      request: { method: "GET", url: "https://ha.test" + pathname },
      respondWith: (p) => { response = p; },
      waitUntil: (p) => waits.push(p),
    });
    await response;
    await Promise.all(waits);
    await new Promise((r) => setTimeout(r, 10)); // the DATA put runs unawaited
  };
  const has = async (cache, p) => !!(await cache.match(p));

  await seed();
  await fetchList("/api/recipes/aaaaaaaaaaaa"); // not the list: nothing is pruned
  ok(await has(img, "/api/recipes/media/cccccccccccc/poster.jpg"), "sw: a recipe response prunes nothing");

  await fetchList();
  ok(await has(img, "/api/recipes/media/aaaaaaaaaaaa/poster.jpg"), "sw: picture of a listed recipe kept");
  ok(!(await has(img, "/api/recipes/media/cccccccccccc/poster.jpg")), "sw: picture of a deleted recipe removed");
  ok(await has(data, "/api/recipes/aaaaaaaaaaaa"), "sw: JSON of a listed recipe kept");
  ok(!(await has(data, "/api/recipes/cccccccccccc")), "sw: JSON of a deleted recipe removed");
  ok(!(await has(data, "/api/recipes/cccccccccccc/pdf")), "sw: PDF of a deleted recipe removed");
  ok(await has(data, "/api/recipes/settings") && await has(data, "/api/recipes/staples"), "sw: settings and staples kept");
  ok(await has(data, "/api/recipes"), "sw: the list itself kept");

  await seed(); // within 10 minutes: no second sweep
  await fetchList();
  ok(await has(img, "/api/recipes/media/cccccccccccc/poster.jpg"), "sw: at most one sweep per 10 minutes");

  // A broken answer never empties the cache.
  vm.runInContext("prunedAt = 0", vm.createContext(ctx));
  listBody = { message: "oops" };
  await fetchList();
  ok(await has(img, "/api/recipes/media/aaaaaaaaaaaa/poster.jpg"), "sw: a list without recipes prunes nothing");
  listBody = { recipes: [{ id: "aaaaaaaaaaaa" }] };
  await fetchList(); // the broken answer did not count as a sweep
  ok(!(await has(img, "/api/recipes/media/cccccccccccc/poster.jpg")) && await has(img, "/api/recipes/media/aaaaaaaaaaaa/poster.jpg"), "sw: the next good list sweeps");
}

// ------------------------------------------------------------------ app.js pieces
function grab(src, start, endMarker) {
  const i = src.indexOf(start);
  if (i < 0) throw new Error("not found in app.js: " + start);
  const j = src.indexOf(endMarker, i);
  return src.slice(i, j + endMarker.length);
}

function checkApp() {
  const src = fs.readFileSync(path.join(FRONT, "app.js"), "utf8");
  const code = [
    grab(src, "const store = {", "\n};\n"),
    grab(src, "function applyList(", "\n}\n"),
    grab(src, "const ListCopy = {", "\n};\n"),
    grab(src, "const glassy = ", ";\n"),
  ].join("\n");
  const ls = new Map();
  let full = false;
  const ctx = {
    localStorage: {
      getItem: (k) => (ls.has(k) ? ls.get(k) : null),
      setItem: (k, v) => { if (full) throw new Error("QuotaExceededError"); ls.set(k, String(v)); },
      removeItem: (k) => ls.delete(k),
    },
    state: { recipes: null, collections: null, admin: false, loadedAt: 0 },
    deleting: new Set(), pendingDelete: null, known: 0,
    JSON, Date, Array,
  };
  ctx.adminKnown = () => { ctx.known++; };
  vm.runInNewContext(code + "\nthis.ListCopy = ListCopy; this.applyList = applyList; this.glassy = glassy;", ctx);
  const { ListCopy } = ctx;

  ok(ListCopy.load() === false && ctx.state.recipes === null, "app: no copy on the first start (splash stays)");
  ls.set("recipes.list", "{not json");
  ok(ListCopy.load() === false, "app: a broken copy is ignored");
  ls.set("recipes.list", JSON.stringify({ at: 5, data: { message: "x" } }));
  ok(ListCopy.load() === false, "app: a copy without recipes is ignored");

  const list = { recipes: [{ id: "a" }, { id: "b" }, { id: "c" }], collections: [{ id: "c-1", name: "Guests" }], is_admin: true };
  ListCopy.save(list);
  ctx.state = { recipes: null, collections: null, admin: false, loadedAt: 0 };
  ctx.deleting.add("b");
  ctx.pendingDelete = { item: { id: "c" } };
  ok(ListCopy.load() === true, "app: the saved copy loads");
  ok(ctx.state.recipes.map((r) => r.id).join() === "a", "app: recipes being deleted stay hidden in the copy");
  ok(ctx.state.collections.length === 1 && ctx.state.admin === true, "app: collections and is_admin come from the copy");
  ok(ctx.state.loadedAt > 0 && Date.now() - ctx.state.loadedAt < 5000, "app: the copy keeps when it was fetched");
  ok(ctx.known >= 1, "app: adminReady is settled by the copy");

  full = true;
  ListCopy.save(list);
  ok(!ls.has("recipes.list"), "app: storage full removes the copy instead of keeping an old one");
  full = false;
  ListCopy.save(list);
  ListCopy.clear();
  ok(!ls.has("recipes.list"), "app: clear (sign-in) removes the copy");

  const el = (cls, kids = []) => ({ nodeType: 1, classList: { contains: (c) => cls.includes(c) }, querySelector: (s) => (s === ".glass" && kids.some((k) => k.includes("glass")) ? {} : null) });
  ok(ctx.glassy({ nodeType: 3 }) === false, "glass: a text change (video time, timer clock) is ignored");
  ok(ctx.glassy(el(["fill"])) === false, "glass: an element without glass is ignored");
  ok(ctx.glassy(el(["icon-btn", "glass"])) === true, "glass: a new glass element counts");
  ok(ctx.glassy(el(["detail"], ["glass"])) === true, "glass: a page with glass inside counts");
}

(async () => {
  await checkServiceWorker();
  checkApp();
  console.log(failed ? `${failed} failed` : "all passed");
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
