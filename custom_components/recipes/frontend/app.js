// Recipes web app — vanilla JS, no build step.
// Signs in with Home Assistant's own OAuth flow, talks to /api/recipes.

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const store = {
  get(key, fallback) {
    try { const v = localStorage.getItem("recipes." + key); return v === null ? fallback : JSON.parse(v); }
    catch { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem("recipes." + key, JSON.stringify(value)); } catch { /* private mode */ }
  },
};

// ------------------------------------------------------------------ icons (SF Symbols-like)
const I = {
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  minus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M5 12h14"/></svg>',
  more: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  collapse: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/></svg>',
  expand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/></svg>',
  back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M15 4l-8 8 8 8"/></svg>',
  play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15a1 1 0 0 0 1.5.86l12.6-7.5a1 1 0 0 0 0-1.72L8.5 3.64A1 1 0 0 0 7 4.5z"/></svg>',
  pause: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4.2" height="16" rx="1.4"/><rect x="13.8" y="4" width="4.2" height="16" rx="1.4"/></svg>',
  soundOn: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M4 9h3.5L12 5v14l-4.5-4H4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18 6a8.5 8.5 0 0 1 0 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  soundOff: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M4 9h3.5L12 5v14l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.2a4.3 4.3 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z"/></svg>',
  heartFill: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.2a4.3 4.3 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  timer: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="13.5" r="7.5"/><path d="M12 9.5v4l2.5 2M10 2.5h4M18.5 6l1.5-1.5"/></svg>',
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L20 20"/></svg>',
  book: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19a1 1 0 0 1 1 1v13.5a.5.5 0 0 1-.5.5H6.5a1 1 0 0 0 0 2H19.5a.5.5 0 0 1 0 1h-13A2.5 2.5 0 0 1 4 18.5z"/></svg>',
  star: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.2a4.3 4.3 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z"/></svg>',
  link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M4 6.5h16M9 6.5V4.5h6v2M6.5 6.5l1 13h9l1-13"/></svg>',
  retry: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3L4.5 9"/><path d="M4.5 4v5h5"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6" stroke-linecap="round"/></svg>',
  starOn: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4L2.8 9.5l6.4-.8z"/></svg>',
  starOff: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4L2.8 9.5l6.4-.8z"/></svg>',
  camera: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h3l1.5-2.5h7L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.6"/></svg>',
  share: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7.5 7.5L12 3l4.5 4.5"/><path d="M5 12v7.5h14V12"/></svg>',
  sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>',
  pot: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 10h16v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4z"/><path d="M2 10h2M20 10h2M9 3.5c0 1.5 1 1.5 1 3M13 3.5c0 1.5 1 1.5 1 3"/></svg>',
  photo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="3"/><circle cx="9" cy="10" r="1.6"/><path d="M21 15l-5-4.5L7 19"/></svg>',
  ready: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6l1.5 1.5L8 5M4 12l1.5 1.5L8 11M4 18l1.5 1.5L8 17M12 6.5h8M12 12.5h8M12 18.5h8"/></svg>',
  cart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4h2.5l2.2 10.5a1.5 1.5 0 0 0 1.5 1.2h7.9a1.5 1.5 0 0 0 1.5-1.1L20.5 8H6.3"/><circle cx="10" cy="20" r="1.3"/><circle cx="17" cy="20" r="1.3"/></svg>',
  pen: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><path d="M4 20l1-4L16 5l3 3L8 19z"/></svg>',
  copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><rect x="8" y="8" width="12" height="12" rx="3"/><path d="M16 5H7a3 3 0 0 0-3 3v9"/></svg>',
  undo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-4"/></svg>',
  code: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5"/></svg>',
  tag: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7a1 1 0 0 1 .7.3l7.6 7.6a1.5 1.5 0 0 1 0 2.1l-6.2 6.2a1.5 1.5 0 0 1-2.1 0L3.8 12.9a1 1 0 0 1-.3-.7z"/><circle cx="8.3" cy="8.3" r="1.4" fill="currentColor"/></svg>',
  week: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10h16M8.5 3.5v3.5M15.5 3.5v3.5M12 12.5v5M9.5 15h5"/></svg>',
  untried: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4.5l1.9 5.1 5.1 1.9-5.1 1.9L11 18.5l-1.9-5.1L4 11.5l5.1-1.9zM18.5 3.5v4M16.5 5.5h4M18.5 17v3.5M16.75 18.75h3.5"/></svg>',
  awhile: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3.5 8.4M3.5 3.8v4.6h4.6M12 7.8V12l3 2"/></svg>',
  weekOn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10h16M8.5 3.5v3.5M15.5 3.5v3.5M8.8 15l2.2 2.2 4.2-4.4"/></svg>',
  shuffle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h3.5c5 0 6 10 11 10H21M3 17h3.5c1.8 0 3-1 4-2.2M13.5 9.2C14.5 8 15.7 7 17.5 7H21M18.5 4L21.5 7l-3 3M18.5 14l3 3-3 3"/></svg>',
  doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/></svg>',
  folderAdd: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2zM12 11v5M9.5 13.5h5"/></svg>',
  paste: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="5" y="4.5" width="14" height="16.5" rx="2.5"/><path d="M9 4.5V3h6v1.5"/></svg>',
};

// ------------------------------------------------------------------ auth (HA OAuth)
// A screen held sideways (kitchen screen, laptop, iPhone on its side): the recipe page puts the
// video (without one: the ingredients) in a fixed column on the right. The only copy of the query:
// app.css styles html.landscape, set here (registered first, so it is set before onShape runs).
const LANDSCAPE = matchMedia("(orientation: landscape) and (min-width: 600px)");
const markLandscape = () => document.documentElement.classList.toggle("landscape", LANDSCAPE.matches);
markLandscape();
LANDSCAPE.addEventListener("change", markLandscape);
const ORIGIN = location.origin;
const CLIENT_ID = ORIGIN + "/";
const REDIRECT = ORIGIN + "/recipes/";

const Auth = {
  tokens: store.get("auth", null),
  save(t) { this.tokens = t; store.set("auth", t); },
  login() {
    ListCopy.clear(); // signing in again (maybe as someone else): the list comes from the server
    const state = Math.random().toString(36).slice(2);
    store.set("oauth_state", state);
    const url = new URL("/auth/authorize", ORIGIN);
    url.searchParams.set("response_type", "code");
    url.searchParams.set("client_id", CLIENT_ID);
    url.searchParams.set("redirect_uri", REDIRECT);
    url.searchParams.set("state", state);
    location.assign(url.toString());
  },
  async tokenRequest(body) {
    const res = await fetch("/auth/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ client_id: CLIENT_ID, ...body }),
    });
    if (!res.ok) throw new Error("auth " + res.status);
    return res.json();
  },
  async handleCallback() {
    const params = new URLSearchParams(location.search);
    const code = params.get("code");
    if (!code) return false;
    history.replaceState(null, "", "/recipes/" + location.hash);
    const t = await this.tokenRequest({ grant_type: "authorization_code", code });
    this.save({ access: t.access_token, refresh: t.refresh_token, exp: Date.now() + t.expires_in * 1000 });
    return true;
  },
  async access() {
    if (!this.tokens) { this.login(); throw new Error("login"); }
    if (Date.now() > this.tokens.exp - 60_000) {
      try {
        const t = await this.tokenRequest({ grant_type: "refresh_token", refresh_token: this.tokens.refresh });
        this.save({ ...this.tokens, access: t.access_token, exp: Date.now() + t.expires_in * 1000 });
      } catch (err) {
        if (String(err).includes("auth 4")) { this.save(null); this.login(); }
        // No network (TypeError): go on, so the service worker can answer from its cache.
        if (!(err instanceof TypeError)) throw err;
      }
    }
    return this.tokens.access;
  },
};

// Which functions are used: usage.js counts, usage.py has the names. Without it the app just goes on.
const Usage = window.UsageCounter?.({
  wide: () => LANDSCAPE.matches,
  day: () => today(),
  token: () => (Auth.tokens && Date.now() < Auth.tokens.exp - 5000 ? Auth.tokens.access : null),
}) || { count() {}, async send() {}, start() {} };

async function api(path, opts = {}) {
  const token = await Auth.access();
  const headers = { Authorization: "Bearer " + token, ...(opts.headers || {}) };
  let body = opts.body;
  if (body && !(body instanceof FormData) && typeof body !== "string") {
    body = JSON.stringify(body);
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch("/api/recipes" + path, { ...opts, headers, body });
  if (res.status === 401) {
    // sent with an expired token because the refresh could not reach the server: not a sign-out
    if (Auth.tokens && Date.now() > Auth.tokens.exp) throw new Error("Connection lost, try again");
    Auth.save(null); Auth.login(); throw new Error("unauthorized");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.message || "Request failed (" + res.status + ")"), { status: res.status });
  return data;
}

// ------------------------------------------------------------------ helpers
const PLATFORM = { tiktok: "TikTok", instagram: "Instagram", youtube: "YouTube", web: "Web", upload: "Photo", text: "Text", notes: "Notes" };
// >>> amounts (same rules as pdf.py; dev/test_amounts.js runs this block against dev/golden/amounts.json)
const PLURAL = { clove: "cloves", can: "cans", bunch: "bunches", slice: "slices", sprig: "sprigs", stalk: "stalks", piece: "pieces", pinch: "pinches", handful: "handfuls", cup: "cups", sheet: "sheets", leaf: "leaves", packet: "packets", jar: "jars", tin: "tins" };
const unitLabel = (u, q) => (q != null && q > 1 && PLURAL[u]) ? PLURAL[u] : u;
// <<< amounts

function hash(str) { let h = 2166136261; for (const c of str) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; }
function genArt(title, big = false) {
  const h = hash(title || "?");
  const a = h % 360, b = (a + 35 + (h >> 9) % 60) % 360;
  const style = `background: radial-gradient(120% 90% at 0% 0%, hsl(${a} 80% 58%), transparent 60%),
    radial-gradient(120% 120% at 100% 100%, hsl(${b} 75% 42%), transparent 65%), hsl(${(a + b) / 2} 55% 22%);`;
  // On the recipe page the real title sits right below, so the big version has no text.
  return `<div class="gen-art ${big ? "big" : ""}" style="${style}">${big ? "" : esc(title || "")}</div>`;
}

function minutesLabel(min) {
  if (!min) return null;
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `${h} h ${m}` : `${h} h`;
}

function secondsLabel(s) {
  if (s >= 3600) { const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60); return m ? `${h} h ${m} min` : `${h} h`; }
  if (s >= 60) { const m = Math.floor(s / 60), r = s % 60; return r ? `${m}:${String(r).padStart(2, "0")} min` : `${m} min`; }
  return `${s} sec`;
}

function clock(s) {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(r).padStart(2, "0");
}

// >>> amounts
const FRACTIONS = [[0.125, "⅛"], [0.25, "¼"], [0.333, "⅓"], [0.5, "½"], [0.667, "⅔"], [0.75, "¾"]];
function formatQty(q, unit) {
  if (q == null) return "";
  const u = (unit || "").toLowerCase();
  const metricBulk = ["g", "ml"].includes(u);
  if (metricBulk) {
    if (q >= 100) return String(Math.round(q / 5) * 5);
    if (q >= 10) return String(Math.round(q));
    return String(Math.round(q * 10) / 10).replace(".", ",");
  }
  if (["kg", "l"].includes(u)) return String(Math.round(q * 100) / 100).replace(".", ",");
  const whole = Math.floor(q), frac = q - whole;
  if (frac < 0.06) return String(whole || (q > 0 ? "" : "0")) || String(Math.round(q * 100) / 100).replace(".", ",");
  if (frac > 0.94) return String(whole + 1);
  const best = FRACTIONS.reduce((a, b) => (Math.abs(b[0] - frac) < Math.abs(a[0] - frac) ? b : a));
  if (Math.abs(best[0] - frac) < 0.06) return (whole ? whole : "") + best[1];
  return String(Math.round(q * 10) / 10).replace(".", ",");
}
// <<< amounts

// low: under the floating buttons, so it does not cover the one just tapped
function toast(msg, ms = 2400, low = false) {
  const el = $("#toast");
  el.className = "glass dense show" + (low ? " low" : "");
  el.textContent = msg;
  GlassLight.update(); // its text is not a change GlassLight watches
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), ms);
}

function lazyImg(src, alt = "") {
  if (!src) return "";
  return `<img src="${esc(src)}" alt="${esc(alt)}" loading="lazy" decoding="async" onload="this.classList.add('loaded')">`;
}

// ------------------------------------------------------------------ state
const state = {
  recipes: null,
  filters: new Set(), // never remembered: the app opens showing everything
  tab: "all",
  search: "",
  searching: false,
  searchUsed: new Set(), // counted once each time the search is opened
  current: null,
  ingsDone: new Set(), // crossed-off ingredients and steps, only while this recipe is open
  stepsDone: new Set(),
  prepDone: new Set(),
  libraryY: 0, // where the library was scrolled to when a recipe was opened
  collections: null, // yours: [{id, name}], null until the list or a recipe is loaded
  listY: {}, // the same for each playlist page, by id
  loadedAt: 0,
  shuffle: null, // {pool, queue, hist, pos, busy, full}: set while a shuffle session runs
  admin: false,
};
let pollTimer = null;

// Whether the signed-in user is a Home Assistant admin (developer view, integration settings):
// the list says so, so this is settled once a list (or the saved copy of one) is in.
let adminKnown;
const adminReady = new Promise((ok) => { adminKnown = ok; });

// While a sheet is open the page behind it must not scroll. iOS ignores
// overflow:hidden on the body in standalone mode, so the body is pinned
// instead and the scroll position is put back afterwards.
const ScrollLock = {
  on: false,
  y: 0,
  lock() {
    if (this.on) return;
    this.on = true;
    this.y = window.scrollY;
    document.body.style.top = -this.y + "px";
    document.documentElement.classList.add("locked");
  },
  unlock() {
    if (!this.on) return;
    this.on = false;
    document.documentElement.classList.remove("locked");
    document.body.style.top = "";
    window.scrollTo(0, this.y);
  },
};

function applyList(data, at) {
  state.recipes = data.recipes.filter((r) => !deleting.has(r.id) && pendingDelete?.item.id !== r.id);
  if (data.tag_groups) setTagGroups(data.tag_groups);
  state.collections = data.collections || [];
  state.admin = !!data.is_admin;
  state.loadedAt = at;
  adminKnown();
}

async function loadList() {
  const data = await api("");
  applyList(data, Date.now());
  ListCopy.save(data);
  schedulePoll();
  return state.recipes;
}

// The last list the server sent, kept on the phone so the library shows the moment the app
// opens; render() then refreshes it in the background (refreshLibrary redraws only on a change,
// so a recipe deleted meanwhile disappears then). Pictures of an old list still load: signed
// links last a week (SIGNED_URL_HOURS) and the service worker answers pictures by path.
const ListCopy = {
  key: "recipes.list",
  save(data) {
    try { localStorage.setItem(this.key, JSON.stringify({ at: Date.now(), data })); }
    catch { this.clear(); } // storage full: no copy is better than an old one
  },
  load() {
    const copy = store.get("list", null);
    if (!Array.isArray(copy?.data?.recipes)) return false;
    applyList(copy.data, copy.at || 0);
    return true;
  },
  clear() { try { localStorage.removeItem(this.key); } catch { /* private mode */ } },
};

function schedulePoll() {
  clearTimeout(pollTimer);
  const busy = (state.recipes || []).some((r) => r.status === "queued" || r.status === "processing");
  if (busy) pollTimer = setTimeout(async () => {
    const before = JSON.stringify(state.recipes.map((r) => [r.id, r.status, r.progress]));
    await loadList().catch(() => {});
    const after = JSON.stringify(state.recipes.map((r) => [r.id, r.status, r.progress]));
    if (before === after || route().name === "detail") return;
    if (route().name === "playlist") return renderPlaylist(false);
    const typing = document.activeElement?.id === "q", grid = $(".grid");
    if (typing && grid) grid.innerHTML = gridHTML(visibleRecipes());
    else if (!typing) renderLibrary(false);
  }, 3000);
}

