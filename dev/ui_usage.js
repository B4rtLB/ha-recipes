// The usage counts with real taps and gestures (usage.js, usage.py): what counts, what doesn't,
// batches, a failed send, and the overview in Settings. Part of ui_check.js; on its own, against a
// dev HA with recipes from e2e.py:
//
//     node dev/ui_usage.js
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');

// Reports every button (or tickable line) that is drawn without data-use.
async function watchButtons(context, bare) {
  await context.exposeFunction('reportBare', (html) => bare.add(html));
  await context.addInitScript(() => {
    const what = 'button:not([data-use]), a[href]:not([data-use]), li.ing:not([data-use]), #app select:not([data-use]), .sheet select:not([data-use])';
    const look = () => location.pathname.startsWith('/recipes') && document.querySelectorAll(what).forEach((e) => window.reportBare(e.outerHTML.slice(0, 90)));
    new MutationObserver(look).observe(document, { childList: true, subtree: true });
  });
}

async function run({ browser, BASE, refresh, out, ok, errors }) {
  const open = async (options) => {
    const context = await browser.newContext({ colorScheme: 'dark', baseURL: BASE, serviceWorkers: 'block', ...options });
    await context.addInitScript((r) => { localStorage.setItem('recipes.auth', JSON.stringify({ access: 'x', refresh: r, exp: 0 })); localStorage.setItem('recipes.dev', 'false'); }, refresh);
    // two steps with a place in the video, the first one without
    await context.addInitScript(() => {
      const real = window.fetch;
      window.fetch = async (...args) => {
        const res = await real(...args);
        if (!/^\/api\/recipes\/[0-9a-f]{12}$/.test(new URL(args[0], location.href).pathname) || args[1]?.method) return res;
        const body = await res.json();
        if (body.steps?.length > 2) { delete body.steps[0].clip; body.steps[1].clip = { start: 1, end: 2 }; body.steps[2].clip = { start: 2.5, end: 3.4 }; }
        return new Response(JSON.stringify(body), { status: res.status, headers: { 'Content-Type': 'application/json' } });
      };
    });
    const p = await context.newPage();
    p.on('pageerror', (e) => errors.push(String(e)));
    p.posts = [];
    p.on('request', (r) => { if (r.method() === 'POST' && r.url().endsWith('/api/recipes/usage')) p.posts.push(r.postDataJSON()); });
    await p.goto('/recipes/');
    await p.waitForSelector('.grid .card');
    await p.waitForTimeout(500);
    return p;
  };
  const totals = (p) => p.evaluate(async () => {
    const t = JSON.parse(localStorage.getItem('recipes.auth')).access;
    const view = await (await fetch('/api/recipes/usage', { headers: { Authorization: 'Bearer ' + t }, method: 'GET' })).json();
    return Object.fromEntries(view.groups.flatMap((g) => g.functions.map((f) => [f.id, f.counts.all])));
  });
  // as when the app goes to the background and comes back
  const away = async (p) => {
    const set = (hidden) => p.evaluate((h) => { Object.defineProperty(document, 'hidden', { value: h, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }, hidden);
    await set(true); await p.waitForTimeout(400); await set(false); await p.waitForTimeout(400);
  };
  const kept = (p) => p.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith('recipes.use.')).length);
  let had;
  // what was counted since the last look, as "name" or "name:3", sorted
  const since = async (p, side = 0) => {
    await away(p);
    const now = await totals(p);
    const list = Object.keys(now).map((n) => [n, now[n][side] - (had[n]?.[side] || 0)]).filter(([, n]) => n).map(([n, c]) => (c > 1 ? `${n}:${c}` : n)).sort().join(' ');
    had = now;
    return list;
  };
  const counted = async (p, want, what, side) => { const got = await since(p, side), good = got === want.split(' ').sort().join(' '); ok(good, `usage: ${what}${good ? '' : ` (${got})`}`); };

  const p = await open(devices['iPhone 15 Pro']);
  p.on('dialog', (d) => d.dismiss());
  const cdp = await p.context().newCDPSession(p);
  const touch = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' || type === 'touchCancel' ? [] : [{ x, y }] });
  const drag = async (x, y, dx, dy, end = 'touchEnd') => {
    await touch('touchStart', x, y);
    for (let i = 1; i <= 8; i++) { await touch('touchMove', x + (dx * i) / 8, y + (dy * i) / 8); await p.waitForTimeout(16); }
    await touch(end);
    await p.waitForTimeout(400);
  };
  had = {}; await away(p); had = await totals(p);

  // the library
  p.posts.length = 0;
  const chip = await p.$eval('.chip-sep + [data-chip]', (b) => b.dataset.chip); // the first one in a group: Course
  await p.tap(`[data-chip="${chip}"]`);
  await p.tap('[data-chip=""]');
  await p.tap('.pl-card[data-pl="untried"]');
  await p.waitForSelector('.playlist');
  await p.waitForTimeout(400);
  await p.tap('[data-act="back"]');
  await p.waitForSelector('.library');
  await p.tap('[data-act="search"]');
  await p.waitForTimeout(100);
  await p.type('#q', 'chicken, rice', { delay: 20 });
  await p.tap('[data-act="close-search"]');
  ok(p.posts.length === 0, 'usage: nothing is sent while tapping');
  await counted(p, 'library.filter-course library.filter-all playlist.untried playlist.back search.open search.type search.several search.close', 'chips, a playlist and the search, each once');
  ok(p.posts.length === 1 && !(await kept(p)), `usage: one batch when the app goes to the background ${p.posts.length}`);
  ok(!JSON.stringify(p.posts).includes('chicken') && Object.keys(p.posts[0]).join() === 'id,days', 'usage: no search text in it');

  // a scroll over the cards is not a tap; a sheet pulled down or closed next to it
  await drag(200, 600, 0, -250);
  await p.evaluate(() => window.scrollTo(0, 0));
  await p.tap('[data-act="add"]');
  await p.waitForTimeout(700);
  await p.tap('#add-go'); // nothing to save yet
  const grab = await p.$eval('.sheet .grabber', (g) => g.getBoundingClientRect().top);
  await drag(200, grab + 4, 0, 40); // comes back
  await drag(200, grab + 4, 0, 200);
  await p.waitForTimeout(400);
  await p.tap('[data-act="add"]');
  await p.waitForTimeout(700);
  await p.touchscreen.tap(200, 60);
  await p.waitForTimeout(500);
  await counted(p, 'library.add:2 sheet.drag sheet.outside', 'closing a sheet; not a scroll, a short drag or an empty Save');

  // the recipe page
  await p.locator('.card:has(.badge)').first().tap();
  await p.waitForSelector('.step .at');
  await p.waitForTimeout(700);
  for (let i = 0; i < 3; i++) await p.tap('[data-serv="1"]');
  await p.tap('#ings .ing');
  await p.tap('[data-act="more"]');
  await p.waitForTimeout(600);
  await p.tap('[data-m="delete"]'); // and "Cancel"
  await p.waitForTimeout(500);
  await counted(p, 'library.open-recipe recipe.open recipe.servings recipe.ingredient recipe.more', 'opening a recipe, + three times is one use, a cancelled delete is none');

  // steps: swipe, number, open again, play, timer
  const at = (sel) => p.$eval(sel, (e) => { e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return [r.left + 60, r.top + 12]; });
  let [x, y] = await at('.step:nth-child(1) p');
  await drag(x, y, 50, 2); // not far enough
  await drag(x, y, 10, -160); // a scroll
  [x, y] = await at('.step:nth-child(1) p');
  await drag(x, y, 160, 3, 'touchCancel');
  ok(!(await p.$('.step.done')), 'usage: (the cancelled swipes cross nothing off)');
  [x, y] = await at('.step:nth-child(1) p');
  await drag(x, y, 160, 3);
  ok(!!(await p.$('.step:nth-child(1).done')), 'usage: (the full swipe does)');
  await p.tap('.step:nth-child(1) p');
  await p.tap('.step:nth-child(1) .num');
  await p.waitForTimeout(300);
  await p.tap('.step:nth-child(2) p');
  await p.waitForTimeout(600);
  await counted(p, 'step.swipe step.reopen step.number step.play', 'steps: a swipe, open again, the number, play a part; not a short or cancelled swipe or a scroll');

  // the video: tap, hold both sides, pull down (a short pull is none)
  await p.evaluate(() => window.scrollTo(0, 0));
  await p.waitForTimeout(400);
  await p.$eval('#vid', (v) => v.pause());
  await p.touchscreen.tap(200, 250);
  await p.waitForTimeout(500);
  for (const side of [363, 30]) {
    await p.$eval('#vid', async (v) => { v.currentTime = 2; await v.play(); });
    await touch('touchStart', side, 250);
    await p.waitForTimeout(700);
    await touch('touchEnd');
    await p.waitForTimeout(300);
  }
  await p.touchscreen.tap(200, 250); // pauses: not a play
  await p.waitForTimeout(300);
  await drag(200, 150, 0, 40);
  await p.waitForTimeout(500);
  await drag(200, 150, 0, 260);
  await p.waitForTimeout(700);
  ok(await p.$eval('#hero', (h) => h.classList.contains('tall')), 'usage: (the pull opened full screen)');
  await p.tap('#full');
  await p.waitForTimeout(700);
  await counted(p, 'video.play video.forward video.rewind video.pull video.full', 'the video: play, both holds, pull down, the button; not a pause or a short pull');

  // shuffle: only a swipe that goes somewhere (at 400: a video's time bar is just above 500)
  await p.tap('[data-act="back"]');
  await p.waitForSelector('.pl-card[data-pl="shuffle"]');
  await p.waitForTimeout(500);
  await p.tap('.pl-card[data-pl="shuffle"]');
  await p.waitForSelector('.detail.shuffling .title');
  await p.waitForTimeout(900);
  await drag(300, 400, -50, 0);
  await p.waitForTimeout(400);
  await drag(300, 400, -200, 0);
  await p.waitForTimeout(1300);
  await drag(80, 400, 200, 0);
  await p.waitForTimeout(1300);
  await p.tap('[data-act="back"]');
  await p.waitForSelector('.library');
  await counted(p, 'recipe.back:2 playlist.shuffle shuffle.next shuffle.back', 'shuffle: next and back; not a short swipe');

  // a send that fails, and one whose answer gets lost after Home Assistant counted it
  const url = '**/api/recipes/usage', tab = () => p.tap('[data-tab="fav"]').then(() => p.tap('[data-tab="all"]'));
  const failing = async (handler, work) => { const h = (r) => (r.request().method() === 'POST' ? handler(r) : r.continue()); await p.route(url, h); await work(); await p.unroute(url, h); };
  await failing((r) => r.abort(), async () => { await tab(); await away(p); });
  ok((await kept(p)) === 1, 'usage: a failed batch is kept on the phone');
  await p.reload(); // and the app is closed meanwhile
  await p.waitForSelector('.grid .card');
  await p.waitForTimeout(400);
  await p.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith('recipes.use.')).forEach((k) => { const b = JSON.parse(localStorage.getItem(k)); if (!b.days[Object.keys(b.days)[0]].phone['app.open']) { b.at -= 180000; localStorage.setItem(k, JSON.stringify(b)); } }));
  await counted(p, 'app.open library.all library.favourites', 'the next start sends it');
  await failing(async (r) => { await r.fetch(); await r.abort(); }, async () => { await tab(); await away(p); });
  ok((await kept(p)) === 1, 'usage: without an answer it is kept too');
  await counted(p, 'library.all library.favourites', 'and sending it again counts once');
  ok(!(await kept(p)), 'usage: then nothing is left on the phone');

  // the overview
  await p.tap('[data-act="settings"]');
  await p.waitForSelector('#usage');
  await p.waitForTimeout(600);
  await p.$eval('#usage', (b) => b.scrollIntoView({ block: 'center' }));
  await p.screenshot({ path: path.join(out, '60-usage-button.png') });
  await p.tap('#usage');
  await p.waitForSelector('#use-list .use-row');
  await p.waitForTimeout(700);
  await p.screenshot({ path: path.join(out, '61-usage.png') });
  const view = () => p.evaluate(() => ({
    on: document.querySelector('[data-period].on').textContent, text: document.querySelector('#use-count').textContent,
    top: [...document.querySelectorAll('#use-list > .use-row')].slice(0, 5).map((r) => +r.querySelector('b').textContent),
    ids: [...new Set([...document.querySelectorAll('.use-row')].map((r) => r.dataset.id))].length,
    never: [...document.querySelectorAll('#use-never .use-row')].map((r) => r.dataset.id),
  }));
  const seen = await view(), all = await totals(p), unused = Object.keys(all).filter((n) => !(all[n][0] + all[n][1]));
  ok(seen.on === '30 days' && seen.top.every((n, i, a) => !i || a[i - 1] >= n) && seen.top[0] > 0, `usage: the overview starts with the most used ${JSON.stringify(seen.top)}`);
  ok(seen.ids === Object.keys(all).length && unused.length > 10 && seen.never.slice().sort().join() === unused.sort().join(), `usage: every function is there, never used apart (${seen.never.length} of ${seen.ids})`);
  await p.$eval('#use-never', (e) => e.scrollIntoView({ block: 'start' }));
  await p.waitForTimeout(300);
  await p.screenshot({ path: path.join(out, '62-usage-never.png') });
  await p.tap('[data-period="7"]');
  ok((await view()).text.includes('in the last 7 days'), 'usage: another period');
  await p.context().close();

  // landscape counts apart
  const w = await open({ viewport: { width: 1280, height: 800 } });
  had = {}; await away(w); had = await totals(w);
  await w.click('[data-tab="fav"]');
  await w.click('[data-tab="all"]');
  await counted(w, 'library.all library.favourites', 'the wide screen counts as wide', 1);
  await w.click('[data-act="settings"]');
  await w.click('#usage');
  await w.waitForSelector('#use-list .use-row');
  await w.waitForTimeout(700);
  await w.screenshot({ path: path.join(out, '63-usage-wide.png') });
  await w.context().close();
}

module.exports = { run, watchButtons };

if (require.main === module) (async () => {
  const out = path.join(__dirname, 'shots'), fails = [], errors = [];
  fs.mkdirSync(out, { recursive: true });
  const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails.push(m); };
  const refresh = JSON.parse(fs.readFileSync(path.join(__dirname, '.tokens.json'), 'utf8')).refresh_token;
  const browser = await chromium.launch();
  await run({ browser, BASE: process.env.HA_URL || `http://127.0.0.1:${process.env.HA_PORT || 8123}`, refresh, out, ok, errors });
  ok(errors.length === 0, `no page errors ${errors}`);
  await browser.close();
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
