// Counts which functions of the app are used (usage.py keeps them, Settings shows them). Only names
// from the list in usage.py, never a recipe, a text or who it was. A classic script; app.js calls
// UsageCounter(env) and nothing in here may ever stop or slow down the app.
//
// Buttons say what they are in their markup, and one listener counts them all:
//   data-use="recipe.week"     a tap counts (a field: a change; a <summary>: opening it)
//   data-use="?menu.delete"    counted by its handler, once it really happens: Usage.count("menu.delete")
//   data-use="-"               not counted on purpose
//   data-run                   taps in a row count once (+ and −)
// Gestures and screens call Usage.count(name) where they succeed.
//
// Counts are collected in a batch with an id: in memory, a second later also in localStorage, and
// sent a minute later or when the app goes to the background. Without an answer the same batch is
// sent again, and the server counts an id only once, so nothing is lost or counted double.
window.UsageCounter = ({ wide, day, token }) => {
  const PREFIX = "recipes.use.";
  const KEEP_MS = 1000, SEND_MS = 60_000, AGAIN_MS = 5 * 60_000, RUN_MS = 5000;
  const LEFT_MS = 2 * 60_000; // a batch untouched this long was left behind by a page iOS stopped
  const AWAY_MS = 5 * 60_000; // back after this long counts as opening the app
  const quiet = (work) => (...args) => { try { return work(...args); } catch { return undefined; } };
  const newBatch = () => ({ id: Math.random().toString(36).slice(2, 12).padEnd(8, "0") + Date.now().toString(36), days: {}, kept: false });

  let batch = newBatch();
  const sent = new Map(); // batches that wait for an answer: closed, so the same id is always the same counts
  const lastRun = new Map();
  let keepTimer = 0, sendTimer = 0, busy = null, hiddenAt = 0;

  const write = (b) => {
    try { localStorage.setItem(PREFIX + b.id, JSON.stringify({ at: Date.now(), days: b.days })); b.kept = true; }
    catch { /* private mode or full: only in memory */ }
  };
  const keep = quiet(() => {
    clearTimeout(keepTimer); keepTimer = 0;
    if (Object.keys(batch.days).length) write(batch);
  });
  const plan = (ms) => { sendTimer ||= setTimeout(send, ms); };

  const count = quiet((name, run = false) => {
    if (run) {
      const now = Date.now(), again = now - (lastRun.get(name) || 0) < RUN_MS;
      lastRun.set(name, now);
      if (again) return;
    }
    // sent by another page meanwhile (this one was frozen): go on with a new one
    if (batch.kept && localStorage.getItem(PREFIX + batch.id) === null) batch = newBatch();
    const side = (batch.days[day()] ||= {})[wide() ? "wide" : "phone"] ||= {};
    side[name] = (side[name] || 0) + 1;
    keepTimer ||= setTimeout(keep, KEEP_MS);
    plan(SEND_MS);
  });

  // Batches of pages that are gone.
  function leftovers() {
    const found = [];
    for (const key of Object.keys(localStorage)) {
      const id = key.slice(PREFIX.length);
      if (!key.startsWith(PREFIX) || id === batch.id || sent.has(id)) continue;
      let item = null;
      try { item = JSON.parse(localStorage.getItem(key)); } catch { /* broken */ }
      if (!item?.days) localStorage.removeItem(key);
      else if (Date.now() - item.at > LEFT_MS) found.push({ id, days: item.days, kept: true });
    }
    return found;
  }

  async function post(b, access) {
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 20_000);
    try {
      const res = await fetch("/api/recipes/usage", {
        method: "POST", keepalive: true, signal: stop.signal, // keepalive: also while the app is being closed
        headers: { Authorization: "Bearer " + access, "Content-Type": "application/json" },
        body: JSON.stringify({ id: b.id, days: b.days }),
      });
      if (!res.ok && res.status !== 400 && res.status !== 413) return false; // refused for good: let it go
      sent.delete(b.id);
      try { localStorage.removeItem(PREFIX + b.id); } catch { /* private mode */ }
      return true;
    } catch { return false; }
    finally { clearTimeout(timer); }
  }

  // Up to the first await this runs at once: when the app goes to the background there may be no later.
  // It never asks for a new token or signs in: then it waits for the app to do that.
  async function work() {
    clearTimeout(sendTimer); sendTimer = 0;
    keep();
    const access = token();
    if (access) {
      try { for (const b of leftovers()) sent.set(b.id, b); } catch { /* private mode */ }
      if (Object.keys(batch.days).length) { sent.set(batch.id, batch); batch = newBatch(); }
      await Promise.all([...sent.values()].slice(0, 5).map((b) => post(b, access)));
    }
    if (sent.size || Object.keys(batch.days).length) plan(AGAIN_MS);
  }
  function send() { return busy ||= work().catch(() => {}).finally(() => { busy = null; }); }

  const onUse = quiet((e) => {
    const el = e.target.closest?.("[data-use]");
    if (!el || el.matches("input, select, textarea") !== (e.type === "change")) return;
    const name = el.dataset.use;
    if (!name || name === "-" || name[0] === "?" || el.disabled || el.getAttribute("aria-disabled") === "true") return;
    if (el.tagName === "SUMMARY" && el.parentElement.open) return; // closing it
    count(name, "run" in el.dataset);
  });

  return {
    count, send,
    start() {
      // on the way down, before a handler redraws the button or stops the event
      document.addEventListener("click", onUse, true);
      document.addEventListener("change", onUse, true);
      document.addEventListener("visibilitychange", quiet(() => {
        if (document.hidden) { hiddenAt = Date.now(); keep(); send(); return; }
        if (hiddenAt && Date.now() - hiddenAt > AWAY_MS) count("app.open");
      }));
      window.addEventListener("pagehide", keep);
      count("app.open");
    },
  };
};