// ------------------------------------------------------------------ router
function route() {
  const m = location.hash.match(/^#\/r\/([\w-]+)/);
  if (m) return { name: "detail", id: m[1] };
  const list = location.hash.match(/^#\/pl\/([\w-]+)$/);
  // a collection is only known once the list is loaded (renderPlaylist checks it then)
  return list && (playlist(list[1]) || (!state.recipes && list[1].startsWith("c-"))) ? { name: "playlist", id: list[1] } : { name: "library" };
}

async function render() {
  cleanupDetail();
  $("#sheet-root").innerHTML = "";
  ScrollLock.unlock();
  resetTicks(); // another page: the recipe was closed
  const r = route();
  if (r.name !== "library" && $(".library")) state.libraryY = window.scrollY;
  const open = $(".playlist");
  if (open && open.dataset.pl !== r.id) state.listY[open.dataset.pl] = window.scrollY;
  if (r.name !== "detail") state.shuffle = null; // leaving the recipe page ends a shuffle session
  if (r.name === "detail") {
    if (!state.shuffle) Usage.count("recipe.open");
    return renderDetail(r.id);
  }
  const draw = r.name === "playlist" ? renderPlaylist : renderLibrary;
  if (!state.recipes) return draw(true);
  // Show the list we have at once; waiting for the server here left the closed recipe on screen.
  draw(false, true);
  window.scrollTo(0, r.name === "playlist" ? state.listY[r.id] || 0 : state.libraryY);
  return refreshLibrary();
}

function resetTicks() { state.ingsDone.clear(); state.stepsDone.clear(); state.prepDone.clear(); }

// Signed media links differ on every load, so they don't count as a change.
const listContent = () => JSON.stringify([state.recipes, state.collections]).replace(/authSig=[^"&]+/g, "");

async function refreshLibrary() {
  // Links last a week; well before that the cards get fresh ones (drawing them again fades the
  // pictures in once more, so not on every start from the saved list).
  const before = listContent(), old = Date.now() - state.loadedAt > 3 * 864e5;
  try { await loadList(); } catch { return; }
  const name = route().name;
  if (name === "detail" || (name === "library" && state.searching) || $("#sheet-root").children.length) return;
  if (old || listContent() !== before) redrawList();
}

// ------------------------------------------------------------------ library
// The filter chips: groups and order are TAG_GROUPS in const.py, sent with the list (no list yet,
// no recipes to filter). "Video" is the app's own chip (has_video, not a tag), last in Extra.
let TAG_GROUPS = [];
function setTagGroups(groups) {
  TAG_GROUPS = groups.map(([name, tags], i) => [name, i === groups.length - 1 ? [...tags, "Video"] : tags]);
}
const groupOf = (tag) => (TAG_GROUPS.find(([, tags]) => tags.includes(tag)) || ["Other"])[0];
// what a filter chip, a playlist and a card count as (usage.py)
const FILTER_USE = { Course: "library.filter-course", Protein: "library.filter-protein", Cuisine: "library.filter-cuisine", Extra: "library.filter-extra" };
const PLAYLIST_USE = { week: "playlist.week", untried: "playlist.untried", awhile: "playlist.awhile", own: "playlist.own" };
const cardUse = () => (route().name === "playlist" ? "playlist.open-recipe" : searchTerms().length ? "search.open-recipe" : "library.open-recipe");
const tagLabel = (t) => ({ MiddleEastern: "Middle Eastern", MealPrep: "Meal Prep" })[t] || t;

function setOnlyFilter(tag) {
  state.filters = new Set([tag]);
}

// Within a group a recipe may match any selected tag (Chicken OR Beef),
// across groups it must match all (Main AND Chicken AND Quick).
function matchesFilters(r) {
  const byGroup = {};
  for (const t of state.filters) (byGroup[groupOf(t)] ||= []).push(t);
  return Object.values(byGroup).every((tags) =>
    tags.some((t) => (t === "Video" ? r.has_video : (r.tags || []).includes(t)))
  );
}

function visibleRecipes() {
  let list = state.recipes || [];
  if (state.tab === "fav") list = list.filter((r) => r.favorite);
  if (state.filters.size) list = list.filter(matchesFilters);
  const terms = searchTerms();
  if (!terms.length) return list;
  if (terms.length === 1) {
    const q = terms[0];
    return list.filter((r) => (r.title || "").toLowerCase().includes(q) || (r.tags || []).some((t) => t.toLowerCase().includes(q)) || hasIngredient(r, q));
  }
  // Several ingredients: the recipes that use most of them first (the sort keeps newest first within a count).
  return list.map((r) => [matchCount(r, terms), r]).filter(([n]) => n).sort((a, b) => b[0] - a[0]).map(([, r]) => r);
}

// "tofu, spinach, rice"
const searchTerms = () => [...new Set(state.search.toLowerCase().split(",").map((t) => t.trim()).filter(Boolean))];
const matchCount = (r, terms) => terms.filter((t) => hasIngredient(r, t)).length;

// A term matches where a word starts ("egg", "eggs"), or ends a longer word for Dutch compounds
// ("basmatirijst" has "rijst"). A plural also finds the singular.
function hasIngredient(r, term) {
  const forms = [term, ...[/ies$/, /es$/, /s$/].filter((re) => term.length > 3 && re.test(term)).map((re) => term.replace(re, re.source === "ies$" ? "y" : ""))];
  return (r.ingredients || []).some((name) => {
    const text = " " + name.toLowerCase().replace(/[-()\/,]+/g, " ") + " ";
    return forms.some((f) => text.includes(" " + f) || (f.length > 3 && text.includes(f + " ")));
  });
}

function gridHTML(list) {
  const terms = searchTerms();
  if (terms.length < 2) return list.map((r) => cardHTML(r)).join("");
  return list.map((r) => cardHTML(r, [`${matchCount(r, terms)} of ${terms.length}`, minutesLabel(r.total_min), r.rating ? `★ ${r.rating}` : ""].filter(Boolean).join(" · "))).join("");
}

function cardHTML(r, line) {
  const sub = typeof line === "string" ? line : [r.rating ? `★ ${r.rating}` : "", minutesLabel(r.total_min), PLATFORM[r.platform]].filter(Boolean).join(" · ");
  let state_ = "";
  const busy = r.status === "queued" || r.status === "processing";
  if (busy) state_ = `<div class="state glass dense"><span class="spinner"></span>${esc(r.progress || "Waiting")}</div>`;
  if (r.status === "error") state_ = `<div class="state glass dense"><span class="err-dot"></span>Couldn't read</div>`;
  const art = r.image_url ? lazyImg(r.image_url, r.title) : genArt(r.title || (busy ? "" : "Recipe"));
  const badge = r.has_video && !busy ? `<span class="badge glass">${I.play}</span>` : "";
  const flag = r.check?.length ? `<span class="flag glass dense">Check this</span>` : "";
  return `<a data-use="${cardUse()}" class="card" href="#/r/${r.id}">
    <div class="art ${busy ? "busy" : ""}">${art}${badge}${flag}${state_}</div>
    <div class="card-title">${esc(r.title || (busy ? "Saving recipe…" : "Untitled"))}</div>
    <div class="card-sub">${esc(sub || (busy ? "Processing" : ""))}</div>
    ${r.times_cooked ? `<div class="card-made">${esc(`Made ${agoText(r.last_cooked)} · ${r.times_cooked}×`)}</div>` : ""}
  </a>`;
}

function chipsHTML() {
  const present = new Set();
  for (const r of state.recipes || []) {
    for (const t of r.tags || []) present.add(t);
    if (r.has_video) present.add("Video");
  }
  for (const t of [...state.filters]) if (!present.has(t)) state.filters.delete(t);
  let html = `<button data-use="library.filter-all" class="chip glass press" data-chip="" aria-pressed="${state.filters.size === 0}">All</button>`;
  for (const [, tags] of TAG_GROUPS) {
    const shown = tags.filter((t) => present.has(t));
    if (!shown.length) continue;
    html += `<span class="chip-sep" aria-hidden="true"></span>`;
    html += shown.map((t) => `<button data-use="${FILTER_USE[groupOf(t)] || FILTER_USE.Extra}" class="chip glass press" data-chip="${esc(t)}" aria-pressed="${state.filters.has(t)}">${esc(tagLabel(t))}</button>`).join("");
  }
  return html;
}

function filterTitle() {
  if (state.search) return "Results";
  if (!state.filters.size) return "Recently Added";
  return [...state.filters].map(tagLabel).join(" · ");
}

async function renderLibrary(fetch_ = true, enter = fetch_) {
  const app = $("#app");
  if (fetch_ || !state.recipes) {
    if (!state.recipes) app.innerHTML = `<div class="splash"><div><img src="/recipes/static/icons/icon-180.png" alt=""><p>Loading recipes…</p></div></div>`;
    try { await loadList(); } catch (err) { if (!state.recipes) { app.innerHTML = errorSplash(err); return; } }
  }
  const scroll = window.scrollY;
  const plX = $(".pl-row")?.scrollLeft || 0;
  const chipsX = $(".chips")?.scrollLeft || 0;
  const list = visibleRecipes();
  const count = (state.recipes || []).filter((r) => r.status === "ready").length;
  const title = state.tab === "fav" ? "Favourites" : "Recipes";
  app.innerHTML = `<main class="library ${enter ? "page" : ""}">
    <div class="scroll-edge" id="edge"></div>
    <div class="lib-top" id="libtop">
      <div class="compact">${title}</div>
      <button data-use="library.add" class="icon-btn glass press accent" data-act="add" aria-label="Add recipe">${I.plus}</button>
      <button data-use="library.settings" class="icon-btn glass press" data-act="settings" aria-label="Settings">${I.more}</button>
    </div>
    <div class="lib-top-space"></div>
    <h1 class="large-title" id="ltitle">${title}</h1>
    <div class="lib-sub">${count} recipe${count === 1 ? "" : "s"}</div>
    <div class="chips">${chipsHTML()}</div>
    ${playlistsHTML()}
    ${list.length ? `<div class="section-head"><h2>${esc(filterTitle())}</h2></div>
      <div class="grid">${gridHTML(list)}</div>`
      : emptyHTML()}
  </main>
  ${tabbarHTML()}`;
  if (!fetch_) window.scrollTo(0, scroll);
  if (plX && $(".pl-row")) $(".pl-row").scrollLeft = plX;
  if (chipsX) $(".chips").scrollLeft = chipsX;
  bindLibrary();
  GlassLight.update();
}

// Redraws whichever list page is open: the library or a playlist.
function redrawList() {
  if (route().name === "playlist") renderPlaylist(false);
  else if (route().name === "library") renderLibrary(false);
}

// ------------------------------------------------------------------ this week and the cooked log
// A list kept on Home Assistant: a recipe added to it drops off 7 days later.
// The server says until when (week_until); the app only counts the days.
const DAY = 864e5;
const inWeek = (r) => !!r.week_until && Date.parse(r.week_until) > Date.now();
const daysLeft = (r) => Math.min(7, Math.ceil((Date.parse(r.week_until) - Date.now()) / DAY));
const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// The cooked log: the server keeps the days, the app gets how often and the last one.
const AWHILE_DAYS = 42; // made, but not for six weeks: "Been a while"
function today() {
  const d = new Date(Date.now()), two = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}
const daysSince = (date) => Math.round((Date.parse(today()) - Date.parse(date)) / DAY);
function agoText(date) {
  const d = daysSince(date);
  if (d <= 0) return "today";
  if (d === 1) return "yesterday";
  if (d < 14) return `${d} days ago`;
  if (d < 61) return `${Math.floor(d / 7)} weeks ago`;
  if (d < 365) return `${Math.floor(d / 30.4)} months ago`;
  return `${count(Math.floor(d / 365), "year")} ago`;
}
const madeText = (r) => r.times_cooked ? `Last made ${agoText(r.last_cooked)} · ${r.times_cooked === 1 ? "once" : `${r.times_cooked} times`}` : "";

// ------------------------------------------------------------------ playlist pages
// Every tile after Shuffle is one of these: a grid of its recipes, without chips
// or search. A new playlist only needs an entry here; your own collections
// (collection.py) follow them.
//   recipes()  what is in it, in order        line(r)  the card's second line
//   none       the tile's text when empty     empty    [heading, text] of an empty page
const readyRecipes = () => (state.recipes || []).filter((r) => r.status === "ready");
const playlists = () => [
  {
    id: "week", title: "This week", icon: I.week, none: "Nothing yet",
    // soonest to drop off first
    recipes: () => (state.recipes || []).filter(inWeek).sort((a, b) => Date.parse(a.week_until) - Date.parse(b.week_until)),
    line: (r) => `${count(daysLeft(r), "day")} left`,
    empty: ["Nothing planned", "Tap the calendar button on a recipe to keep it here for 7 days."],
  },
  {
    id: "untried", title: "Not tried yet", icon: I.untried, none: "All tried",
    recipes: () => readyRecipes().filter((r) => !r.times_cooked), // newest first, as the library
    empty: ["You've tried them all", "Recipes you have never marked as cooked show up here."],
  },
  {
    id: "awhile", title: "Been a while", icon: I.awhile, none: "Nothing yet",
    // longest ago first; of two from the same day, the one made more often
    recipes: () => readyRecipes().filter((r) => r.times_cooked && daysSince(r.last_cooked) >= AWHILE_DAYS)
      .sort((a, b) => a.last_cooked.localeCompare(b.last_cooked) || b.times_cooked - a.times_cooked),
    line: () => "", // the "Made …" line says it
    empty: ["Nothing yet", "Dishes you made, but not in the last six weeks, show up here."],
  },
  ...(state.collections || []).map((c) => ({
    id: c.id, title: c.name, icon: I.folder, none: "Empty", own: true,
    recipes: () => (state.recipes || []).filter((r) => r.collections?.includes(c.id)), // newest first
    empty: ["Nothing in here yet", "Open a recipe and tap Add to collection."],
  })),
];
const playlist = (id) => playlists().find((p) => p.id === id);

async function renderPlaylist(fetch_ = true, enter = fetch_) {
  const app = $("#app"), id = route().id;
  if (fetch_ || !state.recipes) {
    if (!state.recipes) app.innerHTML = `<div class="splash"><div><img src="/recipes/static/icons/icon-180.png" alt=""><p>Loading recipes…</p></div></div>`;
    try { await loadList(); } catch (err) { if (!state.recipes) { app.innerHTML = errorSplash(err); return; } }
    if (location.hash !== "#/pl/" + id) return;
    if (!playlist(id)) { history.replaceState(null, "", "#/"); return renderLibrary(false, true); } // deleted
  }
  const scroll = window.scrollY;
  const pl = playlist(id), list = pl.recipes();
  app.innerHTML = `<main class="playlist ${pl.id} ${enter ? "page" : ""}" data-pl="${pl.id}">
    <div class="scroll-edge" id="edge"></div>
    <div class="lib-top" id="libtop">
      <button data-use="playlist.back" class="icon-btn glass press" data-act="back" aria-label="Back">${I.back}</button>
      <div class="compact">${esc(pl.title)}</div>
      ${pl.own ? `<button data-use="collection.menu" class="icon-btn glass press coll-more" data-act="coll-more" aria-label="Rename or delete">${I.more}</button>` : ""}
    </div>
    <div class="lib-top-space"></div>
    <h1 class="large-title" id="ltitle">${esc(pl.title)}</h1>
    <div class="lib-sub">${count(list.length, "recipe")}</div>
    ${list.length ? `<div class="grid">${list.map((r) => cardHTML(r, pl.line?.(r))).join("")}</div>`
      : `<div class="empty">${pl.icon}<h3>${esc(pl.empty[0])}</h3>${esc(pl.empty[1])}</div>`}
  </main>`;
  if (!fetch_) window.scrollTo(0, scroll);
  $('[data-act="back"]').onclick = goBack;
  $('[data-act="coll-more"]')?.addEventListener("click", () => openCollectionSheet(pl.id));
  bindTopBar();
  GlassLight.update();
}

const goBack = () => { if (history.length > 1 && state.recipes) history.back(); else location.hash = "#/"; };

// ------------------------------------------------------------------ your own collections
// Kept on Home Assistant, so every device shows the same. A recipe can be in several;
// deleting a collection never deletes a recipe.
const collectionsOf = (r) => (state.collections || r.all_collections || []).filter((c) => r.collections?.includes(c.id));

// Under the title of a recipe: the collections it is in, or the way to add it to one.
function collectHTML(r) {
  const names = collectionsOf(r).map((c) => c.name);
  return `<button data-use="collection.open" class="collect-chip glass press ${names.length ? "in" : ""}" data-act="collect">${names.length ? I.folder : I.folderAdd}<span>${esc(names.join(" · ") || "Add to collection")}</span></button>`;
}
const bindCollect = (r) => $('[data-act="collect"]')?.addEventListener("click", () => openCollectSheet(r));

// What the server says the recipe is in, everywhere it is shown.
function setMembership(r, ids) {
  r.collections = ids;
  const item = listItem(r.id);
  if (item) item.collections = ids;
  if (state.current?.id === r.id) state.current.collections = ids;
  const chip = $(`.detail[data-id="${r.id}"] .collect-chip`);
  if (chip) { chip.outerHTML = collectHTML(r); bindCollect(r); }
}

function openCollectSheet(r) {
  openSheet(`<h3>Collections</h3>
    <p class="hint" id="coll-hint">Group recipes your way, for example Guests or Meal prep.</p>
    <div class="menu colls" id="colls"></div>
    <div class="new-coll"><input class="field" id="coll-new" placeholder="New collection" maxlength="40" enterkeyhint="done" autocomplete="off">
      <button data-use="?collection.new" class="btn primary press" id="coll-add">Add</button></div>`,
  (sh) => {
    let busy = false, touched = false;
    const draw = () => {
      const all = state.collections || r.all_collections || [];
      $("#coll-hint", sh).hidden = !!all.length;
      $("#colls", sh).innerHTML = all.map((c) => {
        const on = !!r.collections?.includes(c.id);
        return `<button data-use="collection.tick" data-c="${c.id}" aria-pressed="${on}">${I.folder}<span>${esc(c.name)}</span>${I.check}</button>`;
      }).join("");
    };
    // another device may have changed things since the page was opened
    const refresh = async () => {
      const fresh = await api("/" + r.id);
      state.collections = fresh.all_collections;
      setMembership(r, fresh.collections);
      draw();
    };
    const run = async (work) => {
      if (busy) return;
      busy = touched = true;
      try { await work(); draw(); }
      catch (err) { toast(err.message); await refresh().catch(() => {}); }
      busy = false;
    };
    const member = async (cid, on) => setMembership(r, (await api("/" + r.id, { method: "PATCH", body: { collection: cid, member: on } })).collections);
    $("#colls", sh).onclick = (e) => {
      const b = e.target.closest("[data-c]");
      if (b) run(() => member(b.dataset.c, b.getAttribute("aria-pressed") !== "true"));
    };
    const add = () => {
      const input = $("#coll-new", sh), name = input.value.trim();
      if (!name) return input.focus();
      run(async () => {
        const res = await api("/collections", { method: "POST", body: { name } });
        state.collections = res.collections;
        input.value = "";
        input.blur();
        Usage.count("collection.new");
        await member(res.id, true); // made from a recipe: it goes in
      });
    };
    $("#coll-add", sh).onclick = add;
    $("#coll-new", sh).onkeydown = (e) => { if (e.key === "Enter") add(); };
    draw();
    api("/" + r.id).then((fresh) => {
      if (touched || !sh.isConnected) return;
      state.collections = fresh.all_collections;
      setMembership(r, fresh.collections);
      draw();
    }).catch(() => {});
  });
}

// ••• on a collection's page
function openCollectionSheet(cid) {
  const c = (state.collections || []).find((x) => x.id === cid);
  if (!c) return;
  openSheet(`<div class="menu">
      <button data-use="?collection.rename" data-m="rename">${I.pen}Rename</button>
      <button data-use="?collection.delete" data-m="delete" class="danger">${I.trash}Delete collection</button>
    </div>`,
  (sh, close) => {
    $('[data-m="rename"]', sh).onclick = () => { close(); openRenameSheet(c); };
    $('[data-m="delete"]', sh).onclick = async () => {
      close();
      if (!window.confirm(`Delete “${c.name}”? The recipes stay.`)) return;
      Usage.count("collection.delete");
      try { state.collections = (await api("/collections/" + cid, { method: "DELETE" })).collections; }
      catch (err) { return toast(err.message); }
      for (const r of state.recipes || []) r.collections = (r.collections || []).filter((x) => x !== cid);
      goBack();
    };
  });
}

function openRenameSheet(c) {
  openSheet(`<h3>Rename Collection</h3>
    <input class="field" id="coll-name" value="${esc(c.name)}" maxlength="40" enterkeyhint="done" autocomplete="off">
    <div class="actions"><button data-use="?collection.rename" class="btn primary press" id="coll-save">Save</button></div>`,
  (sh, close) => {
    const save = async () => {
      try { state.collections = (await api("/collections/" + c.id, { method: "PATCH", body: { name: $("#coll-name", sh).value } })).collections; }
      catch (err) { return toast(err.message); }
      Usage.count("collection.rename");
      close();
      redrawList();
    };
    $("#coll-save", sh).onclick = save;
    $("#coll-name", sh).onkeydown = (e) => { if (e.key === "Enter") save(); };
  });
}

// ------------------------------------------------------------------ playlists
// A row of tiles between the filter chips and the grid. Shuffle opens a random
// recipe (of the filtered list) and starts a session: the ordinary recipe page,
// but starting with the picture almost full screen, so you can look, scroll down
// to read, or swipe on. A swipe from right to left goes forward (through the
// history, then on to a new random recipe), a swipe from left to right goes back
// through the last 5. The trash button clears out a recipe on the spot.
// The other tiles open a playlist page.
const HISTORY = 5; // how many recipes you can go back
const UNDO_MS = 6000;

// Without a course filter Shuffle answers "what shall we eat?": recipes that are
// only a starter, snack, dessert, baking or sauce stay out. No course tag counts as a meal.
const courses = () => (TAG_GROUPS.find(([name]) => name === "Course") || ["", []])[1];
const MEAL_COURSES = ["Main", "Breakfast", "Lunch"];
function isMeal(r) {
  const own = (r.tags || []).filter((t) => courses().includes(t));
  return !own.length || own.some((t) => MEAL_COURSES.includes(t));
}

function shufflePool() {
  const ready = (r) => r.status === "ready";
  let list = visibleRecipes().filter(ready);
  if (!list.length) list = (state.recipes || []).filter(ready);
  if ([...state.filters].some((t) => groupOf(t) === "Course")) return list;
  const meals = list.filter(isMeal);
  return meals.length ? meals : list;
}

function tileHTML(pl) {
  const n = pl.recipes().length, sub = n ? count(n, "recipe") : pl.none;
  return `<button data-use="${PLAYLIST_USE[pl.id] || PLAYLIST_USE.own}" class="pl-card" role="listitem" data-pl="${pl.id}" aria-label="${esc(pl.title)}, ${esc(sub)}">
      <div class="art pl-art ${pl.own ? `pl-own" style="--h:${hash(pl.id) % 360}` : `pl-${pl.id}`}">${pl.icon}</div>
      <div class="card-title">${esc(pl.title)}</div><div class="card-sub">${esc(sub)}</div></button>`;
}

function playlistsHTML() {
  if (state.searching || !(state.recipes || []).some((r) => r.status === "ready")) return "";
  const pool = shufflePool(), n = pool.length;
  const word = pool.every(isMeal) ? "meal" : "recipe";
  const sub = `${n} ${word}${n === 1 ? "" : "s"}${state.filters.size && visibleRecipes().some((r) => r.status === "ready") ? " · filtered" : ""}`;
  return `<div class="section-head"><h2>Playlists</h2></div>
  <div class="pl-row" role="list">
    <button data-use="?playlist.shuffle" class="pl-card" role="listitem" data-pl="shuffle" aria-label="Shuffle, ${esc(sub)}">
      <div class="art pl-art pl-shuffle">${I.shuffle}</div>
      <div class="card-title">Shuffle</div><div class="card-sub">${esc(sub)}</div></button>
    ${playlists().map(tileHTML).join("")}
  </div>`;
}

// The queue is a shuffled "bag": every recipe once before any repeats, and a
// new bag never starts with the recipe that was just shown.
function shuffleBag(ids, last) {
  const a = ids.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  if (a.length > 1 && a[0] === last) [a[0], a[1]] = [a[1], a[0]];
  return a;
}

const listItem = (id) => (state.recipes || []).find((r) => r.id === id);
const aliveIds = () => new Set((state.recipes || []).filter((r) => r.status === "ready").map((r) => r.id));

function nextShuffleId() {
  const sh = state.shuffle;
  if (!sh) return null;
  const alive = aliveIds();
  if (!sh.queue.length) sh.queue = shuffleBag(sh.pool.filter((id) => alive.has(id)), sh.hist[sh.hist.length - 1]);
  let id;
  while ((id = sh.queue.shift()) && !alive.has(id)) { /* deleted meanwhile */ }
  return id || null;
}

function newShuffle() {
  const pool = shufflePool().map((r) => r.id);
  if (!pool.length) return null;
  state.shuffle = { pool, queue: [], hist: [], pos: 0, busy: false, hinted: false, full: new Map() };
  state.shuffle.hist = [nextShuffleId()];
  return state.shuffle;
}

function startShuffle() {
  if (!newShuffle()) { toast("Nothing to shuffle yet"); return; }
  Usage.count("playlist.shuffle");
  location.hash = "#/r/" + state.shuffle.hist[0];
}

// The next recipe is fetched ahead (with its picture), so a swipe does not wait.
function fetchRecipe(id) {
  const sh = state.shuffle;
  if (!sh.full.has(id)) {
    const request = api("/" + id).then((r) => { const src = r.poster_url || r.image_url; if (src) new Image().src = src; return r; });
    request.catch(() => sh.full.delete(id));
    sh.full.set(id, request);
  }
  return sh.full.get(id);
}

function peekNext() {
  const sh = state.shuffle;
  if (sh.pos === sh.hist.length - 1 && !sh.queue.length) {
    sh.queue = shuffleBag(sh.pool.filter((id) => aliveIds().has(id)), sh.hist[sh.pos]);
  }
  const next = sh.hist[sh.pos + 1] || sh.queue[0];
  if (next && next !== sh.hist[sh.pos] && listItem(next)) fetchRecipe(next).catch(() => {});
}

const detailParts = (det) => [...det.children].filter((c) => !c.matches(".nav-bar, .nav-float")); // fixed children must not sit inside a transform

// Draws the recipe at the current place in the session, in the page that is open.
async function showShuffle(dir, request) {
  const sh = state.shuffle, id = sh.hist[sh.pos];
  const r = await (request || fetchRecipe(id)).catch((err) => { toast(err.message); return null; });
  if (!r || state.shuffle !== sh || route().name !== "detail") return false;
  history.replaceState(null, "", "#/r/" + id); // Back goes to the library, not through the shuffle
  resetTicks();
  cleanupDetail();
  $("#sheet-root").innerHTML = "";
  ScrollLock.unlock();
  await renderDetail(id, { slide: dir, data: r });
  return true;
}

// dir: 1 = forward (swipe right to left), -1 = back (left to right)
async function shuffleGo(dir) {
  const sh = state.shuffle, det = $(".detail");
  if (!sh || sh.busy || !det) return;
  let pos = sh.pos + dir;
  if (dir < 0 && pos < 0) return swipeReset(det);
  if (pos >= sh.hist.length) {
    const id = aliveIds().size > 1 && sh.pool.length > 1 ? nextShuffleId() : null;
    if (!id || id === sh.hist[sh.pos]) { toast("That's the only recipe in this shuffle"); return swipeReset(det); }
    sh.hist.push(id);
    if (sh.hist.length > HISTORY + 1) { sh.hist.shift(); pos--; }
  }
  sh.busy = true;
  sh.full.delete(det.dataset.id); // it may have been changed on screen (stars, edits)
  const request = fetchRecipe(sh.hist[pos]);
  request.catch(() => {});
  const parts = detailParts(det);
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    parts.forEach((c) => { c.style.transition = "transform 0.22s var(--ease), opacity 0.22s var(--ease)"; c.style.transform = `translateX(${-dir * 60}vw)`; c.style.opacity = "0"; });
    await new Promise((res) => setTimeout(res, 230));
  }
  const from = sh.pos;
  sh.pos = pos;
  if (!(await showShuffle(dir, request))) { sh.pos = from; swipeReset(det); }
  else Usage.count(dir > 0 ? "shuffle.next" : "shuffle.back");
  sh.busy = false;
}

function swipeReset(det) {
  detailParts(det).forEach((c) => { c.style.transition = "transform 0.3s var(--spring), opacity 0.3s"; c.style.transform = ""; c.style.opacity = ""; });
  setTimeout(() => [...det.children].forEach((c) => { c.style.transition = ""; }), 320);
}

// Deleting with the trash button asks nothing, so it must be easy to take back:
// the recipe is only hidden until the Undo bar goes.
let pendingDelete = null; // {item, index, pos, inPool, timer}

function dropFromShuffle(id) {
  const sh = state.shuffle;
  const before = sh.hist.slice(0, sh.pos).filter((x) => x === id).length;
  sh.hist = sh.hist.filter((x) => x !== id);
  sh.pool = sh.pool.filter((x) => x !== id);
  sh.queue = sh.queue.filter((x) => x !== id);
  sh.full.delete(id);
  sh.pos -= before;
}

// The bar lives outside #app, so it stays while the page under it changes.
function undoBar() {
  let bar = $("#undo");
  if (!bar) {
    document.body.insertAdjacentHTML("beforeend", `<div class="undo glass dense hidden" id="undo"><span></span><button data-use="shuffle.undo" class="press">Undo</button></div>`);
    bar = $("#undo");
    $("button", bar).onclick = undoDelete;
  }
  return bar;
}

async function deleteShuffled() {
  const sh = state.shuffle, det = $(".detail");
  if (!sh || sh.busy || !det) return;
  const id = det.dataset.id, index = (state.recipes || []).findIndex((r) => r.id === id);
  if (index < 0) return;
  Usage.count("shuffle.delete");
  commitDelete(); // the one before is final now
  const item = state.recipes[index];
  pendingDelete = { item, index, pos: sh.pos, inPool: sh.pool.includes(id), timer: setTimeout(commitDelete, UNDO_MS) };
  state.recipes.splice(index, 1);
  navigator.vibrate?.(10);
  const bar = undoBar();
  $("span", bar).textContent = `Deleted “${item.title || "recipe"}”`;
  bar.classList.remove("hidden");
  await leaveDeleted(id);
}

// Move on from a recipe that is gone: to the next one, or back to the library when it was the last.
async function leaveDeleted(id) {
  const sh = state.shuffle;
  dropFromShuffle(id);
  if (sh.pos >= sh.hist.length) {
    const next = nextShuffleId();
    if (next) sh.hist.push(next);
    sh.pos = Math.max(0, sh.hist.length - 1);
  }
  if (!sh.hist.length) { location.hash = "#/"; return; }
  sh.busy = true;
  await showShuffle(1);
  sh.busy = false;
}

async function undoDelete() {
  const p = pendingDelete, sh = state.shuffle;
  if (!p || sh?.busy) return;
  pendingDelete = null;
  clearTimeout(p.timer);
  undoBar().classList.add("hidden");
  if (!listItem(p.item.id)) state.recipes.splice(p.index, 0, p.item);
  if (!sh) { redrawList(); return; }
  if (p.inPool) sh.pool.push(p.item.id);
  sh.pos = Math.min(p.pos, sh.hist.length);
  sh.hist.splice(sh.pos, 0, p.item.id);
  sh.busy = true;
  await showShuffle(-1);
  sh.busy = false;
}

const deleting = new Set(); // sent to the server, or about to be: not shown in the list
async function commitDelete() {
  const p = pendingDelete;
  if (!p) return;
  pendingDelete = null;
  clearTimeout(p.timer);
  undoBar().classList.add("hidden");
  const id = p.item.id;
  deleting.add(id);
  try { await api("/" + id, { method: "DELETE", keepalive: true }); } // also when the app is being closed
  catch (err) { toast(err.message); }
  deleting.delete(id);
}
document.addEventListener("visibilitychange", () => { if (document.hidden) commitDelete(); });

// Swipes while a shuffle session runs. Only a clearly horizontal move counts, so
// vertical scrolling, the hero pull-down and the video scrub bar keep working;
// the page follows the finger a little as feedback.
function setupShuffleSwipe() {
  if (!state.shuffle) return;
  const det = $(".detail");
  let x0 = null, y0 = 0, t0 = 0, mode = "";
  const onStart = (e) => {
    mode = "";
    x0 = e.touches.length === 1 && !state.shuffle?.busy && !ScrollLock.on && !hasHorizontalScroller(e.target) ? e.touches[0].clientX : null;
    y0 = e.touches[0].clientY; t0 = Date.now();
  };
  const onMove = (e) => {
    if (x0 == null || mode === "v" || Hold.active) return;
    const dx = e.touches[0].clientX - x0, dy = e.touches[0].clientY - y0;
    if (!mode) {
      if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return;
      mode = Math.abs(dx) > Math.abs(dy) * 1.6 ? "h" : "v";
      if (mode === "v") return;
    }
    if (e.cancelable) e.preventDefault();
    Swipe.horizontal = true;
    const px = dx < 0 ? dx * 0.55 : dx * (state.shuffle.pos > 0 ? 0.55 : 0.12);
    detailParts(det).forEach((c) => { c.style.transition = "none"; c.style.transform = `translateX(${px}px)`; c.style.opacity = String(1 - Math.min(0.5, Math.abs(px) / 320)); });
  };
  const onEnd = (e) => {
    const wasH = mode === "h";
    const dx = (e.changedTouches?.[0]?.clientX ?? x0) - (x0 ?? 0);
    const fast = Math.abs(dx) > 40 && Date.now() - t0 < 260;
    x0 = null; mode = ""; Swipe.horizontal = false;
    if (!wasH) return;
    if (e.type !== "touchcancel" && (dx < -90 || (fast && dx < 0))) shuffleGo(1);
    else if (e.type !== "touchcancel" && (dx > 90 || (fast && dx > 0))) shuffleGo(-1);
    else swipeReset(det);
  };
  const onKey = (e) => {
    if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "")) return;
    if (e.key === "ArrowRight") shuffleGo(1); else if (e.key === "ArrowLeft") shuffleGo(-1);
  };
  document.addEventListener("touchstart", onStart, { passive: true });
  document.addEventListener("touchmove", onMove, { passive: false });
  document.addEventListener("touchend", onEnd);
  document.addEventListener("touchcancel", onEnd);
  document.addEventListener("keydown", onKey);
  detailCleanup.push(() => {
    document.removeEventListener("touchstart", onStart); document.removeEventListener("touchmove", onMove);
    document.removeEventListener("touchend", onEnd); document.removeEventListener("touchcancel", onEnd);
    document.removeEventListener("keydown", onKey);
  });
  peekNext();
  if (!state.shuffle.hinted) { state.shuffle.hinted = true; toast("Swipe left for next, right for back", 3200); }
}
const Swipe = { horizontal: false };
const Hold = { active: false }; // a side of the video is held (2x forward / rewind)
const hasHorizontalScroller = (el) => !!el.closest(".scrub, .sheet, .dev-panel, .timers, .stepper, .slides, .facts, .seg");

function emptyHTML() {
  if ((state.recipes || []).length === 0) {
    return `<div class="empty">${I.pot}<h3>No recipes yet</h3>Share a TikTok, Instagram post or recipe website with the <b>Save Recipe</b> shortcut, or tap + to paste a link.</div>`;
  }
  return `<div class="empty">${I.search}<h3>Nothing found</h3>Try another search or filter.</div>`;
}

function tabbarHTML() {
  if (state.searching) {
    return `<nav class="tabbar"><label class="searchbar glass">${I.search}<input id="q" type="search" placeholder="Recipes, ingredients, tags" value="${esc(state.search)}" autocomplete="off" enterkeyhint="search"></label>
      <button data-use="search.close" class="search-btn glass press" data-act="close-search" aria-label="Close search">${I.plus.replace("<path", '<path transform="rotate(45 12 12)"')}</button></nav>`;
  }
  return `<nav class="tabbar">
    <div class="tabs glass" role="tablist">
      <button data-use="library.all" class="tab press" role="tab" data-tab="all" aria-selected="${state.tab === "all"}">${I.book}Library</button>
      <button data-use="library.favourites" class="tab press" role="tab" data-tab="fav" aria-selected="${state.tab === "fav"}">${I.star}Favourites</button>
    </div>
    <button data-use="search.open" class="search-btn glass press" data-act="search" aria-label="Search">${I.search}</button>
  </nav>`;
}

let libScroll = null;
// compact title + scroll edge once the large title has scrolled under the buttons
function bindTopBar() {
  const top = $("#libtop"), edge = $("#edge"), lt = $("#ltitle");
  if (libScroll) window.removeEventListener("scroll", libScroll);
  libScroll = () => {
    if (!top.isConnected) { window.removeEventListener("scroll", libScroll); libScroll = null; return; }
    if (ScrollLock.on) return;
    const past = lt.getBoundingClientRect().bottom < top.getBoundingClientRect().bottom + 44;
    top.classList.toggle("scrolled", past);
    edge?.classList.toggle("show", window.scrollY > 4);
  };
  window.addEventListener("scroll", libScroll, { passive: true });
  libScroll();
}

function bindLibrary() {
  bindTopBar();

  $$("[data-chip]").forEach((b) => b.onclick = () => {
    const tag = b.dataset.chip;
    if (!tag) state.filters.clear();
    else if (state.filters.has(tag)) state.filters.delete(tag);
    else state.filters.add(tag);
    const chips = $(".chips"), x = chips.scrollLeft;
    renderLibrary(false);
    $(".chips").scrollLeft = x;
  });
  $('[data-pl="shuffle"]')?.addEventListener("click", startShuffle);
  $$('.pl-card:not([data-pl="shuffle"])').forEach((b) => b.onclick = () => { state.listY[b.dataset.pl] = 0; location.hash = "#/pl/" + b.dataset.pl; });
  $$("[data-tab]").forEach((b) => b.onclick = () => { state.tab = b.dataset.tab; window.scrollTo(0, 0); renderLibrary(false); });
  $('[data-act="add"]').onclick = openAddSheet;
  $('[data-act="settings"]').onclick = openSettingsSheet;
  const s = $('[data-act="search"]');
  if (s) s.onclick = () => { state.searching = true; state.searchUsed.clear(); renderLibrary(false); setTimeout(() => $("#q")?.focus(), 30); };
  const c = $('[data-act="close-search"]');
  if (c) c.onclick = () => { state.searching = false; state.search = ""; renderLibrary(false); };
  const q = $("#q");
  if (q) q.oninput = () => {
    state.search = q.value;
    const terms = searchTerms().length;
    for (const [name, on] of [["search.type", terms > 0], ["search.several", terms > 1]]) if (on && !state.searchUsed.has(name)) { state.searchUsed.add(name); Usage.count(name); }
    const grid = $(".grid");
    const list = visibleRecipes();
    if (grid && list.length) grid.innerHTML = gridHTML(list);
    else { renderLibrary(false); const nq = $("#q"); nq.focus(); nq.setSelectionRange(nq.value.length, nq.value.length); }
  };
}

function errorSplash(err) {
  return `<div class="splash"><div><img src="/recipes/static/icons/icon-180.png" alt="">
    <h3>Can't reach Home Assistant</h3><p>${esc(err.message || err)}</p>
    <button data-use="-" class="btn plain press" onclick="location.reload()">Try again</button>
    ${route().name === "detail" ? `<button data-use="-" class="btn plain press" onclick="location.hash='#/'">Back to recipes</button>` : ""}</div></div>`;
}

// ------------------------------------------------------------------ detail
let detailCleanup = [];
function cleanupPage() { detailCleanup.forEach((f) => f()); detailCleanup = []; }
function cleanupDetail() { cleanupPage(); Dev.close(); }

async function renderDetail(id, opts = {}) {
  const app = $("#app");
  // the recipe already on screen is drawn again: after a photo, while it is being read, and so on
  const shown = () => app.querySelector(".detail")?.dataset.id === id;
  const cached = (state.recipes || []).find((r) => r.id === id);
  if (cached && !app.querySelector(".detail")) {
    app.innerHTML = `<div class="detail page ${state.shuffle ? "shuffling" : ""} ${cached.has_video ? "with-video" : ""}" style="--va:0.5625"><div class="hero">${cached.image_url ? `<img class="poster" src="${esc(cached.image_url)}" alt="">` : genArt(cached.title, true)}<div class="fade"></div></div>
      <div class="head"><h1 class="title">${esc(cached.title || "")}</h1></div></div>`;
  }
  let r;
  try { r = opts.data || await api("/" + id); }
  catch (err) {
    if (route().id !== id) return;
    if (err.status === 404) { // deleted meanwhile, e.g. tapped in the saved list before it was refreshed
      state.recipes = (state.recipes || []).filter((x) => x.id !== id);
      toast("This recipe was deleted");
      history.replaceState(null, "", "#/");
      return render();
    }
    if (shown()) toast(err.message); else app.innerHTML = errorSplash(err);
    return;
  }
  if (route().id !== id) return;
  state.current = r;
  if (!opts.data) state.collections = r.all_collections; // just fetched: the newest names
  const again = shown() && !opts.slide, y = again ? window.scrollY : 0;
  cleanupPage();
  app.innerHTML = detailHTML(r);
  const page = $(".detail");
  page.dataset.id = id;
  if (again) page.classList.remove("page"); // no entrance animation for a page that is already there
  window.scrollTo(0, y);
  if (opts.slide) { page.classList.remove("page"); page.classList.add(opts.slide > 0 ? "slide-in" : "slide-in-back"); }
  bindDetail(r);
  setupShuffleSwipe();
  // Wide screens: the developer sidebar sits next to the recipe (admins, until closed).
  if (Dev.el) Dev.open(r);
  else adminReady.then(() => { if (state.admin && Dev.wide() && store.get("dev", true) && route().id === id) Dev.open(r); });
  if (r.status === "queued" || r.status === "processing") {
    const t = setTimeout(() => route().id === id && renderDetail(id), 3000);
    detailCleanup.push(() => clearTimeout(t));
  }
}

function sourceLink(r) {
  const src = r.source || {};
  const url = src.url_canonical || src.url;
  if (!url) return "";
  const who = src.author ? (src.platform === "web" ? src.author : "@" + String(src.author).replace(/^@/, "")) : null;
  let host = "";
  try { host = new URL(url).hostname.replace(/^www\./, ""); } catch { /* ignore */ }
  const label = PLATFORM[src.platform] && src.platform !== "web" ? PLATFORM[src.platform] : host;
  return `<div class="source-row">${I.link}<a data-use="recipe.source" href="${esc(url)}" target="_blank" rel="noopener">${esc(label)}${who ? " · " + esc(who) : ""}</a></div>`;
}

function factsHTML(r) {
  const facts = [];
  const est = r.estimated ? "<small> est.</small>" : "";
  if (r.total_min) facts.push(["Total", minutesLabel(r.total_min) + est]);
  if (r.prep_min) facts.push(["Prep", minutesLabel(r.prep_min)]);
  if (r.cook_min) facts.push(["Cook", minutesLabel(r.cook_min)]);
  if (r.servings_text) facts.push(["Makes", esc(r.servings_text)]);
  else if (r.servings) facts.push(["Serves", String(r.servings)]);
  if (!facts.length) return "";
  return `<div class="facts">${facts.map(([k, v]) => `<div class="fact glass"><span class="k">${k}</span><span class="v">${v}</span></div>`).join("")}</div>`;
}

function ratingHTML(r) {
  const time = state.shuffle && r.total_min ? `<span class="rating-time">${minutesLabel(r.total_min)}</span>` : "";
  return `<div class="rating" role="group" aria-label="Your rating">${[1, 2, 3, 4, 5].map((n) =>
    `<button data-use="recipe.rating" class="star press ${n <= (r.rating || 0) ? "on" : ""}" data-star="${n}" aria-label="${n} star${n === 1 ? "" : "s"}" aria-pressed="${n <= (r.rating || 0)}">${n <= (r.rating || 0) ? I.starOn : I.starOff}</button>`).join("")}${time}</div>`;
}

// Your own photos of the finished dish: a sliding row below the title. The first photo of a recipe
// without a thumbnail became the thumbnail instead (it is in the row too, so it can be removed).
function photosHTML(r) {
  const own = [...(r.image_is_photo && r.image_url ? [{ name: (r.media || {}).image, url: r.image_url }] : []), ...(r.photos || [])];
  if (r.status !== "ready") return "";
  return `<section class="block photos"><div class="block-head"><h2>Photos</h2>
      <button data-use="?recipe.photo-add" class="chip glass press" data-act="addphoto">${I.camera}<span>Add photo</span></button></div>
    ${own.length ? `<div class="slides" id="slides">${own.map((p) => `<div class="slide"><img src="${esc(p.url)}" alt="" loading="lazy">
      <button data-use="?recipe.photo-remove" class="icon-btn glass press" data-delphoto="${esc(p.name)}" aria-label="Remove photo">${I.trash}</button></div>`).join("")}</div>
    ${own.length > 1 ? `<div class="dots" id="dots">${own.map((_, i) => `<i class="${i ? "" : "on"}"></i>`).join("")}</div>` : ""}`
    : `<div class="photo-empty">Add a photo of how it turned out.</div>`}</section>`;
}

function pickPhoto(r, use) {
  const input = document.createElement("input");
  input.type = "file"; input.accept = "image/*";
  input.onchange = async () => {
    const file = input.files && input.files[0];
    if (!file) return;
    Usage.count(use);
    toast("Adding photo…");
    const form = new FormData();
    form.append("file", file, file.name || "photo.jpg");
    try {
      const res = await api("/" + r.id + "/photos", { method: "POST", body: form });
      const item = (state.recipes || []).find((x) => x.id === r.id);
      if (item) item.image_url = res.image_url;
      renderDetail(r.id);
      toast("Photo added");
    } catch (err) { toast(err.message); }
  };
  input.click();
}

async function deletePhoto(r, name) {
  if (!window.confirm("Remove this photo?")) return;
  Usage.count("recipe.photo-remove");
  try {
    const res = await api("/" + r.id + "/photos/" + encodeURIComponent(name), { method: "DELETE" });
    const item = (state.recipes || []).find((x) => x.id === r.id);
    if (item) item.image_url = res.image_url;
    renderDetail(r.id);
  } catch (err) { toast(err.message); }
}

function heroHTML(r) {
  const m = r.media || {};
  const portrait = m.width && m.height ? m.height / m.width > 1.1 : true;
  const poster = r.poster_url || r.image_url;
  if (r.video_url) {
    const dur = m.duration ? clock(m.duration) : "";
    return `<div class="hero ${portrait ? "" : "square"}" id="hero">
      ${poster ? `<img class="poster" src="${esc(poster)}" alt="">` : ""}
      <video id="vid" playsinline webkit-playsinline preload="none" ${poster ? `poster="${esc(poster)}"` : ""} src="${esc(r.video_url)}"></video>
      <div class="top-fade"></div><div class="fade"></div>
      <div class="pull-hint" id="pullhint">${I.expand}<span>Pull for full screen</span></div>
      <div class="speed-hint" id="speed" aria-hidden="true"><svg class="back" viewBox="0 0 24 24"><path d="M11.5 6v12L3 12zM21 6v12l-8.5-6z"/></svg><span>2x</span><svg class="fwd" viewBox="0 0 24 24"><path d="M12.5 6v12l8.5-6zM3 6v12l8.5-6z"/></svg></div>
      <div class="video-ui"><div class="scrub" id="scrub"><div class="scrub-track"><div class="scrub-fill" id="fill"></div></div></div>
        ${dur ? `<span class="vid-time" id="vtime">${dur}</span>` : ""}
        <button data-use="video.full" class="icon-btn glass press" id="full" aria-label="Full screen">${I.expand}</button>
        <button data-use="video.mute" class="icon-btn glass press" id="mute" aria-label="Mute">${I.soundOn}</button></div>
    </div>`;
  }
  if (poster) return `<div class="hero ${portrait ? "" : "square"}"><img class="poster" src="${esc(poster)}" alt=""><div class="top-fade"></div><div class="fade"></div></div>`;
  return `<div class="hero square no-media">${genArt(r.title, true)}<div class="fade"></div>${r.status === "ready" ? `<button data-use="?recipe.photo-add" class="chip glass press hero-add" data-act="addphoto">${I.camera}<span>Add photo</span></button>` : ""}</div>`;
}

// Ticks belong to the line or step itself, not to its position, so they survive editing.
function contentKeys(values) {
  const seen = {};
  return values.map((v) => { const k = JSON.stringify(v); seen[k] = (seen[k] || 0) + 1; return k + "#" + seen[k]; });
}
function ingredientRows(r) {
  const flat = (r.ingredient_groups || []).flatMap((g) => g.items);
  const keys = contentKeys(flat.map((it) => [it.name, it.unit, it.qty, it.note]));
  return new Map(flat.map((it, i) => [it, keys[i]]));
}
// >>> amounts
// Steps as blocks: an "alt" step is another way of doing the one before it (5A / 5B).
function stepBlocks(r) {
  const out = [];
  (r.steps || []).forEach((s) => { if (s.alt && out.length) out.at(-1).push(s); else out.push([s]); });
  return out;
}

// "Original" shows the amounts as the source wrote them (cups, ounces) where there are any.
const unitsMode = (r) => store.get("units." + r.id, "metric");
const hasOriginal = (r) => (r.ingredient_groups || []).some((g) => g.items.some((it) => it.original));
const VULGAR = { "½": 1 / 2, "⅓": 1 / 3, "⅔": 2 / 3, "¼": 1 / 4, "¾": 3 / 4, "⅕": 1 / 5, "⅖": 2 / 5, "⅗": 3 / 5, "⅘": 4 / 5, "⅙": 1 / 6, "⅚": 5 / 6, "⅛": 1 / 8, "⅜": 3 / 8, "⅝": 5 / 8, "⅞": 7 / 8 };
const V = Object.keys(VULGAR).join("");
const NUMBER = new RegExp(`(?:\\d+\\s+)?\\d+\\s*/\\s*\\d+|\\d*\\s?[${V}]|\\d+(?:[.,]\\d+)?`, "g");
function numberValue(token) {
  token = token.trim();
  const last = token.slice(-1);
  if (VULGAR[last]) return Number(token.slice(0, -1).trim() || 0) + VULGAR[last];
  if (token.includes("/")) {
    const [head, bottom] = token.split("/");
    const parts = head.trim().split(/\s+/);
    const top = Number(parts.pop());
    return Number(parts[0] || 0) + top / Math.max(Number(bottom), 1);
  }
  return Number(token.replace(",", "."));
}
// Same rule as scale_original in pdf.py.
function scaleOriginal(text, factor) {
  if (factor === 1) return text;
  return text.replace(NUMBER, (m) => (/^\s/.test(m) ? " " : "") + formatQty(numberValue(m) * factor, null));
}

function metricAmount(it, factor) {
  if (it.qty == null) return "";
  let qty = formatQty(it.qty * factor, it.unit);
  if (it.qty_max != null) qty += "–" + formatQty(it.qty_max * factor, it.unit);
  if (it.unit) qty += " " + unitLabel(it.unit, (it.qty_max ?? it.qty) * factor);
  return qty;
}
// The amount behind an ingredient named in a step ("hoisin sauce (4 tbsp)"). The read says which
// words stand for which ingredient; the amount comes from the list, so servings and units apply.
// Anything doubtful shows nothing. Same rules as step_texts in pdf.py.
const PART_BEFORE = /(?:\b(?:half|rest|remaining|remainder|some|part|quarter|third|helft|overige|resterende|deel|kwart|derde|beetje|wat)(?:\s+(?:of|van))?(?:\s+(?:the|de|het))?|\d\s*(?:g|kg|ml|l|tsp|tbsp|el|tl)?(?:\s+(?:of|van))?(?:\s+(?:the|de|het))?)\s*$/i;
// "into each bowl": the listed total is not what goes into one
const PER_PORTION = /\b(?:each|every|per|divide\w*|elke?|iedere?)\b(?:\s+[\w-]+){0,2}?\s+(?:bowls?|plates?|servings?|persons?|portions?|glass(?:es)?|kom(?:men|metjes?)?|bord(?:en|jes?)?|glaz(?:en)|glas|porties?|personen|persoon)\b|\bdivid(?:e|ed|ing)\b|\bverde(?:el|eld|len)\b/i;
const sentenceAt = (text, at) => {
  const start = Math.max(...[". ", "! ", "? "].map((m) => text.lastIndexOf(m, at) + 1), 0);
  const stop = text.slice(at).search(/[.!?](?:\s|$)/);
  return text.slice(start, stop < 0 ? text.length : at + stop);
};
const low = (s) => String(s || "").trim().toLowerCase();
function linkedItem(r, use) {
  const all = (r.ingredient_groups || []).flatMap((g) => g.items.map((it) => [g, it])).filter(([, it]) => low(it.name) === low(use.name));
  const inGroup = all.filter(([g]) => low(g.name) === low(use.group));
  const found = inGroup.length ? inGroup : all;
  return found.length === 1 ? found[0][1] : null;
}
function stepTexts(r, factor, units) {
  // an ingredient linked in two different steps would be counted twice: show it in neither
  const seen = new Map();
  stepBlocks(r).forEach((b, i) => b.forEach((s) => (s.uses || []).forEach((u) => {
    const it = linkedItem(r, u);
    if (it) seen.set(it, (seen.get(it) ?? i) === i ? i : -1);
  })));
  return new Map((r.steps || []).map((s) => {
    const found = [];
    (s.uses || []).forEach((u) => {
      const it = linkedItem(r, u);
      if (!it || it.qty == null || seen.get(it) === -1) return;
      const words = u.as.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const m = new RegExp(`(?<![\\p{L}\\d])${words}(?![\\p{L}\\d])`, "iu").exec(s.text);
      if (!m || PART_BEFORE.test(s.text.slice(0, m.index)) || PER_PORTION.test(sentenceAt(s.text, m.index))) return;
      const end = m.index + m[0].length;
      if (/^\s*\(/.test(s.text.slice(end)) || found.some((f) => m.index < f.end && end > f.start)) return;
      found.push({ start: m.index, end, amount: units === "original" && it.original ? scaleOriginal(it.original, factor) : metricAmount(it, factor) });
    });
    let html = "", at = 0;
    found.sort((a, b) => a.end - b.end).forEach((f) => { html += esc(s.text.slice(at, f.end)) + ` <span class="amt">(${esc(f.amount)})</span>`; at = f.end; });
    return [s, html + esc(s.text.slice(at))];
  }));
}
// <<< amounts

function ingredientHTML(it, factor = 1, units = "metric") {
  const source = units === "original" && it.original;
  const qty = source ? scaleOriginal(it.original, factor) : metricAmount(it, factor);
  const small = source ? metricAmount(it, factor) : factor === 1 ? it.original : "";
  return `${qty ? `<span class="qty">${esc(qty)}</span> ` : ""}${esc(it.name)}${it.note ? `<span class="note">, ${esc(it.note)}</span>` : ""}${small ? ` <span class="orig">${esc(small)}</span>` : ""}`;
}

function ingredientsHTML(r, factor) {
  const keys = ingredientRows(r), units = unitsMode(r);
  return (r.ingredient_groups || []).map((g) => `
    ${g.name ? `<div class="group-name">${esc(g.name)}</div>` : ""}
    <ul class="ingredients">${g.items.map((it) => {
      const key = keys.get(it);
      return `<li data-use="recipe.ingredient" class="ing ${state.ingsDone.has(key) ? "done" : ""}" data-ing="${esc(key)}">
        <span class="check">${I.check}</span>
        <span class="txt">${ingredientHTML(it, factor, units)}</span></li>`;
    }).join("")}</ul>`).join("");
}

function ingredientText(it, factor, units = "metric") {
  const qty = units === "original" && it.original ? scaleOriginal(it.original, factor) : metricAmount(it, factor);
  return [qty, it.name].filter(Boolean).join(" ") + (it.note ? ", " + it.note : "");
}

function openShoppingSheet(r) {
  const factor = r.servings ? store.get("servings." + r.id, r.servings) / r.servings : 1;
  const units = unitsMode(r);
  const staples = new Set(r.staple_names || []); // in the pantry: listed, but unticked
  const rows = [...ingredientRows(r)].map(([it, k], i) => ({ key: String(i), it, text: ingredientText(it, factor, units), on: !state.ingsDone.has(k) && !staples.has(it.name) }));
  openSheet(`<div id="shop-pick"><h3>Shopping List</h3>
    <p class="hint">What you ticked off and your pantry staples are not selected. Staples are set in Settings.</p>
    <ul class="ingredients" id="shop">${rows.map((x) => `<li data-use="shop.tick" class="ing ${x.on ? "done" : ""}" data-k="${x.key}"><span class="check">${I.check}</span><span class="txt" style="text-decoration:none;color:var(--label)">${esc(x.text)}</span></li>`).join("")}</ul>
    <p class="hint shop-count" id="shop-count"></p>
    <div class="actions stack"><button data-use="shop.ah" class="btn primary press" id="shop-ah">Choose AH products</button>
    <button data-use="shop.list" class="btn plain press" id="shop-go">Add to Home Assistant list</button></div></div>
    <div id="ah" class="hidden"></div>`,
  (sh, close) => {
    const count = () => {
      const n = $$("#shop .ing.done", sh).length;
      $("#shop-count", sh).textContent = n ? `${n} item${n === 1 ? "" : "s"} selected` : "Nothing selected";
      $("#shop-go", sh).disabled = $("#shop-ah", sh).disabled = !n;
    };
    const chosen = () => $$("#shop .ing.done", sh).map((li) => rows.find((x) => x.key === li.dataset.k));
    $("#shop", sh).onclick = (e) => { const li = e.target.closest("[data-k]"); if (li) { li.classList.toggle("done"); count(); } };
    count();
    $("#shop-ah", sh).onclick = () => openAhProducts(sh, r, chosen(), factor, units);
    $("#shop-go", sh).onclick = async () => {
      const items = chosen().map((x) => x.text);
      try { const res = await api("/" + r.id + "/shopping", { method: "POST", body: { items } }); close(); toast(`Added ${res.added} to your list`); }
      catch (err) { toast(err.message); }
    };
  });
}

// ------------------------------------------------------------------ Albert Heijn
// >>> ah link (dev/test_amounts.js runs this block)
// Undocumented: opens "My list" at Albert Heijn with these products, p=<product id>:<packs>.
const AH_LIST_PATH = "/mijnlijst/add-multiple";
// On an iPhone with the AH app it opens the app, which adds the products; else the website.
function ahListUrl(products) {
  return `https://www.ah.nl${AH_LIST_PATH}?` + products.filter((p) => p.packs > 0).map((p) => `p=${p.id}:${p.packs}`).join("&");
}
// <<< ah link
// Line icons for products without a picture. The names are ICONS in ah_look.py, which chooses one.
const AH_ICONS = {
  general: '<path d="M4 9.5h16l-1.6 8.6a2 2 0 0 1-2 1.6H7.6a2 2 0 0 1-2-1.6zM8 9.5l3-5.5M16 9.5L13 4M9.5 13v3.5M14.5 13v3.5"/>',
  soup: '<path d="M3.5 11.5h17a8.5 7.5 0 0 1-5.5 7v1H9v-1a8.5 7.5 0 0 1-5.5-7zM9 8.5c-1-1.3 1-2 0-3.5M14 8.5c-1-1.3 1-2 0-3.5"/>',
  jar: '<path d="M7.5 3.5h9v3h-9zM8 6.5c-1.8 1-2.5 2-2.5 4v7a3 3 0 0 0 3 3h7a3 3 0 0 0 3-3v-7c0-2-.7-3-2.5-4M5.5 11.5h13M5.5 16.5h13"/>',
  bottle: '<path d="M10 3h4v4.5c0 1.5 2.5 2.2 2.5 5V19a2 2 0 0 1-2 2h-5a2 2 0 0 1-2-2v-6.5c0-2.8 2.5-3.5 2.5-5zM10 5.5h4M7.5 13.5h9"/>',
  drink: '<path d="M6 7.5h12l-1.3 12a1.5 1.5 0 0 1-1.5 1.5H8.8a1.5 1.5 0 0 1-1.5-1.5zM6.5 12h11M12.5 7.5l1.5-5h3"/>',
  sweet: '<rect x="5" y="3.5" width="14" height="17" rx="2"/><path d="M12 3.5v17M5 9.2h14M5 14.8h14"/>',
  bag: '<path d="M6.5 3.5h11L16.8 7c1.7 4 1.7 9 .7 13.5h-11C5.5 16 5.5 11 7.2 7zM7.2 7h9.6M9.5 13.5h5"/>',
  spice: '<path d="M8.5 8.5h7l1.5 10a2 2 0 0 1-2 2.2H9a2 2 0 0 1-2-2.2zM8.5 8.5V6.3a3.5 3 0 0 1 7 0v2.2M11 5.6h.01M13 5.6h.01M7.6 14h8.8"/>',
  carrot: '<path d="M14.5 9.5c-2-2-4.5-1-5.5 1.2L4 20l9.3-5c2.2-1 3.2-3.5 1.2-5.5zM14.5 9.5L20 8M14.5 9.5L16 4M14.5 9.5l3.7-3.7M10 11.5l1.5 1.5M7.5 15.5L9 17"/>',
  leaf: '<path d="M5 19c-1.5-8 4-14.5 15-14.5C20.5 14 14.5 20.5 7 18M4 21c2-5 5.5-8.5 10.5-11"/>',
  onion: '<path d="M12 7c4.5 1.5 7.5 4 7.5 7.5S16 20 12 20s-7.5-2-7.5-5.5S7.5 8.5 12 7zM12 7c0-1.5-.5-2.5-1.5-4M12 7c0-1.5.7-2.5 2-3.5M12 7c-2.5 3.5-3 8.5-1 13M12 7c2.5 3.5 3 8.5 1 13"/>',
  pepper: '<path d="M14.5 7c3.5 0 5 2.2 4.5 5.5-.7 5-6.5 8-15 7.5 5-1.5 6.8-4 7.2-7.5.3-3 .8-5.5 3.3-5.5zM11.8 9.5c1.5-1.2 4.5-1.3 6.5.3M15 7c0-1.7.7-3 2.5-3.8"/>',
  tomato: '<path d="M12 7.5c4.5-1.5 8 1.5 8 6s-3.5 7-8 7-8-2.5-8-7 3.5-7.5 8-6zM12 7.5V4M12 7.5L8.5 6M12 7.5L15.5 6M12 7.5l-2 2.5M12 7.5l2 2.5"/>',
  potato: '<path d="M7 7.5c3-3.5 8.5-4 11.5-.5 2.5 3 1.5 6.5-.5 9.5-2.5 3.7-7.5 4.5-11 2.5C2.5 16.5 4 11 7 7.5zM10 9.5l.5.5M15 9l.5.5M9 14.5l.5.5M14 14l.5.5"/>',
  apple: '<path d="M12 8c2-1.5 7-1.5 7.5 3.5.4 4.5-2.5 9-5 9-1 0-1.5-.5-2.5-.5s-1.5.5-2.5.5c-2.5 0-5.4-4.5-5-9C5 6.5 10 6.5 12 8zM12 8c0-2 .5-3.5 2.5-5"/>',
  citrus: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="5.8"/><path d="M12 6.2v11.6M7 9.1l10 5.8M17 9.1L7 14.9"/>',
  meat: '<path d="M5 8.5C7 4 15 3 18.5 7c3 3.5 1 8-2.5 8.5-2.5.4-3 1.5-4.5 3.5-2 2.5-6 1.5-7-2-.8-2.8-.7-5.5.5-8.5z"/><circle cx="14" cy="9.5" r="1.9"/>',
  chicken: '<path d="M11 14.5C8.5 12 9 7.5 12 5s6.5-2 8 0 1.5 5-1 8-6.5 3.5-8 1.5zM11 14.5l-4.2 4.2M9.5 13l-4.2 4.2a1.8 1.8 0 1 0-1.3 2.3 1.8 1.8 0 1 0 2.8.8z"/>',
  fish: '<path d="M3.5 12c3-4.5 8.5-6 13-2l4-3.5c-.8 3.5-.8 7.5 0 11l-4-3.5c-4.5 4-10 2.5-13-2zM7.5 11.3h.01M11 9.3c.8 1.7.8 3.7 0 5.4"/>',
  egg: '<path d="M12 3.5c3.5 0 6.5 5.5 6.5 10a6.5 7 0 0 1-13 0c0-4.5 3-10 6.5-10zM9 13.5c0-2 .7-3.7 1.7-5"/>',
  cheese: '<path d="M3.5 11.5L14 5c4 .5 6.5 3 6.5 6.5zM3.5 11.5h17v7h-17zM8 15h.01M12.5 16h.01M16.5 14.3h.01M13.5 8.8h.01"/>',
  milk: '<path d="M8.5 3h7v3l2 3.5V21h-11V9.5l2-3.5zM8.5 6h7M6.5 9.5h11M6.5 16h11"/>',
  bread: '<path d="M6.5 5h11a3.3 3.3 0 0 1 1.5 6.2V19a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-7.8A3.3 3.3 0 0 1 6.5 5zM9.5 9.5l-1 2M13 9.5l-1 2M16.5 9.5l-1 2"/>',
  bowl: '<path d="M3.5 12h17c0 4-2.5 6.7-5.5 7.5v1H9v-1c-3-.8-5.5-3.5-5.5-7.5zM6 12c.5-3 3-4.5 6-4.5s5.5 1.5 6 4.5M14 7.5L20 3M11.5 7.5L17.5 2.5"/>',
  beans: '<path d="M3.5 18.5C4 10 10 4.5 19 4.5c1.5 9-5 15.5-15.5 14zM19 4.5L21 3"/><circle cx="8.3" cy="15" r="1.6"/><circle cx="11.9" cy="11.7" r="1.9"/><circle cx="15.6" cy="8.2" r="1.6"/>',
  block: '<path d="M4 9.5L12 6l8 3.5v6L12 19l-8-3.5zM4 9.5l8 3.5 8-3.5M12 13v6"/>',
};
// The square before a product. The picture lies over nothing but the light tile; when it can't be
// loaded, openAhProducts takes it off and the icon shows. The tile keeps its size all along.
function ahTile(icon, picture) {
  return `<span class="ah-tile ${picture ? "photo" : ""}" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${AH_ICONS[icon] || AH_ICONS.general}</svg>${
    picture ? `<img alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" src="${esc(picture)}">` : ""}</span>`;
}
const euro = (n) => "€ " + n.toFixed(2).replace(".", ",");
const AH_STAGE = { products: "Getting the AH products…", words: "Searching for your ingredients…", choose: "Choosing products…" };
const AH_WHY = { not_at_ah: "Not at AH", none: "No product found", choose: "Choose a product" };

// The second screen of the shopping sheet: a product and a number of packs per ingredient.
// The server matches and counts (ah.py); the packs you set here are only for this link.
function openAhProducts(sh, r, rows, factor, units) {
  const box = $("#ah", sh), first = $("#shop-pick", sh), servings = r.servings ? store.get("servings." + r.id, r.servings) : null;
  const byLine = new Map(rows.map((x) => [Number(x.key), x]));
  const mine = new Map(); // packs set with the stepper, by product
  let data = null, listY = 0;
  const broken = new Set(); // pictures that did not load: their icon from now on
  const photos = new Map(), wanted = new Set(); // links that came later, and the products asked for
  const tile = (id, icon, picture) => { const url = picture || photos.get(id); return ahTile(icon, broken.has(url) ? null : url); };
  // Pictures for the products on the screen that have none: asked after drawing, because the
  // server may have to ask Albert Heijn. Only their tiles change; without an answer the icons stay.
  async function addPhotos(products) {
    const ids = products.filter(([id, , picture]) => !picture && !wanted.has(id)).map(([id]) => id).slice(0, 60);
    if (!ids.length) return;
    ids.forEach((id) => wanted.add(id));
    let found;
    try { found = (await api("/ah/photos", { method: "POST", body: { ids } })).photos; } catch { return; }
    for (const [id, icon] of products) {
      if (!found[id]) continue;
      photos.set(id, found[id]);
      $$(`[data-p="${id}"] .ah-tile:not(.photo), [data-id="${id}"] .ah-tile:not(.photo)`, box).forEach((t) => { t.outerHTML = tile(id, icon, null); });
    }
  }
  const rowPhotos = (rows) => addPhotos(rows.map(([id, , , , icon, picture]) => [id, icon, picture]));
  // "error" does not bubble, so it is caught on the way down
  if (box._broken) box.removeEventListener("error", box._broken, true);
  box._broken = (e) => {
    const img = e.target.closest?.(".ah-tile img");
    if (!img) return;
    broken.add(img.getAttribute("src"));
    img.parentElement.classList.remove("photo");
    img.remove();
  };
  box.addEventListener("error", box._broken, true);
  // Drawing the list again (a tap on the stepper) keeps the loaded pictures, so nothing flashes.
  const redraw = (html) => {
    const had = new Map($$(".ah-tile img", box).map((img) => [img.getAttribute("src"), img]));
    box.innerHTML = html;
    $$(".ah-tile img", box).forEach((img) => { const old = had.get(img.getAttribute("src")); if (old) { had.delete(img.getAttribute("src")); img.replaceWith(old); } });
  };
  const firstY = sh.scrollTop;
  const open = () => sh.isConnected && !box.classList.contains("hidden") && box._r === byLine; // not closed, not gone back
  const head = (title) => `<div class="ah-head"><button data-use="ah.back" class="icon-btn press" data-a="back" aria-label="Back">${I.back}</button><h3>${title}</h3></div>`;
  const packsOf = (p) => mine.get(p.id) ?? p.packs;
  // an amount "per bowl" counts for every serving
  const lineText = (i) => {
    const line = data.lines.find((l) => l.i === i), x = byLine.get(i);
    return line.per_portion ? `${ingredientText(x.it, 1, units)} × ${formatQty(line.per_portion, null)} servings` : ingredientText(x.it, factor, units);
  };
  const toFirst = () => { box.classList.add("hidden"); box.innerHTML = ""; first.classList.remove("hidden"); sh.scrollTop = firstY; };

  async function load() {
    const show = (stage) => {
      box.innerHTML = `${head("Albert Heijn")}<div class="ah-wait" role="status"><span class="spinner"></span>${AH_STAGE[stage] || AH_STAGE.products}</div>`;
      $('[data-a="back"]', box).onclick = toFirst;
    };
    show("products");
    try {
      const body = { updated: r.updated, servings, lines: rows.map((x) => ({ i: Number(x.key), name: x.it.name })) };
      let res;
      while ((res = await api(`/${r.id}/ah`, { method: "POST", body })).pending) { if (!open()) return; show(res.stage); }
      if (!open()) return;
      data = res;
      products();
    } catch (err) {
      if (!open()) return;
      box.innerHTML = `${head("Albert Heijn")}<p class="hint">${esc(err.message)}</p><div class="actions"><button data-use="-" class="btn plain press" data-a="again">Try again</button></div>`;
      $('[data-a="back"]', box).onclick = toFirst;
      $('[data-a="again"]', box).onclick = load;
    }
  }

  function products() {
    const chosen = data.products.map((p) => ({ ...p, packs: packsOf(p) }));
    const buy = chosen.filter((p) => p.packs > 0);
    const total = buy.reduce((sum, p) => sum + (p.price || 0) * p.packs, 0), unpriced = buy.filter((p) => p.price == null).length;
    const day = data.fetched ? new Date(data.fetched).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "";
    const row = (p) => {
      const why = [p.unsure ? "is this the right product?" : "", ...(mine.has(p.id) ? [] : p.check)].filter(Boolean);
      return `<li class="ah-item ${p.packs ? "" : "off"}" data-p="${p.id}">
        <button data-use="ah.change" class="ah-main" data-a="pick" aria-label="Change ${esc(p.name)}">${tile(p.id, p.icon, p.picture)}<span class="ah-txt"><b>${esc(p.name)}</b>
          <span class="ah-sub">${[p.size, p.price == null ? "no price" : euro(p.price)].filter(Boolean).map(esc).join(" · ")}</span>
          ${p.lines.map((i) => `<span class="ah-for">${esc(lineText(i))}</span>`).join("")}
          ${why.length ? `<span class="ah-check"><b>Check</b> ${esc(why.join(" · "))}</span>` : ""}</span></button>
        <div class="stepper"><button data-use="ah.packs" data-run data-a="less" aria-label="One pack less" ${p.packs ? "" : "disabled"}>${I.minus}</button><span aria-label="Packs">${p.packs}</span><button data-use="ah.packs" data-run data-a="more" aria-label="One pack more" ${p.packs < 99 ? "" : "disabled"}>${I.plus}</button></div></li>`;
    };
    redraw(`${head("Albert Heijn")}
      ${data.ai === "failed" && data.missing.length ? `<p class="hint ah-failed">The AI didn't answer, so nothing was chosen for you. Tap an ingredient to choose from the search results.</p>` : ""}
      ${chosen.length ? `<ul class="ah-list">${chosen.map(row).join("")}</ul>` : ""}
      ${data.missing.length ? `<div class="sub-h">Without a product</div>
        <ul class="ah-list">${data.missing.map((m) => `<li class="ah-item"><button data-use="ah.find" class="ah-main" data-a="find" data-i="${m.i}"><span class="ah-txt"><b>${esc(lineText(m.i))}</b><span class="ah-sub">${AH_WHY[m.why]}</span></span></button></li>`).join("")}</ul>
        <div class="actions"><button data-use="ah.rest" class="btn plain press" data-a="rest">Add ${data.missing.length === 1 ? "this" : `these ${data.missing.length}`} to Home Assistant list</button></div>` : ""}
      ${chosen.length ? `<div class="ah-total"><span>Estimated total</span><b>${euro(total)}</b></div>
        <p class="ah-date">${unpriced ? `${unpriced} without a price. ` : ""}Products and prices downloaded on ${esc(day)}</p>
        <div class="actions stack"><a data-use="ah.open" class="btn primary press ${buy.length ? "" : "off"}" id="ah-open" target="_blank" rel="noopener"${buy.length ? ` href="${esc(ahListUrl(buy))}"` : ' aria-disabled="true"'}>Open in Albert Heijn</a>
        <button data-use="ah.copy" class="btn plain press" data-a="copy" ${buy.length ? "" : "disabled"}>${I.copy}Copy link</button></div>
        <p class="hint ah-note">The link asks Albert Heijn to put these on your list. Check there that they arrived.</p>` : ""}`);
    $('[data-a="back"]', box).onclick = toFirst;
    $$("[data-p]", box).forEach((li) => {
      const p = chosen.find((x) => x.id === Number(li.dataset.p));
      $('[data-a="pick"]', li).onclick = () => pick(p.lines, p.id);
      for (const [act, by] of [["less", -1], ["more", 1]]) $(`[data-a="${act}"]`, li).onclick = () => {
        mine.set(p.id, Math.min(99, Math.max(0, p.packs + by)));
        const y = sh.scrollTop;
        products();
        sh.scrollTop = y;
        $(`[data-p="${p.id}"] [data-a="${act}"]`, box).focus({ preventScroll: true });
      };
    });
    $$('[data-a="find"]', box).forEach((b) => b.onclick = () => pick([Number(b.dataset.i)], null));
    $('[data-a="copy"]', box)?.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(ahListUrl(buy)); toast("Link copied"); } catch { toast("Couldn't copy the link"); }
    });
    $('[data-a="rest"]', box)?.addEventListener("click", async (e) => {
      const b = e.currentTarget, items = data.missing.map((m) => byLine.get(m.i).text);
      b.disabled = true;
      try { const res = await api(`/${r.id}/shopping`, { method: "POST", body: { items } }); toast(`Added ${res.added} to your list`); b.textContent = "Added to Home Assistant list"; }
      catch (err) { toast(err.message); b.disabled = false; }
    });
    addPhotos(data.products.map((p) => [p.id, p.icon, p.picture]));
  }

  // Another product: the shortlist first, or search. The choice is remembered for the household.
  function pick(lines, current) {
    listY = sh.scrollTop;
    const groups = new Map(); // two different ingredients can share a product: say which one changes
    lines.forEach((i) => { const { key } = data.lines.find((l) => l.i === i); groups.set(key, [...(groups.get(key) || []), i]); });
    const on = new Set(groups.keys());
    const short = [...new Map(lines.flatMap((i) => data.shortlists[i] || []).map((p) => [p[0], p])).values()];
    const back = () => { products(); sh.scrollTop = listY; };
    const rowsHTML = (list, empty) => (list.length ? list.map(([id, name, size, price, icon, picture]) => `<button data-use="ah.choose" data-id="${id}" ${id === current ? 'aria-current="true"' : ""}>${tile(id, icon, picture)}<span class="ah-txt"><b>${esc(name)}</b><span class="ah-sub">${[size, price == null ? "no price" : euro(price)].filter(Boolean).map(esc).join(" · ")}</span></span>${id === current ? I.check : ""}</button>`).join("") : `<p class="hint">${empty}</p>`);
    box.innerHTML = `${head("Choose a product")}
      ${groups.size > 1 ? `<p class="hint">Change it for</p><div class="ah-which">${[...groups].map(([key, is]) => `<button data-use="ah.which" class="chip press on" data-key="${esc(key)}" aria-pressed="true">${esc(byLine.get(is[0]).it.name)}</button>`).join("")}</div>`
        : `<p class="hint">${lines.map((i) => esc(lineText(i))).join("<br>")}</p>`}
      <input class="field" id="ah-q" type="search" placeholder="Search AH products" aria-label="Search AH products" autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="search">
      <div class="menu ah-results" id="ah-results">${rowsHTML(short, "Nothing found. Try a Dutch word.")}</div>
      <div class="menu ah-none"><button data-use="ah.not-at-ah" data-id="">Not at AH</button></div>`;
    sh.scrollTop = 0;
    $('[data-a="back"]', box).onclick = back;
    $$("[data-key]", box).forEach((b) => b.onclick = () => {
      if (on.has(b.dataset.key) && on.size === 1) return; // at least one
      const now = !on.delete(b.dataset.key);
      if (now) on.add(b.dataset.key);
      b.classList.toggle("on", now);
      b.setAttribute("aria-pressed", now);
    });
    const field = $("#ah-q", box), results = $("#ah-results", box);
    rowPhotos(short);
    let timer, asked = 0, searched = false;
    field.oninput = () => {
      clearTimeout(timer);
      const q = field.value.trim(), turn = ++asked;
      if (!q) { results.innerHTML = rowsHTML(short, "Nothing found. Try a Dutch word."); return; }
      if (!searched) { searched = true; Usage.count("ah.search"); }
      timer = setTimeout(async () => {
        try {
          const res = await api("/ah/search", { method: "POST", body: { q } });
          if (turn !== asked || !results.isConnected) return;
          results.innerHTML = rowsHTML(res.products, "Nothing found. Try a Dutch word.");
          setTimeout(() => { if (turn === asked && results.isConnected) rowPhotos(res.products); }, 700); // not for every letter typed
        } catch (err) { if (turn === asked) toast(err.message); }
      }, 250);
    };
    let busy = false;
    box.onclick = async (e) => {
      const b = e.target.closest("[data-id]");
      if (!b || busy || !results.isConnected) return;
      busy = true;
      const choice = { lines: [...on].flatMap((key) => groups.get(key)), product: b.dataset.id ? Number(b.dataset.id) : null };
      try {
        const res = await api(`/${r.id}/ah/plan`, { method: "POST", body: { updated: r.updated, servings, lines: data.lines, choice } });
        if (!results.isConnected) return;
        // packs you set stay, unless the product now covers something else
        const before = new Map(data.products.map((p) => [p.id, p.lines.join()]));
        res.products.forEach((p) => { if (before.get(p.id) !== p.lines.join()) mine.delete(p.id); });
        data = { ...data, ...res };
        back();
      } catch (err) { toast(err.message); }
      finally { busy = false; }
    };
  }

  first.classList.add("hidden");
  box.classList.remove("hidden");
  box._r = byLine;
  sh.scrollTop = 0;
  load();
}

function stepsHTML(r) {
  const picked = store.get("alt." + r.id, {});
  const clipOf = (s) => (r.video_url && s.clip) || null;
  const texts = stepTexts(r, r.servings ? store.get("servings." + r.id, r.servings) / r.servings : 1, unitsMode(r));
  const stepBody = (s, n) => `<p>${texts.get(s)}</p>
      ${(s.timers || []).length ? `<div class="timers">${s.timers.map((t) =>
        `<button data-use="?step.timer" class="timer-chip glass press" data-timer="${t.seconds}" data-label="${esc(t.label || "Step " + n)}">${I.timer}${esc(secondsLabel(t.seconds))}</button>`).join("")}</div>` : ""}
      ${s.tip ? `<div class="tipline"><b>Tip</b> · ${esc(s.tip)}</div>` : ""}`;
  const blocks = stepBlocks(r);
  const keys = contentKeys(blocks.map((b) => b[0].text));
  return `<ol class="steps">${blocks.map((b, i) => {
    const key = keys[i];
    const pick = Math.min(picked[key] || 0, b.length - 1);
    const done = state.stepsDone.has(key), clip = clipOf(b[pick]);
    return `<li class="step ${done ? "done" : ""}" data-step="${esc(key)}"${clip ? ` data-clip="${clip.start},${clip.end}"` : ""}>
      <div class="under" aria-hidden="true">${I.check}</div><div class="step-row">
      <div class="side"><button data-use="?step.number" class="num" aria-label="Cross off step ${i + 1}" aria-pressed="${done}"><span>${i + 1}</span>${I.check}</button>
      ${clip ? `<button data-use="?step.play" class="at" aria-label="Play step ${i + 1} in the video, from ${clock(clip.start)}">${I.play}${clock(clip.start)}</button>` : ""}</div>
      <div class="body">${b.length > 1 ? `<div class="seg" role="group" aria-label="Ways to do step ${i + 1}">${b.map((s, j) =>
        `<button data-use="?step.switch" class="${j === pick ? "on" : ""}" data-alt="${j}" aria-pressed="${j === pick}">${esc(s.label || "Option " + "ABCDEFGH"[j % 8])}</button>`).join("")}</div>` : ""}
      ${stepBody(b[pick], i + 1)}</div></div></li>`;
  }).join("")}</ol>`;
}

// "Get ready first": what to chop, mix or marinate before step 1. Amounts follow like in the steps.
function openPrepSheet(r) {
  const factor = r.servings ? store.get("servings." + r.id, r.servings) / r.servings : 1;
  const texts = stepTexts({ ...r, steps: r.prep }, factor, unitsMode(r));
  const keys = contentKeys(r.prep.map((p) => p.text));
  openSheet(`<h3>Get ready first</h3>
    <ul class="ingredients" id="prep">${r.prep.map((p, i) => `<li data-use="recipe.prep-tick" class="ing ${state.prepDone.has(keys[i]) ? "done" : ""}" data-prep="${esc(keys[i])}">
      <span class="check">${I.check}</span><span class="txt">${texts.get(p)}</span></li>`).join("")}</ul>`,
  (sh) => {
    $("#prep", sh).onclick = (e) => {
      const li = e.target.closest("[data-prep]");
      if (!li) return;
      li.classList.toggle("done") ? state.prepDone.add(li.dataset.prep) : state.prepDone.delete(li.dataset.prep);
      navigator.vibrate?.(8);
    };
  });
}

function myTipsHTML(r) {
  return `<div class="notes-box"><b>My tips</b>${r.my_notes ? `<span>${esc(r.my_notes)}</span>` : "<span>Nothing yet.</span>"}
    <button data-use="recipe.tips" class="add-tip" data-act="tips">${r.my_notes ? "Change my tips" : "Add a tip"}</button></div>`;
}

function weekButtonHTML(r) {
  const on = inWeek(r);
  return `<button data-use="recipe.week" class="icon-btn glass press ${on ? "accent" : ""}" data-act="week" aria-label="This week" aria-pressed="${on}">${on ? I.weekOn : I.week}</button>`;
}

async function toggleWeek(r, button) {
  if (button.dataset.busy) return;
  button.dataset.busy = "1";
  const on = !inWeek(r);
  try {
    const saved = await api("/" + r.id, { method: "PATCH", body: { this_week: on } });
    r.week_until = saved.week_until;
    const item = (state.recipes || []).find((x) => x.id === r.id);
    if (item) item.week_until = saved.week_until;
    button.outerHTML = weekButtonHTML(r);
    $('[data-act="week"]').onclick = (e) => toggleWeek(r, e.currentTarget);
    toast(on ? "Added to This week for 7 days" : "Removed from This week", 2000, true);
  } catch (err) { toast(err.message); delete button.dataset.busy; }
}

// The end of the recipe page: log that it was made today. Once logged, the same button undoes it.
function cookedHTML(r) {
  const done = !!r.times_cooked && daysSince(r.last_cooked) <= 0;
  return `<section class="block cooked-log">
    <button data-use="${done ? "recipe.cooked-undo" : "recipe.cooked"}" class="cooked-btn press ${done ? "glass done" : ""}" data-act="cooked" aria-pressed="${done}">${I.check}<span>${done ? "Cooked today" : "Cooked it"}</span>${done ? `<span class="cooked-undo">Undo</span>` : ""}</button>
    ${r.times_cooked ? `<div class="cooked-when">${esc(madeText(r))}</div>` : ""}</section>`;
}

async function toggleCooked(r, button) {
  if (button.dataset.busy) return;
  button.dataset.busy = "1";
  const on = button.getAttribute("aria-pressed") !== "true";
  try {
    // the phone's date: that is the "today" you mean. Undo takes out the day the button showed.
    const saved = await api("/" + r.id, { method: "PATCH", body: { cooked: on, date: on ? today() : r.last_cooked } });
    for (const x of [r, listItem(r.id)]) if (x) { x.times_cooked = saved.times_cooked; x.last_cooked = saved.last_cooked; }
    if ($(".detail")?.dataset.id !== r.id) return;
    $(".cooked-log").outerHTML = cookedHTML(r);
    bindCooked(r);
    const line = $(".made-line");
    line.textContent = madeText(r);
    line.hidden = !r.times_cooked;
    navigator.vibrate?.(10);
  } catch (err) { toast(err.message); delete button.dataset.busy; }
}
const bindCooked = (r) => $('[data-act="cooked"]')?.addEventListener("click", (e) => toggleCooked(r, e.currentTarget));

// Probably read incompletely (check.py says why). "It's fine" hides it until something new is wrong.
function checkHTML(r) {
  if (!r.check?.length) return "";
  return `<div class="check-panel" id="checkpanel"><b>Check this</b>
    <ul>${r.check.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
    <div class="row"><button data-use="recipe.check-fix" class="chip press go" data-act="fix">${r.to_fix > 1 ? `Fix ${r.to_fix} things` : "Fix it"}</button>
    <button data-use="recipe.check-ok" class="chip glass press" data-act="check-ok">It's fine</button></div></div>`;
}

async function dismissCheck(r) {
  try { await api("/" + r.id, { method: "PATCH", body: { check_ok: true } }); } catch (err) { return toast(err.message); }
  r.check = [];
  const item = (state.recipes || []).find((x) => x.id === r.id);
  if (item) item.check = [];
  $("#checkpanel")?.remove();
}

function detailHTML(r) {
  const busy = r.status === "queued" || r.status === "processing";
  const servings = r.servings || null;
  const wanted = store.get("servings." + r.id, servings);
  const factor = servings && wanted ? wanted / servings : 1;
  const eyebrow = r.tags && r.tags.length
    ? r.tags.slice(0, 3).map((t) => `<button data-use="recipe.tag-top" class="eyebrow-tag" data-tag="${esc(t)}">${esc(tagLabel(t))}</button>`).join('<span class="dot">·</span>')
    : esc(PLATFORM[(r.source || {}).platform] || "");
  const errorPanel = r.status === "error" ? `<div class="error-panel"><h3>Couldn't read this recipe</h3><p>${esc(r.error || "Unknown error")}</p>
      <div class="row"><button data-use="?recipe.again" class="btn plain press" data-act="retry">${I.retry}Try again</button>
      <button data-use="?recipe.delete" class="btn danger press" data-act="delete">${I.trash}Delete</button></div>
      ${r.original_text ? `<div class="notes-box" style="white-space:pre-wrap;margin-top:16px"><b>Your original note</b>${esc(r.original_text)}</div>` : ""}</div>` : "";
  const busyPanel = busy ? `<div class="error-panel"><h3 style="display:flex;gap:10px;align-items:center"><span class="spinner"></span>${esc(r.progress || "Waiting in line")}</h3>
      <p>This usually takes 20–60 seconds. You can leave this page.</p></div>` : "";
  const cookOn = store.get("wake", true);
  const side = r.video_url ? "with-video" : (r.ingredient_groups || []).length ? "with-ings" : "";
  const m = r.media || {};
  return `<div class="detail page ${state.shuffle ? "shuffling" : ""} ${side}" style="--va:${m.width && m.height ? (m.width / m.height).toFixed(4) : 0.5625}">
    <div class="nav-bar glass dense" id="navbar"><div class="t">${esc(r.title || "")}</div></div>
    <div class="nav-float">
      <div><button data-use="recipe.back" class="icon-btn glass press" data-act="back" aria-label="Back">${I.back}</button></div>
      <div>${state.shuffle ? `<button data-use="?shuffle.delete" class="icon-btn glass press" data-act="bin" aria-label="Delete">${I.trash}</button>` : ""}
      ${r.status === "ready" ? weekButtonHTML(r) : ""}
      <button data-use="recipe.favourite" class="icon-btn glass press ${r.favorite ? "accent" : ""}" data-act="fav" aria-label="Favourite">${r.favorite ? I.heartFill : I.heart}</button>
      <button data-use="recipe.more" class="icon-btn glass press" data-act="more" aria-label="More">${I.more}</button></div>
    </div>
    ${heroHTML(r)}
    <div class="head">
      ${eyebrow ? `<div class="eyebrow">${eyebrow}</div>` : ""}
      <h1 class="title" id="title">${esc(r.title || (busy ? "Saving recipe…" : "Untitled"))}</h1>
      ${r.status === "ready" ? ratingHTML(r) : ""}
      <div class="made-line" ${r.times_cooked ? "" : "hidden"}>${esc(madeText(r))}</div>
      ${r.description ? `<div class="desc">${esc(r.description)}</div>` : ""}
      ${factsHTML(r)}
      ${sourceLink(r)}
      ${r.status === "ready" ? collectHTML(r) : ""}
    </div>
    ${errorPanel}${busyPanel}
    ${checkHTML(r)}
    ${photosHTML(r)}
    ${(r.ingredient_groups || []).length ? `<section class="block ing-block">
      <div class="block-head"><div class="head-left"><h2>Ingredients</h2>${r.status === "ready" ? `<button data-use="recipe.edit" class="edit-chip press" data-act="edit">Edit</button>` : ""}</div>
        ${servings ? `<div class="stepper glass"><button data-use="recipe.servings" data-run class="press" data-serv="-1" aria-label="Fewer servings">${I.minus}</button>
          <span id="serv">${wanted} serving${wanted === 1 ? "" : "s"}</span>
          <button data-use="recipe.servings" data-run class="press" data-serv="1" aria-label="More servings">${I.plus}</button></div>` : ""}
      </div>
      ${hasOriginal(r) ? `<div class="seg units" role="group" aria-label="Units">${[["metric", "Metric"], ["original", "Original"]].map(([id, label]) =>
        `<button data-use="recipe.units" class="${unitsMode(r) === id ? "on" : ""}" data-units="${id}" aria-pressed="${unitsMode(r) === id}">${label}</button>`).join("")}</div>` : ""}
      <div id="ings">${ingredientsHTML(r, factor)}</div>
      <button data-use="recipe.shopping" class="cook-toggle glass press" data-act="shop">${I.cart}<span>Add to shopping list</span></button>
    </section>` : ""}
    ${(r.steps || []).length ? `<section class="block">
      <div class="block-head"><h2>Steps</h2></div>
      ${(r.prep || []).length ? `<button data-use="recipe.prep" class="cook-toggle glass press" data-act="prep">${I.ready}<span>Get ready first</span></button>` : ""}
      ${stepsHTML(r)}
      <button data-use="recipe.wake" class="cook-toggle glass press ${cookOn ? "on" : ""}" data-act="wake">${I.sun}<span>${cookOn ? "Screen stays on while cooking" : "Keep screen on while cooking"}</span></button>
      ${r.status === "ready" ? myTipsHTML(r) : ""}
      ${r.source_notes ? `<div class="notes-box"><b>From the source</b><span>${esc(r.source_notes)}</span></div>` : ""}
      ${r.tags && r.tags.length ? `<div class="tags">${r.tags.map((t) => `<button data-use="recipe.tag" class="tag press" data-tag="${esc(t)}">#${esc(tagLabel(t))}</button>`).join("")}</div>` : ""}
    </section>` : ""}
    ${r.status === "ready" ? cookedHTML(r) : ""}
    ${r.video_url && (r.ingredient_groups || []).length ? `<button data-use="recipe.jump" class="jump-ings chip glass dense press" data-act="jump">Ingredients</button>` : ""}
  </div>`;
}

function bindDetail(r) {
  $('[data-act="back"]').onclick = goBack;
  $('[data-act="week"]')?.addEventListener("click", (e) => toggleWeek(r, e.currentTarget));
  $('[data-act="more"]').onclick = () => openMoreSheet(r);
  bindCooked(r);
  bindCollect(r);
  $('[data-act="bin"]')?.addEventListener("click", deleteShuffled);
  $('[data-act="fav"]').onclick = async (e) => {
    r.favorite = !r.favorite;
    e.currentTarget.innerHTML = r.favorite ? I.heartFill : I.heart;
    e.currentTarget.classList.toggle("accent", r.favorite);
    const item = (state.recipes || []).find((x) => x.id === r.id);
    if (item) item.favorite = r.favorite;
    await api("/" + r.id, { method: "PATCH", body: { favorite: r.favorite } }).then((saved) => { r.updated = saved.updated; }).catch((err) => toast(err.message));
  };
  $('[data-act="retry"]')?.addEventListener("click", () => retry(r, "recipe.again"));
  $$('[data-act="addphoto"]').forEach((b) => b.onclick = () => pickPhoto(r, "recipe.photo-add"));
  $$("[data-delphoto]").forEach((b) => b.onclick = () => deletePhoto(r, b.dataset.delphoto));
  const slides = $("#slides");
  if (slides && $("#dots")) {
    let at = 0;
    slides.addEventListener("scroll", () => {
      const i = Math.round(slides.scrollLeft / slides.clientWidth);
      if (i !== at) { at = i; Usage.count("recipe.photo-swipe", true); }
      $$("#dots i").forEach((d, n) => d.classList.toggle("on", n === i));
    }, { passive: true });
  }
  $$("[data-star]").forEach((b) => b.onclick = async () => {
    const n = Number(b.dataset.star);
    r.rating = r.rating === n ? null : n; // tapping the same star again clears it
    $$("[data-star]").forEach((x) => {
      const on = Number(x.dataset.star) <= (r.rating || 0);
      x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); x.innerHTML = on ? I.starOn : I.starOff;
    });
    const item = (state.recipes || []).find((x) => x.id === r.id);
    if (item) item.rating = r.rating;
    await api("/" + r.id, { method: "PATCH", body: { rating: r.rating } }).then((saved) => { r.updated = saved.updated; }).catch((err) => toast(err.message));
  });
  $$("[data-tag]").forEach((b) => b.onclick = () => {
    setOnlyFilter(b.dataset.tag);
    state.tab = "all";
    state.libraryY = 0; // the filtered list starts at the top
    location.hash = "#/";
    window.scrollTo(0, 0);
  });
  $('[data-act="shop"]')?.addEventListener("click", () => openShoppingSheet(r));
  $('[data-act="prep"]')?.addEventListener("click", () => openPrepSheet(r));
  $$('[data-act="edit"]').forEach((b) => b.onclick = () => editRecipe(r));
  if ($('[data-act="fix"]')) {
    // looked up ahead (it reads the saved source), so the first field can have the keyboard right after the tap
    const data = { now: null, wait: api("/" + r.id + "/check") };
    data.wait.then((d) => { data.now = d; }, () => {});
    $('[data-act="fix"]').onclick = async () => {
      if (!data.now) await data.wait.catch(() => { data.wait = api("/" + r.id + "/check"); }); // tried again after a failure
      getEditor().fix(r, data);
    };
  }
  $('[data-act="check-ok"]')?.addEventListener("click", () => dismissCheck(r));
  $('[data-act="tips"]')?.addEventListener("click", () => openTipsSheet(r));
  $('[data-act="delete"]')?.addEventListener("click", () => removeRecipe(r, "recipe.delete"));

  // compact nav bar after the title scrolls away
  const navbar = $("#navbar"), title = $("#title");
  // landscape: once the ingredients are above the screen, a button brings them back
  const jump = $(".jump-ings"), ingBlock = $(".ing-block");
  jump?.addEventListener("click", () => window.scrollBy({ top: ingBlock.getBoundingClientRect().top - 40, behavior: "smooth" }));
  const onScroll = () => {
    navbar.classList.toggle("show", title.getBoundingClientRect().bottom < 60);
    jump?.classList.toggle("show", ingBlock.getBoundingClientRect().bottom < 80);
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  detailCleanup.push(() => window.removeEventListener("scroll", onScroll));

  // ingredients
  const ings = $("#ings");
  if (ings) ings.onclick = (e) => {
    const li = e.target.closest("[data-ing]");
    if (!li) return;
    const done = li.classList.toggle("done");
    done ? state.ingsDone.add(li.dataset.ing) : state.ingsDone.delete(li.dataset.ing);
    navigator.vibrate?.(8);
  };
  const factorNow = () => (r.servings ? store.get("servings." + r.id, r.servings) / r.servings : 1);
  $$("[data-units]").forEach((b) => b.onclick = () => {
    store.set("units." + r.id, b.dataset.units);
    $$("[data-units]").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); });
    $("#ings").innerHTML = ingredientsHTML(r, factorNow());
    redrawSteps();
  });
  $$("[data-serv]").forEach((b) => b.onclick = () => {
    const cur = store.get("servings." + r.id, r.servings);
    const next = Math.max(1, Math.min(99, cur + Number(b.dataset.serv)));
    store.set("servings." + r.id, next);
    $("#serv").textContent = `${next} serving${next === 1 ? "" : "s"}`;
    $("#ings").innerHTML = ingredientsHTML(r, next / r.servings);
    redrawSteps();
  });

  // the amounts in the steps follow the servings and the units
  const tickStep = (li) => {
    const from = li.offsetHeight;
    const done = li.classList.toggle("done");
    li.querySelector(".num").setAttribute("aria-pressed", done);
    done ? state.stepsDone.add(li.dataset.step) : state.stepsDone.delete(li.dataset.step);
    if (!reducedMotion())
      li.animate([{ height: from + "px" }, { height: li.offsetHeight + "px" }], { duration: 260, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" });
    navigator.vibrate?.(8);
  };
  const redrawSteps = () => { const list = $("ol.steps"); if (list) { list.outerHTML = stepsHTML(r); bindSteps(); } };

  // steps + timers (one handler on the list: it is redrawn when another way is picked)
  const bindSteps = () => {
    const list = $("ol.steps");
    if (!list) return;
    const swiped = swipeSteps(list, (li) => { Usage.count("step.swipe"); tickStep(li); });
    list.onclick = (e) => {
      const li = e.target.closest("li.step");
      if (!li || swiped()) return;
      const timer = e.target.closest(".timer-chip");
      if (timer) { Usage.count("step.timer"); return Timers.start(Number(timer.dataset.timer), timer.dataset.label, r); }
      const alt = e.target.closest("[data-alt]");
      if (alt) {
        Usage.count("step.switch");
        store.set("alt." + r.id, { ...store.get("alt." + r.id, {}), [li.dataset.step]: Number(alt.dataset.alt) });
        list.outerHTML = stepsHTML(r);
        return bindSteps();
      }
      const num = e.target.closest(".num");
      if (num || li.classList.contains("done")) { Usage.count(num ? "step.number" : "step.reopen"); return tickStep(li); }
      if (li.dataset.clip && Clip.play) {
        Usage.count("step.play");
        const [start, end] = li.dataset.clip.split(",").map(Number);
        return Clip.play({ start, end, key: li.dataset.step });
      }
      nudgeStep(li);
    };
  };
  bindSteps();

  const wake = $('[data-act="wake"]');
  if (wake) wake.onclick = () => {
    const on = !store.get("wake", true);
    store.set("wake", on);
    wake.classList.toggle("on", on);
    wake.querySelector("span").textContent = on ? "Screen stays on while cooking" : "Keep screen on while cooking";
    on ? WakeLock.on() : WakeLock.off();
  };
  if (store.get("wake", true) && (r.steps || []).length) WakeLock.on();
  detailCleanup.push(() => WakeLock.off());

  if (r.video_url) setupVideo();
}

// ------------------------------------------------------------------ steps: swipe right to cross off
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// Not in a shuffle session (there a sideways swipe is the next recipe) and not from the left edge
// (the iPhone's own swipe back). Returns: was the click that is coming in the end of a swipe?
function swipeSteps(list, tick) {
  const FAR = 80, EDGE = 24;
  let s = null, swiped = false;
  list.addEventListener("pointerdown", (e) => {
    swiped = false;
    const li = e.target.closest("li.step");
    if (!li || !e.isPrimary || e.button > 0 || state.shuffle || (e.pointerType === "touch" && e.clientX < EDGE)) return;
    s = { li, slide: $(".step-row", li), id: e.pointerId, x: e.clientX, y: e.clientY, dx: 0, on: false };
  });
  list.addEventListener("pointermove", (e) => {
    if (!s || e.pointerId !== s.id) return;
    if (e.pointerType === "mouse" && !e.buttons) { finish(false); return; } // released outside the list
    const dx = e.clientX - s.x, dy = Math.abs(e.clientY - s.y);
    if (!s.on) {
      if (dy > 10 && dy > Math.abs(dx)) { s = null; return; } // scrolling
      if (dx < 10 || dx < dy * 1.6) return;
      s.on = Swipe.horizontal = true;
      s.li.classList.add("moving");
      list.setPointerCapture(e.pointerId);
    }
    s.dx = Math.max(0, dx);
    const far = s.dx > FAR;
    if (far !== s.li.classList.contains("far")) { s.li.classList.toggle("far", far); if (far) navigator.vibrate?.(8); }
    s.slide.style.transform = `translateX(${far ? FAR + (s.dx - FAR) * 0.35 : s.dx}px)`;
  });
  const finish = (go) => {
    const p = s;
    s = null;
    if (!p?.on) return;
    swiped = true;
    Swipe.horizontal = false;
    p.li.classList.remove("moving", "far");
    p.slide.style.transform = "";
    if (go && p.dx > FAR) tick(p.li);
  };
  list.addEventListener("pointerup", (e) => { if (e.pointerId === s?.id) finish(true); });
  list.addEventListener("pointercancel", (e) => { if (e.pointerId === s?.id) finish(false); });
  return () => { const was = swiped; swiped = false; return was; };
}

// A tap on a step without a place in the video: show how to cross it off.
function nudgeStep(li) {
  if (state.shuffle) return toast("Tap the number to cross off a step");
  if (reducedMotion()) return toast("Swipe right to cross off a step");
  li.classList.remove("nudge");
  void li.offsetWidth;
  li.classList.add("nudge");
  $(".step-row", li).addEventListener("animationend", () => li.classList.remove("nudge"), { once: true });
}

// ------------------------------------------------------------------ video
const Clip = { play: null }; // plays one step's part of the open recipe's video (setupVideo)

function setupVideo() {
  const hero = $("#hero"), vid = $("#vid"), mute = $("#mute"), fill = $("#fill"), scrub = $("#scrub");
  const full = $("#full"), hint = $("#pullhint"), vtime = $("#vtime");

  // While rewinding the video is paused underneath, but still counts as playing.
  const sync = () => { if (!hero.classList.contains("rewinding")) hero.classList.toggle("playing", !vid.paused && !vid.ended); };
  const play = () => { hero.classList.add("started"); vid.play().catch(() => {}); };

  // ---- a step's part: tap a step and the video plays it, then pauses. Tapping the video goes on from there.
  let clip = null, arriving = 0;
  const markClip = () => $$("li.step").forEach((li) => li.classList.toggle("playing", !!clip && li.dataset.step === clip.key));
  const endClip = () => { if (clip) { clip = null; markClip(); } };
  const inView = () => LANDSCAPE.matches || hero.getBoundingClientRect().bottom >= hero.offsetHeight * 0.35;
  vid.addEventListener("loadedmetadata", () => { if (clip) vid.currentTime = clip.start; });
  Clip.play = (part) => {
    release(false);
    clip = part;
    markClip();
    if (vid.readyState >= 1) vid.currentTime = part.start; // else as soon as the length is known
    play(); // inside the tap, or iOS refuses
    if (LANDSCAPE.matches || window.scrollY <= 0) return;
    // the video is still off screen while the page scrolls up: don't pause it for that
    clearTimeout(arriving);
    arriving = setTimeout(() => { arriving = 0; if (!inView()) { endClip(); vid.pause(); } }, 1500);
    window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
  };
  detailCleanup.push(() => { Clip.play = null; clip = null; clearTimeout(arriving); Swipe.horizontal = false; });

  // No play button: tap the video (or its poster) to play / pause.
  let held = false; // the press that is ending was a hold, not a tap
  hero.addEventListener("click", (e) => {
    if (e.target.closest(".video-ui, .pull-hint")) return;
    if (held) { held = false; return; }
    endClip(); // from here on it is just the video
    if (vid.paused) { Usage.count("video.play"); play(); } else vid.pause();
  });
  vid.onplay = sync; vid.onpause = sync;
  vid.onended = () => { release(false); endClip(); vid.currentTime = 0; sync(); };
  vid.ontimeupdate = () => {
    if (clip && !vid.seeking && vid.currentTime >= clip.end) { endClip(); vid.pause(); }
    if (!vid.duration) return;
    fill.style.width = (vid.currentTime / vid.duration) * 100 + "%";
    if (vtime) vtime.textContent = clock(Math.max(0, vid.duration - vid.currentTime));
  };
  mute.onclick = (e) => { e.stopPropagation(); vid.muted = !vid.muted; mute.innerHTML = vid.muted ? I.soundOff : I.soundOn; };

  const seek = (clientX) => {
    const rect = scrub.getBoundingClientRect();
    const p = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    if (vid.duration) { vid.currentTime = p * vid.duration; fill.style.width = p * 100 + "%"; }
  };
  scrub.onpointerdown = (e) => { e.stopPropagation(); endClip(); scrub.setPointerCapture(e.pointerId); scrub.classList.add("active"); seek(e.clientX); };
  scrub.onpointermove = (e) => { if (scrub.classList.contains("active")) seek(e.clientX); };
  scrub.onpointerup = () => { scrub.classList.remove("active"); Usage.count("video.scrub", true); };
  scrub.onclick = (e) => e.stopPropagation();

  // ---- hold a side of the playing video, TikTok style: right 20% plays at 2x,
  // left 20% rewinds at 2x. Releasing goes back to normal; a finger that moves
  // (scroll, pull-down, swipe) cancels.
  const HOLD_MS = 300, SIDE = 0.2;
  let press = null;
  const rewind = (p) => {
    // iOS has no reliable negative playbackRate: seek backwards by the clock,
    // one seek at a time, so slow seeks drop frames instead of losing speed.
    const from = vid.currentTime, t0 = performance.now();
    const step = (now) => {
      const t = Math.max(0, from - Math.max(0, now - t0) / 500);
      if (!vid.seeking && Math.abs(vid.currentTime - t) > 0.03) vid.currentTime = t;
      p.raf = requestAnimationFrame(step);
    };
    p.raf = requestAnimationFrame(step);
  };
  // iPhone freezes for a moment when the speed changes. Jump ahead by what 2x
  // would have covered meanwhile, so it feels like a skip, not a stop. How long
  // the freeze takes is measured on every hold and used for the next one.
  const forward = (p) => {
    const stall = store.get("ffStall", 0.4), skip = stall >= 0.1 ? stall * 2 : 0;
    vid.playbackRate = 2;
    if (skip && vid.currentTime + skip < vid.duration - 0.5) vid.currentTime += skip;
    const from = vid.currentTime, t0 = performance.now();
    const next = (cb) => { if (vid.requestVideoFrameCallback) p.vfc = vid.requestVideoFrameCallback(cb); else p.raf = requestAnimationFrame(() => cb()); };
    const watch = (_, frame) => {
      // a picture past the jump target is on screen: playing again
      if ((frame ? frame.mediaTime : vid.currentTime) <= from + 0.05) return next(watch);
      store.set("ffStall", Math.min(0.8, (stall + (performance.now() - t0) / 1000) / 2));
    };
    next(watch);
  };
  const engage = () => {
    const p = press;
    if (!p || vid.paused || vid.ended || ScrollLock.on || Swipe.horizontal) return;
    endClip();
    p.on = held = Hold.active = true;
    Usage.count(p.dir > 0 ? "video.forward" : "video.rewind");
    p.muted = vid.muted; p.rate = vid.playbackRate;
    hero.classList.add("holding");
    if (p.dir > 0) forward(p);
    else { hero.classList.add("rewinding"); vid.muted = true; vid.pause(); rewind(p); }
    navigator.vibrate?.(10);
  };
  const release = (resume = true) => {
    const p = press;
    if (!p) return;
    press = null;
    clearTimeout(p.timer);
    if (!p.on) return;
    Hold.active = false;
    cancelAnimationFrame(p.raf);
    if (p.vfc) vid.cancelVideoFrameCallback(p.vfc);
    hero.classList.remove("holding", "rewinding");
    vid.playbackRate = p.rate;
    vid.muted = p.muted;
    if (p.dir < 0) { if (resume) play(); else sync(); }
  };
  hero.addEventListener("pointerdown", (e) => {
    if (press) { release(); return; } // a second finger ends it
    held = false;
    if (!e.isPrimary || e.button > 0 || vid.paused || e.target.closest(".video-ui, .pull-hint")) return;
    const rect = hero.getBoundingClientRect(), x = (e.clientX - rect.left) / rect.width;
    const dir = x >= 1 - SIDE ? 1 : x <= SIDE ? -1 : 0;
    if (dir) press = { id: e.pointerId, x: e.clientX, y: e.clientY, dir, on: false, timer: setTimeout(engage, HOLD_MS) };
  });
  const onPointerMove = (e) => {
    if (!press || e.pointerId !== press.id) return;
    // a resting thumb wobbles more once it is holding than before
    if (Math.hypot(e.clientX - press.x, e.clientY - press.y) > (press.on ? 30 : 10)) release();
  };
  const onPointerEnd = (e) => { if (press && e.pointerId === press.id) release(); };
  hero.addEventListener("touchmove", (e) => { if (Hold.active && e.cancelable) e.preventDefault(); }, { passive: false });
  hero.addEventListener("contextmenu", (e) => e.preventDefault());
  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", onPointerEnd);
  window.addEventListener("pointercancel", onPointerEnd);
  detailCleanup.push(() => {
    release(false);
    window.removeEventListener("pointermove", onPointerMove);
    window.removeEventListener("pointerup", onPointerEnd);
    window.removeEventListener("pointercancel", onPointerEnd);
  });

  // Pause when scrolled away; never auto-resume (the user decides).
  const io = new IntersectionObserver(([entry]) => {
    if (entry.intersectionRatio >= 0.35 || arriving) return;
    release(false);
    endClip();
    if (!vid.paused) vid.pause();
  }, { threshold: [0, 0.35, 1] });
  io.observe(hero);
  const onHide = () => { if (!document.hidden) return; release(false); if (!vid.paused) vid.pause(); };
  document.addEventListener("visibilitychange", onHide);
  detailCleanup.push(() => { io.disconnect(); document.removeEventListener("visibilitychange", onHide); vid.pause(); vid.removeAttribute("src"); vid.load(); });

  // ---- full screen: the video grows to fill the screen inside the page, the
  // recipe stays below it (title over the bottom), so you simply scroll on.
  // Everything animates the hero's height, also while pulling, so there is
  // never a switch between two kinds of animation.
  let base = hero.offsetHeight;
  const isTall = () => hero.classList.contains("tall");
  const animateTo = (px, then) => {
    hero.classList.remove("pulling");
    hero.style.height = hero.offsetHeight + "px";
    void hero.offsetHeight;
    hero.style.height = px + "px";
    let done = false;
    const fin = () => { if (!done) { done = true; then?.(); } };
    hero.addEventListener("transitionend", fin, { once: true });
    setTimeout(fin, 550);
  };
  const expand = () => {
    if (isTall()) return;
    if (window.scrollY > 0) window.scrollTo({ top: 0 });
    hero.classList.add("tall");
    animateTo(window.innerHeight);
    vid.muted = false; mute.innerHTML = I.soundOn;
    play();
    full.innerHTML = I.collapse;
    full.setAttribute("aria-label", "Exit full screen");
  };
  const collapse = () => {
    if (!isTall()) return;
    hero.classList.remove("tall");
    full.innerHTML = I.expand;
    full.setAttribute("aria-label", "Full screen");
    animateTo(base, () => { if (!isTall()) hero.style.height = ""; });
  };
  // Fold back silently once the full screen video has been scrolled away and
  // scrolling has come to rest (changing it mid-scroll makes iOS jump).
  let touching = false, idle = 0;
  const foldIfAway = () => {
    if (touching) { idle = setTimeout(foldIfAway, 250); return; }
    if (!isTall() || hero.getBoundingClientRect().bottom > 0) return;
    // Keep whatever is on screen exactly where it is: measure an element below
    // the video before and after, and scroll by the difference (works whether
    // or not the browser does its own scroll anchoring).
    const anchor = hero.nextElementSibling || hero.parentElement;
    const before = anchor.getBoundingClientRect().top;
    hero.style.transition = "none";
    hero.classList.remove("tall");
    hero.style.height = "";
    full.innerHTML = I.expand;
    full.setAttribute("aria-label", "Full screen");
    const shift = anchor.getBoundingClientRect().top - before;
    if (shift) window.scrollBy(0, shift);
    void hero.offsetHeight;
    hero.style.transition = "";
  };
  const onScroll = () => { clearTimeout(idle); if (isTall()) idle = setTimeout(foldIfAway, 300); };
  window.addEventListener("scroll", onScroll, { passive: true });
  const onResize = () => { if (isTall()) hero.style.height = window.innerHeight + "px"; else if (!hero.style.height) base = hero.offsetHeight; };
  window.addEventListener("resize", onResize);
  detailCleanup.push(() => { clearTimeout(idle); window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onResize); });
  full.onclick = (e) => { e.stopPropagation(); isTall() ? collapse() : expand(); };
  // Turned sideways the video has its own column: leave full screen.
  const onShape = () => {
    if (!LANDSCAPE.matches) return;
    hero.classList.remove("tall", "pulling");
    hero.style.height = "";
    full.innerHTML = I.expand;
    full.setAttribute("aria-label", "Full screen");
  };
  LANDSCAPE.addEventListener("change", onShape);
  detailCleanup.push(() => LANDSCAPE.removeEventListener("change", onShape));

  // Pull down at the very top: the video stretches with your finger; let go
  // far enough and it continues to full screen (or back when already full).
  const PULL = 90;
  let startY = null, pull = 0, startH = 0;
  const eased = (d) => PULL * 1.6 * (1 - Math.exp(-d / (PULL * 1.6)));
  const hideHint = () => { hint.style.opacity = 0; hint.classList.remove("ready"); delete hint.dataset.buzzed; };
  const onStart = (e) => {
    touching = true;
    startY = e.touches.length === 1 && !LANDSCAPE.matches && !ScrollLock.on && window.scrollY <= 0 && !e.target.closest(".scrub, .sheet, .dev-panel") ? e.touches[0].clientY : null;
    pull = 0;
  };
  const onMove = (e) => {
    if (startY == null || Swipe.horizontal || Hold.active) return;
    const dy = e.touches[0].clientY - startY;
    if (dy <= 0 || window.scrollY > 0) {
      if (pull) { pull = 0; hideHint(); animateTo(startH, () => { if (!isTall()) hero.style.height = ""; }); }
      return;
    }
    e.preventDefault();
    if (!pull) startH = hero.offsetHeight;
    pull = dy;
    const p = eased(dy);
    hero.classList.add("pulling");
    hero.style.height = startH + p + "px";
    hint.querySelector("span").textContent = isTall() ? "Release to shrink" : "Release for full screen";
    hint.style.opacity = Math.min(1, p / PULL);
    hint.classList.toggle("ready", p >= PULL * 0.95);
    if (p >= PULL * 0.95 && !hint.dataset.buzzed) { hint.dataset.buzzed = 1; navigator.vibrate?.(10); }
  };
  const onEnd = (e) => {
    if (!e.touches || e.touches.length === 0) touching = false;
    if (startY == null) return;
    const wasPulling = pull > 0;
    const go = eased(pull) >= PULL * 0.95;
    hideHint();
    startY = null; pull = 0;
    if (!wasPulling) return;
    if (go) { Usage.count("video.pull"); isTall() ? collapse() : expand(); }
    else animateTo(isTall() ? window.innerHeight : startH, () => { if (!isTall()) hero.style.height = ""; });
  };
  document.addEventListener("touchstart", onStart, { passive: true });
  document.addEventListener("touchmove", onMove, { passive: false });
  document.addEventListener("touchend", onEnd);
  document.addEventListener("touchcancel", onEnd);
  detailCleanup.push(() => {
    document.removeEventListener("touchstart", onStart);
    document.removeEventListener("touchmove", onMove);
    document.removeEventListener("touchend", onEnd);
    document.removeEventListener("touchcancel", onEnd);
  });
}

// ------------------------------------------------------------------ glass light
// Gently slides the specular highlight of visible .glass elements as they move
// over the screen (scrolling, chip row swiping): light seems to come from the
// top of the display. Kept subtle on purpose.
const GlassLight = (() => {
  let raf = 0;
  const run = () => {
    raf = 0;
    const vw = window.innerWidth, vh = window.innerHeight;
    const todo = [];
    for (const el of document.querySelectorAll(".glass")) {
      const r = el.getBoundingClientRect();
      if (!r.width || r.bottom < -20 || r.top > vh + 20) continue;
      todo.push([el, r]);
    }
    for (const [el, r] of todo) {
      const x = Math.min(1, Math.max(0, (r.left + r.width / 2) / vw));
      const y = Math.min(1, Math.max(0, (r.top + r.height / 2) / vh));
      el.style.setProperty("--gx", (12 + x * 26).toFixed(1) + "%");
      el.style.setProperty("--gy", (-16 + y * 14).toFixed(1) + "%");
    }
  };
  const update = () => { if (!raf) raf = requestAnimationFrame(run); };
  document.addEventListener("scroll", update, { passive: true, capture: true });
  window.addEventListener("resize", update);
  // Only when .glass elements come or go (a page, a sheet, a button drawn again): text that
  // changes on its own (the video's time, the timer dock's clocks) moves nothing.
  const glassy = (n) => n.nodeType === 1 && (n.classList.contains("glass") || !!n.querySelector(".glass"));
  new MutationObserver((list) => {
    if (list.some((m) => [...m.addedNodes].some(glassy) || [...m.removedNodes].some(glassy))) update();
  }).observe(document.body, { childList: true, subtree: true });
  return { update };
})();

// ------------------------------------------------------------------ timers
const Timers = {
  list: store.get("timers", []).filter((t) => t.end > Date.now() - 10 * 60_000),
  tick: null,
  start(seconds, label, r) {
    const mode = store.get("timerMode", "clock");
    const t = { id: Date.now(), end: Date.now() + seconds * 1000, label, seconds, recipe: r?.id };
    this.list.push(t);
    this.save();
    this.render();
    if (mode === "clock") {
      const name = store.get("timerShortcut", "Recipe Timer");
      const url = `shortcuts://run-shortcut?name=${encodeURIComponent(name)}&input=text&text=${encodeURIComponent(String(seconds))}`;
      location.href = url;
    } else {
      toast(`Timer set: ${secondsLabel(seconds)}`);
    }
  },
  save() { store.set("timers", this.list); },
  remove(id) { this.list = this.list.filter((t) => t.id !== id); this.save(); this.render(); },
  render() {
    let dock = $("#dock");
    if (!this.list.length) { dock?.remove(); clearInterval(this.tick); this.tick = null; return; }
    if (!dock) { dock = document.createElement("div"); dock.id = "dock"; dock.className = "timer-dock"; document.body.appendChild(dock); }
    const now = Date.now();
    const ids = this.list.map((t) => t.id).join();
    if (dock.dataset.ids === ids) { // same timers: only move the clocks, so a tap is never lost
      this.list.forEach((t) => {
        const pill = $(`[data-tid="${t.id}"]`, dock), left = (t.end - now) / 1000;
        pill.classList.toggle("done", left <= 0);
        $("span", pill).textContent = left <= 0 ? "Done" : clock(left);
        $("circle + circle", pill).setAttribute("stroke-dasharray", `${(94.2 * Math.max(0, Math.min(1, left / t.seconds))).toFixed(1)} 94.2`);
      });
      return;
    }
    dock.dataset.ids = ids;
    dock.innerHTML = this.list.map((t) => {
      const left = (t.end - now) / 1000;
      const p = Math.max(0, Math.min(1, left / t.seconds));
      const ring = `<svg class="ring" viewBox="0 0 36 36"><circle cx="18" cy="18" r="15" fill="none" stroke="rgba(255,255,255,.18)" stroke-width="4"/>
        <circle cx="18" cy="18" r="15" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linecap="round"
        stroke-dasharray="${(94.2 * p).toFixed(1)} 94.2" transform="rotate(-90 18 18)"/></svg>`;
      return `<button data-use="?timer.remove" class="dock-pill glass dense press ${left <= 0 ? "done" : ""}" data-tid="${t.id}">${ring}<span>${left <= 0 ? "Done" : clock(left)}</span><small>${esc(t.label || "")}</small></button>`;
    }).join("");
    $$("[data-tid]", dock).forEach((b) => b.onclick = () => {
      const t = this.list.find((x) => x.id === Number(b.dataset.tid));
      if (t && t.end > Date.now() && !confirmTimerStop()) return;
      Usage.count("timer.remove");
      this.remove(Number(b.dataset.tid));
    });
    if (!this.tick) this.tick = setInterval(() => this.render(), 1000);
  },
};
function confirmTimerStop() { return window.confirm("Remove this timer from the list? (The Clock timer keeps running.)"); }

const WakeLock = {
  lock: null,
  async on() {
    try { if ("wakeLock" in navigator && !this.lock) { const lock = this.lock = await navigator.wakeLock.request("screen"); lock.addEventListener("release", () => { if (this.lock === lock) this.lock = null; }); } }
    catch { /* not allowed right now */ }
  },
  off() { this.lock?.release().catch(() => {}); this.lock = null; },
};
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && route().name === "detail" && store.get("wake", true)) WakeLock.on();
});

// ------------------------------------------------------------------ sheets
function openSheet(html, onMount) {
  const root = $("#sheet-root");
  root.innerHTML = `<div data-use="sheet.outside" class="sheet-backdrop"></div><div class="sheet glass dense" role="dialog"><div class="grabber"></div>${html}</div>`;
  const bd = $(".sheet-backdrop", root), sh = $(".sheet", root);
  ScrollLock.lock();
  requestAnimationFrame(() => { bd.classList.add("open"); sh.classList.add("open"); });
  const close = () => {
    ScrollLock.unlock();
    bd.classList.remove("open"); sh.classList.remove("open");
    setTimeout(() => { if (root.contains(sh)) root.innerHTML = ""; }, 380);
  };
  bd.onclick = close;
  // drag down to dismiss
  let y0 = null;
  sh.addEventListener("touchstart", (e) => { if (sh.scrollTop <= 0) y0 = e.touches[0].clientY; }, { passive: true });
  sh.addEventListener("touchmove", (e) => { if (y0 == null) return; const dy = e.touches[0].clientY - y0; if (dy > 0) { sh.style.transition = "none"; sh.style.transform = `translateY(${dy}px)`; } }, { passive: true });
  sh.addEventListener("touchend", (e) => {
    if (y0 == null) return; const dy = e.changedTouches[0].clientY - y0; y0 = null;
    sh.style.transition = ""; sh.style.transform = "";
    if (dy > 110) { Usage.count("sheet.drag"); close(); }
  });
  onMount?.(sh, close);
  return close;
}

function openAddSheet() {
  openSheet(`<h3>Add Recipe</h3>
    <p class="hint">Paste a link to a TikTok, Instagram post or recipe website. Tip: the Save Recipe shortcut in the share sheet does this in one tap.</p>
    <textarea class="field" id="add-url" rows="2" placeholder="https://…" autocapitalize="off" autocorrect="off" spellcheck="false"></textarea>
    <div class="actions">
      <button data-use="add.paste" class="btn plain press" id="add-paste">${I.paste}Paste</button>
      <label data-use="?add.file" class="btn plain press">${I.photo}Photo/PDF<input type="file" id="add-file" accept="image/*,application/pdf" hidden></label>
    </div>
    <div class="actions"><button data-use="?add.link" class="btn primary press" id="add-go">Save Recipe</button></div>`,
  (sh, close) => {
    const field = $("#add-url", sh);
    setTimeout(() => field.focus(), 350);
    $("#add-paste", sh).onclick = async () => {
      try { field.value = (await navigator.clipboard.readText()).trim(); } catch { toast("Long-press the field to paste"); }
    };
    const submit = async (body, use) => {
      const go = $("#add-go", sh); go.disabled = true; go.textContent = "Saving…";
      try {
        const res = await api("", { method: "POST", body });
        Usage.count(use);
        close();
        toast(res.created ? "Saving recipe…" : "Already in your recipes");
        await loadList();
        if (route().name === "library") renderLibrary(false); else location.hash = "#/";
      } catch (err) { toast(err.message); go.disabled = false; go.textContent = "Save Recipe"; }
    };
    $("#add-go", sh).onclick = () => {
      const v = field.value.trim();
      if (!v) return toast("Paste a link first");
      if (/^https?:\/\//i.test(v)) submit({ url: v }, "add.link"); else submit({ text: v }, "add.text");
    };
    $("#add-file", sh).onchange = (e) => {
      const f = e.target.files[0]; if (!f) return;
      const fd = new FormData(); fd.append("file", f, f.name); submit(fd, "add.file");
    };
  });
}

async function fetchPdf(r) {
  const servings = r.servings ? "?servings=" + store.get("servings." + r.id, r.servings) : "";
  const token = await Auth.access();
  const query = new URLSearchParams(servings.slice(1));
  if (unitsMode(r) === "original") query.set("units", "original");
  const res = await fetch(`/api/recipes/${r.id}/pdf?${query}`, { headers: { Authorization: "Bearer " + token } });
  if (!res.ok) throw new Error("Couldn't make the PDF (" + res.status + ")");
  const name = (r.title || "").replace(/[^\p{L}\p{N} ()'&,.-]+/gu, " ").trim().slice(0, 60) || "Recipe";
  return new File([await res.blob()], name + ".pdf", { type: "application/pdf" });
}

// The iPhone share menu with the file; without it (desktop browsers) the file is downloaded.
function sharePdf(file, r) {
  if (!file) return;
  if (navigator.canShare?.({ files: [file] })) {
    navigator.share({ files: [file], title: r.title }).catch((err) => { if (err.name !== "AbortError") toast(err.message); });
    return;
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = file.name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}

function openMoreSheet(r) {
  const url = (r.source || {}).url_canonical || (r.source || {}).url;
  let pdfFile = null;
  openSheet(`<div class="menu">
      ${url ? `<button data-use="menu.original" data-m="open">${I.link}Open original</button>` : ""}
      ${r.status === "ready" ? `<button data-use="menu.pdf" data-m="pdf" disabled>${I.doc}<span>Preparing PDF…</span></button>` : ""}
      ${navigator.share ? `<button data-use="menu.share" data-m="share">${I.share}Share link</button>` : ""}
      ${r.status === "ready" ? `<button data-use="menu.edit" data-m="edit">${I.pen}Edit recipe</button>
      <button data-use="menu.copy" data-m="copy">${I.copy}Copy from another recipe</button>
      <button data-use="?menu.photo" data-m="photo">${I.camera}Add photo</button>` : ""}
      ${r.status === "ready" && r.restore ? `<button data-use="?menu.restore" data-m="restore">${I.undo}${r.restore === "original" ? "Restore original recipe" : "Restore my version"}</button>` : ""}
      <button data-use="menu.uncheck" data-m="reset">${I.check}Uncheck ingredients and steps</button>
      <button data-use="?menu.again" data-m="retry">${I.retry}Read recipe again</button>
      ${state.admin ? `<button data-use="menu.developer" data-m="dev">${I.code}${Dev.el ? "Hide developer view" : "Developer"}</button>` : ""}
      <button data-use="?menu.delete" data-m="delete" class="danger">${I.trash}Delete recipe</button>
    </div>`,
  (sh, close) => {
    // iOS only opens the share menu straight from a tap, so the file is made while this menu opens.
    const pdfButton = $('[data-m="pdf"]', sh);
    if (pdfButton) fetchPdf(r).then((file) => {
      pdfFile = file;
      pdfButton.disabled = false;
      $("span", pdfButton).textContent = "Share as PDF";
    }).catch((err) => { $("span", pdfButton).textContent = "PDF not available"; toast(err.message); });
    $$("[data-m]", sh).forEach((b) => b.onclick = async () => {
      const m = b.dataset.m; close();
      if (m === "pdf") sharePdf(pdfFile, r);
      if (m === "open") window.open(url, "_blank");
      if (m === "share") navigator.share({ title: r.title, url }).catch(() => {});
      if (m === "reset") { resetTicks(); renderDetail(r.id); }
      if (m === "photo") pickPhoto(r, "menu.photo");
      if (m === "edit") editRecipe(r);
      if (m === "copy") editRecipe(r, { copy: true });
      if (m === "restore") restoreRecipe(r);
      if (m === "retry") retry(r, "menu.again");
      if (m === "dev") Dev.toggle(r);
      if (m === "delete") removeRecipe(r, "menu.delete");
    });
  });
}

async function retry(r, use) {
  if (r.restore === "original" && !window.confirm("You changed this recipe. Reading it again replaces your changes. Your version is kept, so you can put it back from the ••• menu. Your tips stay.")) return;
  Usage.count(use);
  try { await api("/" + r.id + "/retry", { method: "POST" }); } catch (err) { return toast(err.message); }
  toast("Reading recipe again…");
  renderDetail(r.id);
}

// ------------------------------------------------------------------ editing (edit.js)
let editor = null;
function getEditor() {
  return editor ||= window.RecipeEditor({
    count: Usage.count, $, $$, esc, I, api, toast, openSheet, store, secondsLabel, unitLabel, scaleOriginal,
    itemHTML: (it) => ingredientHTML(it),
    recipes: () => state.recipes || [],
    openEditor: (recipe) => editRecipe(recipe),
    onClose: (recipe) => renderDetail(recipe.id),
    onSaved: (saved) => {
      store.set("servings." + saved.id, saved.servings); // the amounts are now for this many
      loadList().catch(() => {});
      renderDetail(saved.id, { data: saved });
    },
  });
}
async function editRecipe(r, opts) {
  let fresh;
  try { fresh = await api("/" + r.id); } catch (err) { return toast(err.message); }
  if (route().id !== r.id) return;
  if (!state.recipes) await loadList().catch(() => {});
  cleanupDetail(); // video, swipes and wake lock belong to the recipe page
  $("#sheet-root").innerHTML = "";
  ScrollLock.unlock();
  getEditor().open(fresh, $("#app"), opts);
}

function openTipsSheet(r) {
  openSheet(`<h3>My Tips</h3><p class="hint">Yours only: reading the recipe again keeps them.</p>
    <textarea class="field" rows="5" id="tips" placeholder="What to remember next time">${esc(r.my_notes || "")}</textarea>
    <div class="actions"><button data-use="recipe.tips-save" class="btn primary press" id="tips-save">Save</button></div>`,
  (sh, close) => {
    $("#tips-save", sh).onclick = async () => {
      try {
        const saved = await api("/" + r.id, { method: "PATCH", body: { my_notes: $("#tips", sh).value } });
        close();
        r.my_notes = saved.my_notes;
        r.updated = saved.updated;
        const box = $('[data-act="tips"]')?.closest(".notes-box");
        if (box) { box.outerHTML = myTipsHTML(r); $('[data-act="tips"]').onclick = () => openTipsSheet(r); }
      } catch (err) { toast(err.message); }
    };
  });
}

async function restoreRecipe(r) {
  const text = r.restore === "original" ? "Put back the original recipe? Your version is kept." : "Put your own version back? The new one is kept.";
  if (!window.confirm(text)) return;
  Usage.count("menu.restore");
  try {
    const saved = await api("/" + r.id + "/restore", { method: "POST", body: { which: r.restore } });
    store.set("servings." + r.id, saved.servings);
    loadList().catch(() => {});
    renderDetail(r.id, { data: saved });
    toast("Restored");
  } catch (err) { toast(err.message); }
}

async function removeRecipe(r, use) {
  if (!window.confirm(`Delete “${r.title || "this recipe"}”?`)) return;
  Usage.count(use);
  try { await api("/" + r.id, { method: "DELETE" }); } catch (err) { return toast(err.message); }
  state.recipes = (state.recipes || []).filter((x) => x.id !== r.id);
  if (state.shuffle) return leaveDeleted(r.id);
  location.hash = "#/";
}

// what a setting counts as (usage.py)
const SETTING_USE = {
  ai_task_entity: "settings.ai-task", language: "settings.language", stt_entity: "settings.speech",
  todo_entity: "settings.todo", notify_service: "settings.notify",
};

async function openSettingsSheet() {
  let info = {}, staples = null;
  try { [info, { staples }] = await Promise.all([api("/settings"), api("/staples")]); } catch (err) { toast(err.message); }
  const mode = store.get("timerMode", "clock");
  const shortcut = store.get("timerShortcut", "Recipe Timer");
  const opts = info.options || {}, choices = info.choices || {};
  const select = (key, label, emptyLabel) => {
    const list = [...(choices[key] || [])];
    if (opts[key] && !list.some((c) => c.id === opts[key])) list.push({ id: opts[key], name: opts[key] });
    return `<label class="opt"><span>${label}</span><select data-use="${SETTING_USE[key]}" class="field" data-opt="${key}">
      ${emptyLabel ? `<option value="">${emptyLabel}</option>` : ""}
      ${list.map((c) => `<option value="${esc(c.id)}" ${c.id === opts[key] ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
    </select></label>`;
  };
  openSheet(`<h3>Recipes</h3>
    <div class="sub-h">Timers</div>
    <div class="menu">
      <button data-use="settings.timer-mode" data-mode="clock">${mode === "clock" ? I.check : '<svg viewBox="0 0 24 24"></svg>'}Start in the Clock app (via Shortcuts)</button>
      <button data-use="settings.timer-mode" data-mode="app">${mode === "app" ? I.check : '<svg viewBox="0 0 24 24"></svg>'}Only show in this app</button>
    </div>
    <input data-use="settings.timer-name" class="field" id="sc-name" value="${esc(shortcut)}" placeholder="Shortcut name" style="margin-top:8px">
    ${info.is_admin && info.options ? `<div class="sub-h">Reading recipes</div>
      ${select("ai_task_entity", "AI Task", "Automatic")}
      ${select("language", "Recipe language")}
      <label class="opt row"><span>Listen to videos<small>Speech-to-text: completes the recipe and links steps to the video</small></span>
        <button data-use="settings.listen" class="switch" role="switch" data-opt-toggle="transcribe" aria-checked="${!!opts.transcribe}" aria-label="Listen to videos"></button></label>
      ${select("stt_entity", "Speech-to-text", "Automatic")}
      <div class="sub-h">Shopping and notifications</div>
      ${select("todo_entity", "To-do list for shopping", "Automatic")}
      ${select("notify_service", "Notify when a recipe is saved", "No notification")}` : ""}
    ${info.is_admin ? `<div class="sub-h">Instagram</div>
      <p class="hint" style="text-align:left">Instagram blocks some downloads without a login. Paste the <b>sessionid</b> cookie (or a cookies.txt export) of an Instagram account here. A second account is safest. ${info.instagram_cookies ? "<b>Cookies are set.</b>" : ""}</p>
      <textarea class="field" id="ig" rows="2" placeholder="${info.instagram_cookies ? "Paste new cookies to replace, or leave empty and save to remove" : "sessionid=…"}"></textarea>
      <div class="actions"><button data-use="settings.instagram" class="btn plain press" id="ig-save">Save cookies</button></div>` : ""}
    ${staples ? `<div class="sub-h">Pantry staples</div>
      <p class="hint" style="text-align:left">Not selected when you add a recipe to the shopping list. One per line, matched on the whole name: “pepper” does not match “bell pepper”.</p>
      <textarea class="field" id="staples" rows="6" autocapitalize="off" spellcheck="false">${esc(staples.join("\n"))}</textarea>
      <div class="actions"><button data-use="?settings.staples-reset" class="btn plain press" id="staples-reset">Starting list</button>
      <button data-use="settings.staples" class="btn plain press" id="staples-save">Save staples</button></div>` : ""}
    <div class="sub-h">About</div>
    <div class="kv"><span>Recipes</span><span>${info.count ?? "–"}</span></div>
    ${info.errors ? `<div class="kv"><span>Couldn't read</span><span>${info.errors}</span></div>` : ""}
    <div class="kv"><span>Version</span><span>${esc(info.version || "")}</span></div>
    <div class="kv"><span>yt-dlp</span><span>${esc(info.yt_dlp || "not installed")}</span></div>
    ${info.webhook_path ? `<div class="kv"><span>Share webhook</span><span>${esc(location.origin + info.webhook_path)}</span></div>
      <div class="actions"><button data-use="settings.webhook" class="btn plain press" id="copy-hook">Copy webhook URL</button></div>` : ""}
    ${info.is_admin ? `<div class="actions"><button data-use="settings.usage" class="btn plain press" id="usage">What gets used</button></div>` : ""}
    <div class="actions"><button data-use="settings.sign-out" class="btn plain press" id="logout">Sign out</button></div>`,
  (sh) => {
    $$("[data-mode]", sh).forEach((b) => b.onclick = () => { store.set("timerMode", b.dataset.mode); openSettingsSheet(); });
    $("#sc-name", sh).onchange = (e) => store.set("timerShortcut", e.target.value.trim() || "Recipe Timer");
    const saveOption = async (key, value, undo) => {
      try { await api("/settings", { method: "POST", body: { options: { [key]: value } } }); toast("Saved"); }
      catch (err) { undo(); toast(err.message, 4000); }
    };
    $$("[data-opt]", sh).forEach((el) => {
      let last = el.value;
      el.onchange = () => { const prev = last; last = el.value; saveOption(el.dataset.opt, el.value, () => { el.value = last = prev; }); };
    });
    $$("[data-opt-toggle]", sh).forEach((el) => el.onclick = () => {
      const on = el.getAttribute("aria-checked") !== "true";
      el.setAttribute("aria-checked", on);
      saveOption(el.dataset.optToggle, on, () => el.setAttribute("aria-checked", !on));
    });
    $("#ig-save", sh)?.addEventListener("click", async () => {
      try { const res = await api("/settings", { method: "POST", body: { instagram_cookies: $("#ig", sh).value } }); toast(res.instagram_cookies ? "Cookies saved" : "Cookies removed"); }
      catch (err) { toast(err.message, 4000); }
    });
    const saveStaples = async (list, done) => {
      try {
        const res = await api("/staples", { method: "POST", body: { staples: list } });
        $("#staples", sh).value = res.staples.join("\n");
        toast(done);
        await loadList(); // the "Check this" flags depend on the list
        if (route().name === "library") renderLibrary(false);
      } catch (err) { toast(err.message); }
    };
    $("#staples-save", sh)?.addEventListener("click", () => saveStaples($("#staples", sh).value.split(/[\n,]/), "Staples saved"));
    $("#staples-reset", sh)?.addEventListener("click", () => {
      if (!window.confirm("Replace your list with the starting list?")) return;
      Usage.count("settings.staples-reset");
      saveStaples(null, "Starting list is back");
    });
    $("#copy-hook", sh)?.addEventListener("click", () => navigator.clipboard.writeText(location.origin + info.webhook_path).then(() => toast("Copied")));
    $("#usage", sh)?.addEventListener("click", openUsageSheet);
    $("#logout", sh).onclick = () => { Auth.save(null); location.reload(); };
  });
}

// ------------------------------------------------------------------ what gets used (usage.py)
// For admins, from Settings: which functions are used, to see what can go. It only shows numbers;
// nothing is hidden or removed by itself.
async function openUsageSheet() {
  await Promise.race([Usage.send(), new Promise((ok) => setTimeout(ok, 1500))]); // what was just done counts too
  let data;
  try { data = await api("/usage"); } catch (err) { return toast(err.message); }
  const PERIODS = [["7", "7 days"], ["30", "30 days"], ["all", "All"]];
  const date = (d) => new Date(d + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  let period = "30";
  const total = (f) => f.counts[period][0] + f.counts[period][1];
  const row = (f, where) => {
    const [phone, wide] = f.counts[period], n = phone + wide;
    const sub = [
      where, f.last ? `last ${agoText(f.last)}` : "", n ? [phone && `${phone} phone`, wide && `${wide} wide`].filter(Boolean).join(" + ") : "",
      f.since > data.since ? `counted since ${date(f.since)}` : "",
    ].filter(Boolean).join(" · ");
    return `<div class="use-row" data-id="${f.id}"><span>${esc(f.label)}${sub ? `<small>${esc(sub)}</small>` : ""}</span><b>${n || ""}</b></div>`;
  };
  // screens in the order of the app, the functions in them most used first
  const perScreen = (test, title) => {
    const html = data.groups.map((g) => [g.name, g.functions.filter(test).sort((a, b) => total(b) - total(a))])
      .filter(([, list]) => list.length).map(([name, list]) => `<div class="sub-h">${esc(name)}</div>${list.map((f) => row(f)).join("")}`).join("");
    return html ? `<h4>${title}</h4>${html}` : "";
  };
  const draw = (sh) => {
    const all = data.groups.flatMap((g) => g.functions.map((f) => [f, g.name])), used = all.filter(([f]) => total(f));
    $$("[data-period]", sh).forEach((b) => { const on = b.dataset.period === period; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    $("#use-list", sh).innerHTML = `<p class="hint" id="use-count">${used.length} of ${all.length} functions used${period === "all" ? "" : ` in the last ${period} days`}. Counting since ${date(data.since)}.</p>
      ${used.length ? `<h4>Most used</h4>${used.sort(([a], [b]) => total(b) - total(a)).slice(0, 10).map(([f, name]) => row(f, name)).join("")}` : ""}
      ${perScreen(total, "By screen")}
      ${perScreen((f) => f.last && !total(f), `Not in the last ${period} days`)}
      <div id="use-never">${perScreen((f) => !f.last, "Never used")}</div>`;
  };
  openSheet(`<h3>What Gets Used</h3>
    <div class="use-period"><div class="seg" role="group" aria-label="Period">${PERIODS.map(([id, label]) => `<button data-use="-" data-period="${id}">${label}</button>`).join("")}</div></div>
    <div id="use-list" class="use-list"></div>
    <p class="hint">All devices and people together. “Wide” is the landscape layout. Some functions only show up when they are needed, so never used can also mean never needed.</p>`,
  (sh) => {
    draw(sh);
    $$("[data-period]", sh).forEach((b) => b.onclick = () => { period = b.dataset.period; draw(sh); });
  });
}

// ------------------------------------------------------------------ developer view
// What the pipeline saw and did for a recipe, plus "re-run AI only" experiments.
// A sidebar next to the recipe on wide screens, full screen on the phone.
const Dev = {
  el: null,
  recipe: null,
  wide: () => window.matchMedia("(min-width: 1000px)").matches,
  toggle(r) {
    if (this.el) { store.set("dev", false); this.close(); }
    else { store.set("dev", true); this.open(r); }
  },
  open(r) {
    this.recipe = r;
    if (!this.el) {
      this.el = document.createElement("aside");
      this.el.className = "dev-panel";
      document.body.appendChild(this.el);
      document.body.classList.add("dev-open");
      if (!this.wide()) ScrollLock.lock();
    }
    this.load();
  },
  close() {
    if (!this.el) return;
    this.el.remove();
    this.el = null;
    document.body.classList.remove("dev-open");
    ScrollLock.unlock();
  },
  // A text of the debug record. `path` names it in the record ("ai.prompt"): the server cuts long
  // texts, and opening the block loads it in full (bindFull). A list is shown as its joined blocks.
  block(title, text, open = false, path = null) {
    if (text == null || text === "" || (Array.isArray(text) && !text.length)) return "";
    const full = path ? this.fullLength(path, text) : 0;
    text = Array.isArray(text) ? text.join("\n\n") : String(text);
    return `<details ${open ? "open" : ""}${full ? ` data-full="${esc(path)}"` : ""}><summary data-use="dev.text">${title}<small>${(full || text.length).toLocaleString("en")} chars</small></summary><pre>${esc(text)}${full ? "\n…" : ""}</pre></details>`;
  },
  // The full length of a text the server cut, 0 when it came whole.
  fullLength(path, value) {
    const cut = this.cut || {};
    if (!Array.isArray(value)) return cut[path] || 0;
    if (!value.some((_, i) => cut[path + "." + i])) return 0;
    return value.reduce((n, v, i) => n + (cut[path + "." + i] || String(v).length), 0) + 2 * (value.length - 1);
  },
  async fullText(r, path) {
    const { value } = await api("/" + r.id + "/debug?field=" + encodeURIComponent(path));
    return value == null ? "" : Array.isArray(value) ? value.join("\n\n") : String(value);
  },
  bindFull(el, r) {
    el.querySelectorAll("details[data-full]").forEach((det) => det.addEventListener("toggle", async () => {
      const path = det.dataset.full;
      if (!det.open || !path) return;
      delete det.dataset.full;
      try { $("pre", det).textContent = await this.fullText(r, path); }
      catch (err) { det.dataset.full = path; toast(err.message, 4000); }
    }));
  },
  async load() {
    const r = this.recipe, el = this.el;
    const head = `<div class="dev-head"><h3>Developer</h3><button data-use="dev.close" class="icon-btn glass press" data-dev="close" aria-label="Close developer view">${I.close}</button></div>`;
    const bindClose = () => { $('[data-dev="close"]', el).onclick = () => { store.set("dev", false); this.close(); }; };
    if (!el.firstChild) { el.innerHTML = head + `<p class="hint">Loading…</p>`; bindClose(); }
    let res;
    try { res = await api("/" + r.id + "/debug"); }
    catch (err) { if (this.el === el) { el.innerHTML = head + `<p class="hint">${esc(err.message)}</p>`; bindClose(); } return; }
    if (this.el !== el || this.recipe !== r) return;
    const d = res.debug || {}, ai = d.ai || {};
    this.cut = res.cut || {};
    let fullPrompt = this.cut["ai.prompt"] ? null : (ai.prompt || ""); // a cut prompt loads when its editor opens
    const kv = (k, v) => (v == null || v === "" ? "" : `<div class="kv"><span>${k}</span><span>${esc(v)}</span></div>`);
    const steps = [["download", "Download video"], ["transcribe", "Speech-to-text"], ["web", "Fetch web page"], ["collect", "All material"], ["ai", "AI"]];
    const timings = steps.filter(([k]) => d.timings && d.timings[k] != null).map(([k, label]) => kv(label, d.timings[k].toFixed(1) + " s")).join("");
    const errors = [...(d.errors || []), ...(d.error && !(d.errors || []).some((e) => e.includes(d.error)) ? [d.error] : [])];
    el.innerHTML = head + `
      ${kv("Status", r.status)}${kv("Platform", d.platform || (r.source || {}).platform)}${kv("Chosen link", d.url || (r.source || {}).url)}
      ${kv("AI Task", ai.entity)}${kv("Processed", d.finished ? new Date(d.finished).toLocaleString() : "")}${kv("Media folder", res.folder)}
      ${!res.available ? `<p class="hint" style="margin-top:18px">No debug data for this recipe yet. It is recorded the next time the recipe is read.</p>
        <div class="actions"><button data-use="?dev.again" class="btn plain press" data-dev="retry">${I.retry}Read recipe again</button></div>` : `
      ${timings ? `<div class="sub-h">Timings</div>${timings}` : ""}
      ${(d.notes || []).length ? `<div class="sub-h">Pipeline notes</div>${d.notes.map((n) => `<div class="dev-note">${esc(n)}</div>`).join("")}` : ""}
      ${errors.length ? `<div class="sub-h">Errors</div>${errors.map((n) => `<div class="dev-note err">${esc(n)}</div>`).join("")}` : ""}
      <div class="sub-h">Material</div>
      ${this.block("Shared input", d.shared, false, "shared")}${this.block("Saved note / text", d.input_text, false, "input_text")}
      ${this.block("Caption", d.caption, false, "caption")}${this.block("Transcript", d.transcript, false, "transcript")}
      ${this.block("Web page", d.web_text, false, "web_text")}${this.block("Page text next to the JSON-LD", d.page_text, false, "page_text")}
      ${(d.attachments || []).length ? kv("Attachments", d.attachments.join(", ")) : ""}
      <div class="sub-h">AI</div>
      ${this.block("Prompt sent", ai.prompt, false, "ai.prompt")}${this.block("Raw output", ai.output, false, "ai.output")}${this.block("First output (not valid JSON)", ai.unparseable_output, false, "ai.unparseable_output")}
      <div class="sub-h">Experiment</div>
      <p class="hint" style="text-align:left">Runs only the AI step again on the material above. Nothing is saved until you confirm.</p>
      <textarea class="field" id="dev-instr" rows="2" placeholder="Extra instruction (optional)"></textarea>
      <details class="dev-edit" id="dev-edit"><summary data-use="dev.prompt">Edit the full prompt</summary><textarea class="field mono" id="dev-prompt" rows="14" spellcheck="false"${fullPrompt === null ? " disabled placeholder=\"Loading…\"" : ""}>${esc(fullPrompt ?? "")}</textarea></details>
      <div class="actions"><button data-use="dev.run" class="btn primary press" id="dev-run">Re-run AI only</button></div>
      <div id="dev-result"></div>`}`;
    bindClose();
    this.bindFull(el, r);
    const editor = $("#dev-edit", el);
    if (editor && fullPrompt === null) editor.addEventListener("toggle", async () => {
      if (!editor.open || fullPrompt !== null) return;
      const area = $("#dev-prompt", el);
      try { fullPrompt = await this.fullText(r, "ai.prompt"); area.value = fullPrompt; area.disabled = false; }
      catch (err) { toast(err.message, 4000); }
    });
    $('[data-dev="retry"]', el)?.addEventListener("click", () => retry(r, "dev.again"));
    const run = $("#dev-run", el);
    if (run) run.onclick = async () => {
      const instruction = $("#dev-instr", el).value.trim();
      let prompt = $("#dev-prompt", el).value;
      const edited = fullPrompt !== null && prompt.trim() !== fullPrompt.trim();
      if (edited && instruction) prompt += "\n\nEXTRA INSTRUCTION:\n" + instruction;
      run.disabled = true; run.textContent = "Asking the AI…";
      const out = $("#dev-result", el);
      try {
        const result = await api("/" + r.id + "/debug/rerun", { method: "POST", body: edited ? { prompt } : { instruction } });
        if (out.isConnected) this.showResult(out, result);
      } catch (err) { if (out.isConnected) out.innerHTML = `<div class="dev-note err">${esc(err.message)}</div>`; }
      run.disabled = false; run.textContent = "Re-run AI only";
    };
  },
  // The parts of a recipe that the AI writes, as [label, html] rows.
  rows(x) {
    const time = [["Prep", x.prep_min], ["Cook", x.cook_min], ["Total", x.total_min]].filter(([, v]) => v).map(([k, v]) => `${k} ${minutesLabel(v)}`).join(" · ");
    return [
      ["Title", esc(x.title || "")],
      ["Description", esc(x.description || "")],
      ["Time", esc(time + (x.estimated ? " (estimated)" : ""))],
      ["Servings", esc([x.servings, x.servings_text].filter(Boolean).join(" · "))],
      ["Tags", esc((x.tags || []).map(tagLabel).join(", "))],
      ["Ingredients", (x.ingredient_groups || []).map((g) => (g.name ? `<b>${esc(g.name)}</b>` : "") +
        g.items.map((it) => `<div>${esc(ingredientText(it, 1))}${it.original ? ` <small>(${esc(it.original)})</small>` : ""}</div>`).join("")).join("")],
      ["Steps", stepBlocks(x).map((b, i) => b.map((st, j) => `<div>${i + 1}${b.length > 1 ? "ABCDEFGH"[j % 8] : ""}. ${st.label ? `<b>${esc(st.label)}</b> ` : ""}${esc(st.text)}${(st.timers || []).map((t) => ` <small>[${esc(secondsLabel(t.seconds))}]</small>`).join("")}${st.tip ? ` <small>Tip: ${esc(st.tip)}</small>` : ""}</div>`).join("")).join("")],
      ["Get ready", (x.prep || []).map((p) => `<div>${esc(p.text)}</div>`).join("")],
      ["Tips", esc(x.source_notes || "")],
    ];
  },
  showResult(out, result) {
    const r = this.recipe;
    const raw = this.block("Raw output of this run", result.output);
    const secs = Number(result.seconds || 0).toFixed(1);
    if (!result.fields) {
      out.innerHTML = `<div class="dev-note err">The AI found no recipe in the material (${secs} s).</div>${raw}`;
      return;
    }
    const cur = this.rows(r), next = this.rows(result.fields);
    const changed = cur.filter((row, i) => row[1] !== next[i][1]).length;
    out.innerHTML = `<div class="sub-h">Result · ${secs} s · ${changed ? `${changed} part${changed === 1 ? "" : "s"} changed` : "no changes"}</div>
      <div class="cmp cols"><div>Current</div><div>New</div></div>
      ${cur.map(([label, html], i) => (html || next[i][1]) ? `<div class="cmp-k ${html !== next[i][1] ? "diff" : ""}">${label}${html !== next[i][1] ? " · changed" : ""}</div>
        <div class="cmp"><div>${html || "–"}</div><div>${next[i][1] || "–"}</div></div>` : "").join("")}
      ${raw}
      <div class="actions"><button data-use="dev.discard" class="btn plain press" id="dev-discard">Discard</button><button data-use="dev.save" class="btn primary press" id="dev-save">Save new version</button></div>`;
    $("#dev-discard", out).onclick = () => { out.innerHTML = ""; };
    $("#dev-save", out).onclick = async () => {
      try {
        await api("/" + r.id + "/debug/apply", { method: "POST" });
        toast("Saved");
        loadList().catch(() => {});
        renderDetail(r.id);
      } catch (err) { toast(err.message, 4000); }
    };
    out.scrollIntoView({ behavior: "smooth", block: "start" });
  },
};

// ------------------------------------------------------------------ boot
async function boot() {
  try {
    await Auth.handleCallback();
  } catch (err) {
    $("#app").innerHTML = errorSplash(err);
    return;
  }
  if (!Auth.tokens) { Auth.login(); return; }
  Usage.start();
  window.addEventListener("hashchange", render);
  Timers.render();
  // The saved list draws the library at once; without one (the very first start) the
  // "Loading recipes…" splash shows until the server answers.
  if (!ListCopy.load() && route().name === "detail") loadList().catch(() => {}); // admin, and the library for Back
  history.scrollRestoration = "manual"; // the browser would scroll the recipe before it is gone
  await render();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/recipes/sw.js", { scope: "/recipes/" }).catch(() => {});
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    if (!state.shuffle) state.filters.clear(); // opening the app again shows everything
    if (route().name === "library") renderLibrary(true);
    if (route().name === "playlist") renderPlaylist(true, false);
  });
}

boot();
