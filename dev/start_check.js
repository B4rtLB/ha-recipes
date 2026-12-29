// Checks the start-up pieces that need no browser and no Home Assistant:
//   - sw.js: a fresh list prunes cached pictures and recipe JSON of recipes that are gone
//   - app.js: the saved list copy (ListCopy, applyList) and GlassLight's mutation filter
//   - usage.js: batches of counts, a failed send, going to the background, another page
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

// ------------------------------------------------------------------ usage.js
async function checkUsage() {
  const src = fs.readFileSync(path.join(FRONT, "usage.js"), "utf8");
  const ls = new Map(), KEY = "recipes.use.";
  let now = 1_000_000, answer = 200, access = "tok", posts = [], broken = false;
  // a page of the app: its own timers and listeners, the same localStorage
  const page = () => {
    const timers = new Map(), on = {};
    let n = 0;
    const listen = (type, fn) => { (on[type] ||= []).push(fn); };
    const localStorage = new Proxy({}, {
      get: (_, k) => ({
        getItem: (key) => (ls.has(key) ? ls.get(key) : null),
        setItem: (key, v) => { if (broken) throw new Error("QuotaExceededError"); ls.set(key, String(v)); },
        removeItem: (key) => ls.delete(key),
      })[k],
      ownKeys: () => [...ls.keys()],
      getOwnPropertyDescriptor: () => ({ enumerable: true, configurable: true }),
    });
    const document = { hidden: false, addEventListener: listen };
    class FakeDate extends Date { static now() { return now; } }
    const ctx = {
      localStorage, document, window: { addEventListener: listen }, Math, JSON, Object, Map, Promise, AbortController, Date: FakeDate,
      setTimeout: (fn, ms) => { timers.set(++n, { fn, at: now + ms }); return n; },
      clearTimeout: (id) => timers.delete(id),
      fetch: async (url, opts) => {
        const body = JSON.parse(opts.body);
        posts.push({ url, id: body.id, days: body.days, keepalive: opts.keepalive });
        if (answer === "offline") throw new TypeError("Failed to fetch");
        return { ok: answer < 300, status: answer };
      },
    };
    vm.runInNewContext(src, ctx);
    const usage = ctx.window.UsageCounter({ wide: () => ctx.wide, day: () => "2026-06-20", token: () => access });
    const settle = () => new Promise((r) => setImmediate(r));
    return {
      ctx, usage, document,
      async pass(ms) { now += ms; for (const [id, t] of [...timers]) if (t.at <= now) { timers.delete(id); t.fn(); } await settle(); },
      async fire(type, e = {}) { for (const f of on[type] || []) f(e); await settle(); },
      async hide(hidden) { document.hidden = hidden; await this.fire("visibilitychange"); },
    };
  };
  const phone = (post) => JSON.stringify(post?.days["2026-06-20"]?.phone);
  const kept = () => [...ls.keys()].filter((k) => k.startsWith(KEY)).length;
  const sum = (list) => { const seen = new Map(list.map((p) => [p.id, p])); let n = 0; for (const p of seen.values()) n += p.days["2026-06-20"].phone["recipe.week"] || 0; return n; };

  let p = page();
  p.usage.count("recipe.week"); p.usage.count("recipe.week"); p.usage.count("video.play");
  ok(!posts.length && !kept(), "usage: a tap writes and sends nothing at once");
  await p.pass(1000);
  ok(kept() === 1 && !posts.length, "usage: a second later they are kept on the phone");
  await p.pass(59_000);
  ok(posts.length === 1 && posts[0].url === "/api/recipes/usage" && phone(posts[0]) === '{"recipe.week":2,"video.play":1}' && !kept(), "usage: one batch a minute later, then nothing is kept");
  await p.pass(10 * 60_000);
  ok(posts.length === 1, "usage: nothing to count, nothing sent");
  p.ctx.wide = true;
  p.usage.start(); await p.usage.send(); posts.length = 1; // opening the app counts too
  p.usage.count("recipe.servings", true); await p.pass(3000); p.usage.count("recipe.servings", true); await p.pass(4000); p.usage.count("recipe.servings", true);
  await p.pass(6000); p.usage.count("recipe.servings", true);
  await p.hide(true);
  ok(posts.length === 2 && posts[1].keepalive && JSON.stringify(posts[1].days["2026-06-20"]) === '{"wide":{"recipe.servings":2}}', "usage: sent at once when the app goes to the background; taps in a row count once");
  await p.hide(false);
  await p.pass(60_000);
  ok(posts.length === 2, "usage: back right away is not opening the app");
  await p.hide(true); now += 6 * 60_000; await p.hide(false); await p.pass(60_000);
  ok(posts.length === 3 && posts[2].days["2026-06-20"].wide["app.open"] === 1, "usage: back after a while is");

  // offline, then the same batch again with the same id; new counts wait in another one
  posts = []; answer = "offline"; p = page();
  p.usage.count("recipe.week");
  await p.pass(60_000);
  p.usage.count("recipe.week"); p.usage.count("recipe.week");
  await p.pass(1000);
  ok(posts.length === 1 && kept() === 2, "usage: a failed batch stays, new counts go in the next");
  answer = 200;
  await p.pass(5 * 60_000);
  ok(posts.length === 3 && posts[1].id === posts[0].id && phone(posts[1]) === phone(posts[0]) && sum(posts) === 3 && !kept(), "usage: sent again with the same id, nothing lost or double");
  for (const [status, stays] of [[500, 1], [401, 1], [400, 0], [413, 0]]) {
    answer = status; p = page(); p.usage.count("recipe.week"); await p.usage.send();
    ok(kept() === stays, `usage: status ${status} ${stays ? "keeps the batch" : "lets it go"}`);
    ls.clear();
  }

  // iOS stopped the page before it could send: the next one does
  posts = []; answer = 200; p = page();
  p.usage.count("recipe.week"); p.usage.count("recipe.week");
  await p.pass(1000);
  const next = page();
  next.usage.count("recipe.week");
  await next.usage.send();
  ok(posts.length === 1 && sum(posts) === 1, "usage: a batch of a page that may be alive is left alone");
  now += 3 * 60_000;
  await next.usage.send();
  ok(posts.length === 2 && sum(posts) === 3 && !kept(), "usage: an old one is sent by the next page");
  p.usage.count("recipe.week"); // the first page was only frozen
  await p.usage.send();
  ok(new Set(posts.map((x) => x.id)).size === 3 && sum(posts) === 4, "usage: a page that wakes up goes on with a new batch");

  posts = []; access = null; p = page();
  p.usage.count("recipe.week"); await p.usage.send();
  ok(!posts.length && kept() === 1, "usage: without a valid token nothing is sent, and no sign-in is asked");
  access = "tok"; await p.usage.send();
  ok(posts.length === 1 && !kept(), "usage: and later it is");
  posts = []; broken = true; p = page();
  p.usage.count("recipe.week"); await p.pass(1000); await p.pass(60_000);
  ok(posts.length === 1, "usage: a full storage doesn't matter");
  broken = false; ls.set(KEY + "x", "{not json"); p = page(); p.usage.count("recipe.week"); await p.usage.send();
  ok(!kept(), "usage: a broken batch is cleared");

  // the one listener: what a tap on an element counts as
  posts = []; p = page(); p.usage.start(); p.ctx.wide = false;
  const el = (use, { tag = "BUTTON", field = false, ...rest } = {}) => {
    const self = { tagName: tag, dataset: { use }, disabled: false, matches: () => field, getAttribute: () => null, ...rest };
    return { target: { closest: () => self } };
  };
  const click = (e, type = "click") => p.fire(type, { ...e, type });
  await click(el("recipe.week"));
  for (const e of [el("?menu.delete"), el("-"), el(""), el("menu.pdf", { disabled: true }), el("ah.open", { getAttribute: () => "true" }), el("settings.language", { field: true }),
    el("dev.text", { tag: "SUMMARY", parentElement: { open: true } }), { target: {} }, { target: { closest: () => null } }]) await click(e);
  await click(el("settings.language", { field: true }), "change");
  await click(el("dev.text", { tag: "SUMMARY", parentElement: { open: false } }));
  await p.usage.send();
  ok(phone(posts[0]) === '{"app.open":1,"recipe.week":1,"settings.language":1,"dev.text":1}', `usage: which taps count ${phone(posts[0])}`);
}

(async () => {
  await checkServiceWorker();
  checkApp();
  await checkUsage();
  console.log(failed ? `${failed} failed` : "all passed");
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
