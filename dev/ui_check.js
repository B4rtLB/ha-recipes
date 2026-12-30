// Playwright check of the app on an emulated iPhone 15 Pro: screenshots in dev/shots/
// and assertions for filters, tap-to-play and the full screen video.
// Needs the dev HA with recipes from e2e.py (at least one with a video).
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.HA_URL || `http://127.0.0.1:${process.env.HA_PORT || 8123}`;
const refresh = JSON.parse(fs.readFileSync(path.join(__dirname, '.tokens.json'), 'utf8')).refresh_token;
const out = path.join(__dirname, 'shots');
fs.mkdirSync(out, { recursive: true });
const usageCheck = require('./ui_usage');
const fixCheck = require('./ui_fix');
const fails = [];
const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails.push(m); };
// The app draws its saved list first and refreshes it right after. Most checks change recipes
// through the API and then load the page, so every load starts without the copy (the splash, then
// the server's list), except in the fast-start check, which sets recipes.keepList.
const freshList = () => { if (!sessionStorage.getItem('recipes.keepList')) localStorage.removeItem('recipes.list'); };

(async () => {
  const browser = await chromium.launch();
  const unnamed = new Set(); // everything that can be tapped says what it counts as (usage.js), on every page of this run
  const watchButtons = (c) => usageCheck.watchButtons(c, unnamed);
  const ctx = await browser.newContext({ ...devices['iPhone 15 Pro'], colorScheme: 'dark', baseURL: BASE });
  await watchButtons(ctx);
  await ctx.addInitScript((r) => localStorage.setItem('recipes.auth', JSON.stringify({ access: 'x', refresh: r, exp: 0 })), refresh);
  await ctx.addInitScript(freshList);
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  const shot = (n) => page.screenshot({ path: path.join(out, n + '.png') });

  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  await page.waitForTimeout(600);
  await shot('1-library');

  // top right: + first, then ••• (settings)
  const order = await page.$$eval('.lib-top .icon-btn', (b) => b.map((x) => x.dataset.act));
  ok(order.join() === 'add,settings', `top buttons: ${order}`);

  // sheets: reach the bottom edge, the page behind does not scroll, position is kept
  await page.evaluate(() => window.scrollTo(0, 200));
  await page.click('[data-act="add"]');
  await page.waitForTimeout(700);
  const sheet = await page.$eval('.sheet', (s) => [Math.round(s.getBoundingClientRect().bottom), innerHeight]);
  ok(sheet[0] >= sheet[1], `sheet reaches the bottom edge ${sheet}`);
  await shot('1b-add-sheet');
  await page.mouse.wheel(0, 600);
  await page.waitForTimeout(200);
  const behind = await page.evaluate(() => [Math.round(document.querySelector('.large-title').getBoundingClientRect().top), scrollY]);
  await page.mouse.click(200, 60);
  await page.waitForTimeout(500);
  const after = await page.evaluate(() => [Math.round(document.querySelector('.large-title').getBoundingClientRect().top), scrollY]);
  ok(behind[0] === after[0] && after[1] === 200, `page locked behind the sheet, position restored ${behind} ${after}`);

  // settings: integration options (admin)
  await page.click('[data-act="settings"]');
  await page.waitForSelector('[data-opt="language"]');
  await page.waitForTimeout(600);
  await shot('1c-settings-top');
  await page.$eval('.sheet', (s) => s.scrollTo(0, 330));
  await page.waitForTimeout(200);
  await shot('1d-settings-options');
  ok(!(await page.$('[data-opt="extraction_mode"]')), 'settings: no extraction mode choice (lean mode is gone)');
  await page.selectOption('[data-opt="language"]', 'nl');
  await page.click('[data-opt-toggle="transcribe"]');
  await page.waitForTimeout(500);
  const saved = await page.evaluate(async () => {
    const t = JSON.parse(localStorage.getItem('recipes.auth')).access;
    return (await (await fetch('/api/recipes/settings', { headers: { Authorization: 'Bearer ' + t } })).json()).options;
  });
  ok(saved.language === 'nl' && saved.transcribe === false, `options saved from the app ${JSON.stringify(saved)}`);
  await page.selectOption('[data-opt="language"]', 'en');
  await page.click('[data-opt-toggle="transcribe"]');
  await page.waitForTimeout(500);
  await page.mouse.click(12, 66); // the backdrop, next to the toast
  await page.waitForTimeout(500);
  await page.evaluate(() => window.scrollTo(0, 0));

  // filters: multi-select, All clears
  const chips = await page.$$eval('[data-chip]', (b) => b.map((x) => x.dataset.chip).filter(Boolean));
  if (chips.length >= 2) {
    await page.click(`[data-chip="${chips[0]}"]`);
    await page.click(`[data-chip="${chips[1]}"]`);
    const pressed = await page.$$eval('[aria-pressed="true"]', (b) => b.map((x) => x.dataset.chip));
    ok(pressed.length === 2, `two filters active ${pressed}`);
    await shot('2-filters');
    await page.click('[data-chip=""]');
    ok((await page.$$eval('[aria-pressed="true"]', (b) => b.map((x) => x.dataset.chip))).join() === '', 'All clears filters');
  }
  await page.evaluate(() => window.scrollTo(0, 260));
  await page.waitForTimeout(400);
  await shot('3-library-scrolled');
  await page.evaluate(() => window.scrollTo(0, 0));

  // recipe with video
  await page.locator('.card:has(.badge)').first().click();
  await page.waitForSelector('#hero');
  await page.waitForTimeout(800);
  await shot('4-detail');
  await page.mouse.click(200, 150);
  await page.waitForTimeout(1000);
  ok(await page.$eval('#vid', (v) => !v.paused), 'tap on video plays');
  await page.mouse.click(200, 150);
  ok(await page.$eval('#vid', (v) => v.paused), 'second tap pauses');

  // hold a side of the playing video: right = 2x, left = rewind at 2x
  const cdp = await ctx.newCDPSession(page);
  const touchAt = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
  const video = () => page.$eval('#vid', (v) => ({ paused: v.paused, rate: v.playbackRate, muted: v.muted, t: v.currentTime,
    hint: getComputedStyle(document.querySelector('.speed-hint')).opacity, scroll: scrollY }));
  const playFrom = (t) => page.$eval('#vid', async (v, t) => { v.currentTime = t; v.muted = false; await v.play(); }, t);
  const holdChecks = async (where, y) => {
    const W = page.viewportSize().width, right = W - 30, left = 30;
    // 2x starts with a jump over the speed-change freeze (last measured 0.5 s)
    // Wait for what is tested, not for a fixed time: a busy or headless browser stalls on the
    // seek, so where the clock is after N ms says nothing. The jump is made the moment 2x starts
    // (2 x 0.5 s); the freeze is measured once a frame past the jump shows, then stored.
    await page.evaluate(() => localStorage.setItem('recipes.ffStall', '0.5'));
    await playFrom(1);
    const before = await page.$eval('#vid', (v) => v.currentTime);
    await touchAt('touchStart', right, y);
    await page.waitForFunction(() => document.querySelector('#vid').playbackRate === 2, null, { timeout: 3000 }).catch(() => {});
    const jumped = await page.$eval('#vid', (v) => v.currentTime);
    await page.waitForFunction(() => localStorage.getItem('recipes.ffStall') !== '0.5', null, { timeout: 4000 }).catch(() => {});
    const stall = +(await page.evaluate(() => localStorage.getItem('recipes.ffStall')));
    ok(jumped - before >= 0.95 && stall !== 0.5 && stall >= 0.25 && stall <= 0.8,
      `${where}: 2x jumps ahead and remembers the freeze ${before.toFixed(2)} -> ${jumped.toFixed(2)}, stall ${stall.toFixed(2)}`);
    // the "2x" pill fades in
    await page.waitForFunction(() => getComputedStyle(document.querySelector('.speed-hint')).opacity === '1', null, { timeout: 2000 }).catch(() => {});
    let v = await video();
    ok(v.rate === 2 && !v.paused && !v.muted && v.hint === '1', `${where}: hold right plays 2x ${JSON.stringify(v)}`);
    await shot(`hold-forward-${where}`);
    await touchAt('touchEnd');
    await page.waitForTimeout(300);
    v = await video();
    ok(v.rate === 1 && !v.paused && v.hint === '0', `${where}: release is normal speed, still playing ${JSON.stringify(v)}`);

    await playFrom(4.5);
    await touchAt('touchStart', left, y);
    await page.waitForTimeout(500);
    const a = await video();
    await page.waitForTimeout(800);
    const b = await video();
    await shot(`hold-rewind-${where}`);
    ok(a.paused && a.muted && b.hint === '1' && a.t - b.t > 1.2 && a.t - b.t < 2.2, `${where}: hold left rewinds about 2x, muted (${a.t.toFixed(2)} -> ${b.t.toFixed(2)} in 0.8s)`);
    ok(await page.$eval('#hero', (h) => h.classList.contains('playing')), `${where}: still looks playing while rewinding`);
    await touchAt('touchEnd');
    await page.waitForTimeout(300);
    v = await video();
    ok(!v.paused && !v.muted && v.rate === 1 && v.hint === '0', `${where}: release resumes with sound ${JSON.stringify(v)}`);

    // mute state is kept
    await page.$eval('#vid', (el) => { el.muted = true; });
    await touchAt('touchStart', left, y);
    await page.waitForTimeout(600);
    await touchAt('touchEnd');
    await page.waitForTimeout(200);
    ok((await video()).muted, `${where}: a muted video stays muted after rewinding`);

    // a tap on the side is still play / pause
    await playFrom(1);
    await touchAt('touchStart', right, y);
    await touchAt('touchEnd');
    await page.waitForTimeout(300);
    ok((await video()).paused, `${where}: tap on the side still pauses`);
  };
  await holdChecks('hero', 250);
  // only while playing
  await touchAt('touchStart', 363, 250);
  await page.waitForTimeout(600);
  let held = await video();
  ok(held.paused && held.rate === 1 && held.hint === '0', 'no hold gesture while paused');
  await touchAt('touchEnd');
  await page.$eval('#vid', (v) => v.pause());
  // a finger that moves is a scroll or swipe, not a hold
  await playFrom(1);
  await touchAt('touchStart', 363, 300);
  for (let y = 300; y >= 240; y -= 15) { await touchAt('touchMove', 363, y); await page.waitForTimeout(16); }
  await page.waitForTimeout(600);
  held = await video();
  ok(held.rate === 1 && held.hint === '0', `moving before the hold cancels it ${JSON.stringify(held)}`);
  await touchAt('touchEnd');
  await page.waitForTimeout(600);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(300);
  await playFrom(1);
  await touchAt('touchStart', 363, 200);
  await page.waitForTimeout(500);
  await touchAt('touchMove', 363, 215);
  ok((await video()).rate === 2, 'a little wobble keeps the hold');
  for (let y = 215; y <= 300; y += 15) { await touchAt('touchMove', 363, y); await page.waitForTimeout(16); }
  await page.waitForTimeout(300); // the indicator fades out
  held = await video();
  ok(held.rate === 1 && held.hint === '0', `dragging away ends the hold ${JSON.stringify(held)}`);
  await touchAt('touchEnd');
  await page.waitForTimeout(800);
  if (await page.$eval('#hero', (h) => h.classList.contains('tall'))) await page.click('#full');
  await page.waitForTimeout(700);
  await page.$eval('#vid', (v) => { v.pause(); v.muted = false; });

  // pull down at the top -> full screen (touch events through CDP; start above the scrub bar)
  const touch = (type, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: 200, y }] });
  await touch('touchStart', 150);
  for (let y = 150; y <= 400; y += 20) { await touch('touchMove', y); await page.waitForTimeout(16); }
  await shot('5-pulling');
  await touch('touchEnd');
  await page.waitForTimeout(800);
  const tall = await page.$eval('#hero', (h) => [h.classList.contains('tall'), h.offsetHeight, innerHeight]);
  ok(tall[0] && tall[1] === tall[2], `pull opens full screen ${tall}`);
  await shot('6-full-screen');
  await holdChecks('fullscreen', 420);
  ok(await page.$eval('#hero', (h) => h.classList.contains('tall')), 'holding leaves full screen open');
  await page.$eval('#vid', (v) => v.pause());

  // scroll away -> folds back once at rest, content stays in place
  await page.evaluate(() => window.scrollTo(0, 1200));
  await page.waitForTimeout(100);
  const anchor = () => page.evaluate(() => Math.round(document.querySelector('.head').getBoundingClientRect().top));
  const before = await anchor();
  await page.waitForTimeout(700);
  ok(!(await page.$eval('#hero', (h) => h.classList.contains('tall'))), 'folds back after scrolling away');
  ok(Math.abs((await anchor()) - before) <= 1, 'no jump when folding back');

  // tags on a recipe open the filtered library
  await page.evaluate(() => window.scrollTo(0, 0));
  const tag = await page.$('.tags [data-tag]');
  if (tag) {
    const name = await tag.getAttribute('data-tag');
    await tag.click();
    await page.waitForSelector('.grid');
    ok((await page.$$eval('[aria-pressed="true"]', (b) => b.map((x) => x.dataset.chip))).join() === name, `tag ${name} filters library`);
  }
  // developer view on the phone: ••• -> Developer, full screen; re-run the AI and compare
  await page.locator('.card:has(.badge)').first().click();
  await page.waitForSelector('#hero');
  await page.click('[data-act="more"]');
  await page.click('[data-m="dev"]');
  await page.waitForSelector('#dev-run');
  await page.waitForTimeout(500);
  await shot('7-developer');
  // the server cuts long texts; opening a block loads it in full
  await page.click('.dev-panel details[data-full="ai.prompt"] summary');
  ok(await page.waitForFunction(() => [...document.querySelectorAll('.dev-panel details')].some((d) => d.open && !d.dataset.full && d.querySelector('pre').textContent.length > 3100), null, { timeout: 5000 }).then(() => true, () => false),
    'a cut debug text loads in full when opened');
  await page.fill('#dev-instr', 'Make it spicier');
  ok(!(await page.$('#dev-mode')), 'developer view: no extraction mode picker');
  await page.click('#dev-run');
  await page.waitForSelector('#dev-save');
  await page.waitForTimeout(1500);
  ok((await page.textContent('#dev-result .sub-h')).startsWith('Result · '), 'developer view re-runs the AI');
  ok((await page.$$('.cmp-k')).length >= 5, 'experiment shows current next to new');
  await shot('8-developer-result');
  await page.click('#dev-save');
  await page.waitForTimeout(800);
  await page.click('[data-dev="close"]');
  ok(!(await page.$('.dev-panel')), 'developer view closes');

  // playlists row: the tiles between the chips and the grid, scrolls sideways
  await page.evaluate(() => { location.hash = '#/'; });
  await page.waitForSelector('.pl-row');
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(600);
  const pl = await page.evaluate(() => {
    const y = (s) => document.querySelector(s).getBoundingClientRect();
    const row = document.querySelector('.pl-row');
    return { n: row.children.length, ord: y('.chips').bottom <= y('.pl-row').top + 1 && y('.pl-row').bottom <= y('.grid').top + 1,
      snap: getComputedStyle(row).scrollSnapType,
      titles: [...row.querySelectorAll('.card-title')].map((e) => e.textContent), dis: row.querySelectorAll('[aria-disabled="true"]').length };
  });
  ok(pl.n === 4 && pl.titles.join() === 'Shuffle,This week,Not tried yet,Been a while' && pl.dis === 0, `four playlist tiles ${pl.titles}`);
  ok(pl.ord, 'row sits between chips and grid');
  ok(pl.snap.startsWith('x'), `row snaps horizontally (${pl.snap})`);
  await shot('12-playlists');
  const x0 = await page.$eval('.pl-row', (r) => { r.style.paddingRight = '300px'; r.scrollLeft = 120; return r.scrollLeft; });
  ok(x0 > 0, `row scrolls horizontally (${x0})`);
  await page.$eval('.pl-row', (r) => { r.style.paddingRight = ''; r.scrollLeft = 0; });

  // shuffle: the tile opens a recipe with the picture almost full screen; swipes go to other recipes
  const idOf = () => page.evaluate(() => (location.hash.match(/#\/r\/([\w-]+)/) || [])[1]);
  const cardId = () => page.$eval('.detail.shuffling', (c) => c.dataset.id);
  const swipe = async (x1, x2, y1, y2, steps = 12) => {
    const pt = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
    await pt('touchStart', x1, y1);
    for (let i = 1; i <= steps; i++) { await pt('touchMove', x1 + ((x2 - x1) * i) / steps, y1 + ((y2 - y1) * i) / steps); await page.waitForTimeout(16); }
    await pt('touchEnd');
  };
  // the app is a module: talk to the API directly
  const call = (path, method, body) => page.evaluate(async ([path, method, body]) => {
    const t = JSON.parse(localStorage.getItem('recipes.auth')).access;
    const res = await fetch('/api/recipes' + path, { method, headers: { Authorization: 'Bearer ' + t, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
    return res.ok ? res.json() : null;
  }, [path, method, body]);
  const reload = async () => { await page.reload(); await page.waitForSelector('.pl-row'); await page.waitForTimeout(500); };
  const poolSize = () => page.$eval('[data-pl="shuffle"] .card-sub', (e) => parseInt(e.textContent, 10));
  // without a course filter a dessert stays out
  const all = (await call('', 'GET')).recipes.filter((r) => r.status === 'ready');
  const sweet = all[0];
  await call('/' + sweet.id, 'PATCH', { tags: ['Dessert'] });
  await reload();
  const total = await poolSize();
  ok(total === all.filter((r) => r.id !== sweet.id && (!r.tags.some((t) => ['Starter', 'Snack', 'Dessert', 'Baking', 'Sauce'].includes(t)) || r.tags.some((t) => ['Main', 'Breakfast', 'Lunch'].includes(t)))).length, `meals only ${total} of ${all.length}`);
  await page.click('[data-pl="shuffle"]');
  await page.waitForSelector('.detail.shuffling .rating');
  const shownIds = new Set();
  for (let i = 0; i <= total; i++) { shownIds.add(await cardId()); await page.keyboard.press('ArrowRight'); await page.waitForTimeout(450); }
  ok(!shownIds.has(sweet.id) && shownIds.size === total, `shuffle shows every meal once and no dessert ${shownIds.size}/${total}`);
  await call('/' + sweet.id, 'PATCH', { tags: sweet.tags });
  await page.evaluate(() => history.back());
  await page.waitForSelector('.pl-row');
  await reload();
  await page.click('[data-pl="shuffle"]');
  await page.waitForSelector('.detail.shuffling .rating');
  await page.waitForTimeout(900);
  const fit = await page.evaluate(() => {
    const y = (s) => document.querySelector(s).getBoundingClientRect();
    return { hero: Math.round(y('.hero').height), stars: Math.round(y('.rating').bottom), time: document.querySelector('.rating-time')?.textContent, h: innerHeight };
  });
  ok(fit.hero > fit.h * 0.8 && fit.stars <= fit.h && !!fit.time, `picture almost full screen, title and stars visible ${JSON.stringify(fit)}`);
  const seen = [await cardId()];
  await shot('13-shuffle-start');
  if (total > 1) {
    // history: hist[0..n], pos; swipe right = back, left = forward / new
    const hist = [seen[0]]; let pos = 0;
    const step = async (dir) => {
      const before = await cardId();
      if (dir > 0) await swipe(340, 60, 400, 405); else await swipe(60, 340, 400, 405);
      await page.waitForTimeout(700);
      const id = await cardId();
      if (dir < 0) { if (pos > 0) { pos--; return id === hist[pos] ? '' : `back expected ${hist[pos]} got ${id}`; } return id === before ? '' : 'back at the start must stay'; }
      if (pos < hist.length - 1) { pos++; return id === hist[pos] ? '' : `forward expected ${hist[pos]} got ${id}`; }
      hist.push(id); pos++; if (hist.length > 6) { hist.shift(); pos--; }
      return id !== before ? '' : 'new recipe equals the one before';
    };
    const errs = [];
    for (const dir of [1, 1, 1, 1, 1, 1, 1, -1, -1, 1, -1, -1, -1, -1, -1, -1, -1, 1, 1, 1]) { const e = await step(dir); if (e) errs.push(e); }
    ok(errs.length === 0, `swipe history back/forward over the last 5 ${errs.join('; ')}`);
    await shot('14-shuffle-next');
    const before = await cardId();
    await swipe(200, 200, 600, 300);
    await page.waitForTimeout(500);
    ok((await cardId()) === before, 'vertical drag keeps the recipe');
    // scrolling down reads the recipe, still in the session
    await swipe(200, 200, 600, 150);
    await page.waitForTimeout(900);
    ok((await page.evaluate(() => scrollY)) > 200 && (await cardId()) === before, 'scroll down reads the same recipe');
    await shot('14a-shuffle-read');
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(900);
    ok((await page.evaluate(() => scrollY)) === 0 && (await cardId()) !== before, 'the next recipe starts at the top');
    await page.keyboard.press('ArrowLeft');
    await page.waitForTimeout(900);
    ok((await cardId()) === before, 'and back again');
    // delete, then undo
    const has = async (id) => !!(await call('/' + id, 'GET'));
    await page.click('[data-act="bin"]');
    await page.waitForTimeout(700);
    ok((await cardId()) !== before, 'delete moves on to the next card');
    await shot('14b-shuffle-deleted');
    await page.click('#undo button');
    await page.waitForTimeout(700);
    ok((await cardId()) === before && (await has(before)), 'undo brings the recipe back');
  }
  // a tap on the picture plays the video, as on any recipe
  for (let i = 0; i < 12 && !(await page.$('#vid')); i++) { await page.keyboard.press('ArrowRight'); await page.waitForTimeout(700); }
  if (await page.$('#vid')) {
    await page.click('#hero', { position: { x: 196, y: 250 } });
    await page.waitForTimeout(900);
    ok(await page.$eval('#vid', (v) => !v.paused && v.currentTime > 0), 'tap on the picture plays the video');
    await shot('14c-shuffle-playing');
    await page.click('#hero', { position: { x: 196, y: 250 } });
    ok(await page.$eval('#vid', (v) => v.paused), 'tap again pauses');
  } else ok(false, 'found a recipe with a video');
  await page.evaluate(() => history.back());
  await page.waitForSelector('.pl-row');

  // a delete is final once the Undo bar has gone (on a throwaway recipe)
  const known = new Set((await call('', 'GET')).recipes.map((r) => r.id));
  await call('', 'POST', { text: 'Throwaway egg\n\nIngredients:\n1 egg\n\nSteps:\n1. Boil the egg for eight minutes.' });
  let gone;
  for (let i = 0; i < 60 && !gone; i++) { await page.waitForTimeout(500); gone = (await call('', 'GET')).recipes.find((r) => !known.has(r.id) && r.status === 'ready')?.id; }
  await reload();
  await page.click('[data-pl="shuffle"]');
  await page.waitForSelector('.detail.shuffling .rating');
  for (let i = 0; i < 30 && (await cardId()) !== gone; i++) { await page.keyboard.press('ArrowRight'); await page.waitForTimeout(450); }
  ok((await cardId()) === gone, 'found the throwaway card');
  await page.click('[data-act="bin"]');
  await page.waitForTimeout(500);
  await page.evaluate(() => history.back());
  await page.waitForSelector('.pl-row');
  await page.waitForTimeout(6500);
  ok(!(await call('/' + gone, 'GET')), 'the delete is final after the Undo time');

  // rating and your own photos
  await page.click('.grid .card >> nth=0');
  await page.waitForSelector('.detail .rating');
  await page.click('[data-star="4"]');
  ok((await page.$$eval('.star.on', (b) => b.length)) === 4, 'four stars are lit');
  await page.waitForTimeout(400);
  const chooser = page.waitForEvent('filechooser');
  await page.click('[data-act="addphoto"]');
  await (await chooser).setFiles(path.join(__dirname, 'fixtures', 'dish.jpg'));
  await page.waitForSelector('.slides .slide img');
  await page.locator('.photos').scrollIntoViewIfNeeded();
  await page.waitForTimeout(500);
  ok(await page.$eval('.slides img', (i) => i.naturalWidth > 0), 'photo slide shows the picture');
  await shot('18-rating-photos');
  await page.evaluate(() => history.back());
  await page.waitForSelector('.pl-row');
  ok((await page.$$eval('.grid .card-sub', (e) => e.map((x) => x.textContent))).some((t) => t.startsWith('★ 4')), 'rating shows on the card');
  await shot('19-library-rating');

  // shuffle respects the filter chips
  const fchip = (await page.$$eval('[data-chip]', (b) => b.map((x) => x.dataset.chip).filter(Boolean)))[0];
  if (fchip) {
    await page.click(`[data-chip="${fchip}"]`);
    const allowed = await page.$$eval('.grid .card', (c) => c.map((x) => x.getAttribute('href').split('/').pop()));
    await page.click('[data-pl="shuffle"]');
    await page.waitForSelector('.detail.shuffling .rating');
    await page.waitForTimeout(700);
    ok(allowed.includes(await cardId()), `shuffle stays inside the ${fchip} filter`);
    await page.evaluate(() => history.back());
    await page.waitForSelector('.pl-row');
    await page.click('[data-chip=""]');
  }

  // share as PDF: made while the menu opens, handed to the share menu (stubbed), else downloaded
  await page.locator('.card:has(.badge)').first().click(); // a ready recipe with a video
  await page.waitForSelector('#hero');
  await page.waitForTimeout(500);
  await page.evaluate(() => {
    navigator.canShare = (d) => !!d.files?.length;
    navigator.share = async (d) => { const f = d.files[0]; window.shared = { name: f.name, type: f.type, head: await f.slice(0, 5).text() }; };
  });
  await page.click('[data-act="more"]');
  await page.waitForSelector('[data-m="pdf"]:not([disabled])');
  await page.waitForTimeout(600);
  await shot('20-share-pdf');
  await page.click('[data-m="pdf"]');
  await page.waitForFunction(() => window.shared);
  const shared = await page.evaluate(() => window.shared);
  ok(shared.name.endsWith('.pdf') && shared.type === 'application/pdf' && shared.head === '%PDF-', `PDF goes to the share menu ${JSON.stringify(shared)}`);
  await page.evaluate(() => { navigator.canShare = undefined; });
  await page.waitForTimeout(500);
  await page.click('[data-act="more"]');
  await page.waitForSelector('[data-m="pdf"]:not([disabled])');
  await page.waitForTimeout(600);
  const download = page.waitForEvent('download');
  await page.click('[data-m="pdf"]');
  ok((await download).suggestedFilename().endsWith('.pdf'), 'without a share menu the PDF is downloaded');
  await page.evaluate(() => { location.hash = '#/'; });
  await page.waitForSelector('.pl-row');

  // editing: typed lines, new and removed rows, alternatives, timers, tips, drag, save
  page.on('dialog', (d) => d.accept());
  await page.locator('.grid .card', { hasText: 'Weeknight Chicken Curry' }).first().click();
  await page.waitForSelector('[data-act="edit"]');
  const rid = await idOf();
  const stored = () => page.evaluate(async (id) => {
    const t = JSON.parse(localStorage.getItem('recipes.auth')).access;
    return (await fetch('/api/recipes/' + id, { headers: { Authorization: 'Bearer ' + t } })).json();
  }, rid);
  await page.click('[data-act="edit"]');
  await page.waitForSelector('.editor [data-line]');
  await page.waitForTimeout(400);
  await shot('21-edit');
  const lines = () => page.$$eval('.editor [data-line]', (e) => e.map((x) => x.value));
  const start = await lines();
  await page.locator('.editor [data-line]').first().press('Enter');
  ok(await page.evaluate(() => document.activeElement.matches('[data-line]') && !document.activeElement.value), 'Return starts a new ingredient');
  await page.keyboard.type('1 cup Thai basil, torn');
  await page.waitForFunction(() => document.activeElement.closest('.ed-row').querySelector('.ed-reads').textContent.includes('240 ml'));
  await shot('22-edit-typing');
  await page.locator('.editor [data-del]').nth(2).click();
  ok((await lines()).length === start.length, 'red minus removes an ingredient');
  await page.click('.ed-undo button');
  ok((await lines()).length === start.length + 1, 'Undo puts it back');
  // drag the first ingredient below the second
  const grip = await page.locator('.editor .ed-grab').first().boundingBox();
  await page.mouse.move(grip.x + 15, grip.y + 20);
  await page.mouse.down();
  await page.mouse.move(grip.x + 15, grip.y + 85, { steps: 8 });
  await page.mouse.up();
  ok((await lines())[0] === '1 cup Thai basil, torn', `drag reorders ${(await lines()).slice(0, 2)}`);

  const stepCount = await page.$$eval('.editor [data-step]', (e) => e.length);
  await page.locator('.editor [data-act="addalt"]').nth(1).click();
  await page.keyboard.type('Or roast it in the oven for 40 minutes.');
  await page.locator('.editor [data-label]').first().fill('Stove');
  await page.locator('.editor [data-label]').nth(1).fill('Oven');
  await page.waitForFunction(() => [...document.querySelectorAll('.editor .ed-chips')].some((c) => c.textContent.includes('40 min')));
  ok(true, 'timer found in the typed step');
  await page.locator('.editor [data-act="addtip"]').first().click();
  await page.keyboard.type('Use the big pan');
  await page.locator('.editor [data-timer="new"]').first().click();
  await page.waitForTimeout(600);
  await page.click('.sheet [data-p="120"]');
  await shot('23-edit-timer');
  await page.click('.sheet [data-ok]');
  await page.waitForTimeout(500);
  await page.locator('.editor [data-step]').nth(1).scrollIntoViewIfNeeded();
  await shot('24-edit-steps');
  ok((await page.$$eval('.editor .ed-n', (e) => e.map((x) => x.textContent))).includes('2B'), 'alternative is numbered 2A / 2B');

  // the draft survives leaving the editor without Done
  await page.evaluate(() => { location.hash = '#/'; });
  await page.waitForSelector('.pl-row');
  await page.evaluate((id) => { location.hash = '#/r/' + id; }, rid);
  await page.waitForSelector('[data-act="edit"]');
  await page.click('.ing >> nth=0'); // ticked before editing
  await page.click('[data-act="edit"]');
  await page.waitForSelector('.editor [data-line]');
  ok((await lines())[0] === '1 cup Thai basil, torn', 'unsaved changes come back');

  // copy a section from another recipe
  await page.click('[data-act="copy"]');
  await page.waitForSelector('.sheet .ed-pick');
  await page.waitForTimeout(600);
  await shot('25-copy-pick');
  await page.locator('.ed-pick', { hasText: "Bart's Curry" }).click();
  await page.waitForSelector('.sheet [data-pg]');
  await page.waitForTimeout(600);
  await page.click('.sheet [data-pg="0"]');
  await shot('26-copy-parts');
  const sections = await page.$$eval('.editor [data-group]', (e) => e.length);
  await page.click('.sheet [data-ok]');
  await page.waitForTimeout(800);
  ok((await page.$$eval('.editor [data-group]', (e) => e.length)) === sections + 1, 'a section was copied in');
  await shot('27-copied');

  // copy a section and steps, then paste them into another recipe
  const sectionCount = () => page.$$eval('.editor [data-group]', (e) => e.length);
  await page.locator('.editor [data-gmenu]').first().click();
  await page.waitForTimeout(600);
  await shot('27b-section-menu');
  await page.click('.sheet [data-m="copy"]');
  await page.waitForSelector('[data-act="pastesection"]');
  await page.waitForTimeout(500);
  await page.click('[data-act="copysteps"]');
  await page.waitForSelector('.sheet [data-cs]');
  await page.waitForTimeout(600);
  await shot('27c-copy-steps');
  await page.click('.sheet [data-ok]');
  await page.waitForSelector('[data-act="pastesteps"]');
  await page.waitForTimeout(500);
  // the same paste from a section's own menu puts it right below that section
  const names = () => page.$$eval('.editor [data-group]', (e) => e.map((g) => g.outerHTML.match(/data-group="([^"]*)"/)[1]));
  const order0 = await names();
  await page.locator('.editor [data-gmenu]').first().click();
  await page.waitForTimeout(600);
  await shot('27b2-paste-below');
  await page.click('.sheet [data-m="paste"]');
  await page.waitForTimeout(900);
  const now = await names();
  ok(now.length === order0.length + 1 && now[0] === order0[0] && now.slice(2).join() === order0.slice(1).join(), 'paste below lands right under that section');
  await page.locator('.editor [data-gmenu]').nth(1).click();
  await page.waitForTimeout(500);
  await page.click('.sheet [data-m="del"]');
  await page.waitForTimeout(500);
  const before1 = [await sectionCount(), await page.$$eval('.editor [data-step]', (e) => e.length)];
  await page.click('[data-act="pastesection"]');
  ok((await sectionCount()) === before1[0] + 1, 'a copied section is pasted');
  await page.locator('[data-act="pastesteps"]').click();
  ok((await page.$$eval('.editor [data-step]', (e) => e.length)) === before1[1] * 2, 'copied steps are pasted, alternatives included');
  await page.waitForTimeout(900);
  await shot('27d-pasted');
  // take the pasted ones out again, so the rest of the checks see the recipe as before
  await page.locator('.editor [data-gmenu]').last().click();
  await page.waitForTimeout(500);
  await page.click('.sheet [data-m="del"]');
  await page.waitForTimeout(500);
  for (let i = 0; i < before1[1]; i++) await page.locator('.editor [data-step] [data-del]').last().click();
  const hidden = await page.$eval('#toast', (e) => e.getBoundingClientRect().bottom);
  await page.waitForTimeout(2600);
  ok((await page.$eval('#toast', (e) => e.getBoundingClientRect().bottom)) <= 0, `a gone message is fully off screen ${hidden}`);

  await page.click('[data-act="done"]');
  await page.waitForSelector('.detail .step .seg');
  let rec = await stored();
  ok(rec.restore === 'original' && rec.steps.length === stepCount + 1 && rec.steps.some((s) => s.alt), `saved ${rec.restore} ${rec.steps.length}`);
  ok(rec.ingredient_groups[0].items[0].original === '1 cup' && rec.steps[0].tip === 'Use the big pan' && rec.steps[0].manual_timers, 'typed line parsed, tip and timer kept');
  ok((await page.$$eval('.ing.done', (e) => e.length)) === 1 && (await page.$eval('.ing.done', (e) => e.textContent)).includes(start[0].split(' ').pop().slice(0, 4)), 'the tick stayed with its line');
  await page.locator('.step .seg').scrollIntoViewIfNeeded();
  await page.click('.step .seg [data-alt="1"]');
  ok((await page.$eval('.step .seg', (s) => s.closest('.step').textContent)).includes('roast it'), 'A/B switch shows the other way');
  await shot('28-alternative');
  // crossing off steps: folds to one line, stays while the recipe is open, gone after closing it
  const openHeight = await page.$eval('.step:has(.seg)', (e) => e.offsetHeight);
  await page.click('.step:has(.seg) .num');
  await page.click('.steps .step:first-child .num');
  if (!(await page.$('.ing.done'))) await page.click('.ing .check');
  await page.waitForTimeout(500);
  const folded = await page.$eval('.step:has(.seg)', (e) => ({ h: e.offsetHeight, done: e.classList.contains('done'),
    line: getComputedStyle(e.querySelector('p')).textDecorationLine, seg: getComputedStyle(e.querySelector('.seg')).display }));
  ok(folded.done && folded.h < 60 && folded.h < openHeight && folded.line === 'line-through' && folded.seg === 'none', `a crossed-off step folds up ${openHeight} to ${folded.h}`);
  await shot('28b-steps-done');
  // a tap on a crossed-off step opens it again; swiping right crosses off, a short swipe or a scroll doesn't
  const step1 = '.steps .step:first-child';
  const isDone = () => page.$eval(step1, (e) => e.classList.contains('done'));
  await page.click(step1 + ' p');
  await page.waitForTimeout(350);
  ok(!(await isDone()), 'a tap on a crossed-off step opens it again');
  await page.click(step1 + ' p');
  await page.waitForTimeout(100);
  ok(!(await isDone()) && await page.$eval(step1, (e) => e.classList.contains('nudge')), 'a step without a place in the video: a tap shows how to swipe');
  await page.waitForTimeout(600);
  const spot = await page.$eval(step1 + ' p', (e) => { const b = e.getBoundingClientRect(); return { x: b.left + 20, y: b.top + 14 }; });
  await swipe(spot.x, spot.x + 50, spot.y, spot.y + 2);
  await page.waitForTimeout(450);
  ok(!(await isDone()), 'a short swipe does nothing');
  await swipe(8, 200, spot.y, spot.y + 2);
  await page.waitForTimeout(450);
  ok(!(await isDone()), 'a swipe from the left edge is the iPhone\'s own');
  await swipe(spot.x, spot.x + 160, spot.y, spot.y + 4);
  await page.waitForTimeout(450);
  ok(await isDone(), 'swiping right crosses a step off');
  await page.click(step1 + ' .num');
  await page.waitForTimeout(350);
  ok(!(await isDone()), 'and the number opens it again');
  const here = await page.evaluate(() => location.hash);
  // closing with a slow server: the library is there at once, not the recipe jumped to its top
  const slow = async (route) => { await new Promise((res) => setTimeout(res, 2000)); await route.continue(); };
  await page.route('**/api/recipes', slow);
  await page.click('[data-act="back"]');
  await page.waitForTimeout(300);
  ok((await page.$$('.library')).length === 1 && !(await page.$('.detail')), 'closing shows the library without waiting for the server');
  await page.waitForTimeout(2200);
  await page.unroute('**/api/recipes', slow);
  await page.evaluate((h) => { location.hash = h; }, here);
  await page.waitForSelector('.detail .step .seg');
  ok((await page.$$eval('.step.done, .ing.done', (e) => e.length)) === 0, 'closing the recipe resets ticked ingredients and steps');
  // the library comes back where it was scrolled to
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');
  await page.evaluate(() => window.scrollTo(0, 120));
  const libY = await page.evaluate(() => window.scrollY);
  await page.evaluate((h) => { location.hash = h; }, here);
  await page.waitForSelector('.detail .step .seg');
  await page.click('[data-act="back"]');
  await page.waitForTimeout(600);
  ok(Math.abs((await page.evaluate(() => window.scrollY)) - libY) < 3, `library scroll restored ${libY}`);
  // a filter is gone when the app is opened again
  await page.click('[data-chip]:not([data-chip=""])');
  ok(!!(await page.$('[data-chip]:not([data-chip=""])[aria-pressed="true"]')), 'a filter is on');
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await page.waitForTimeout(900);
  ok(!(await page.$('[data-chip]:not([data-chip=""])[aria-pressed="true"]')), 'coming back to the app clears the filters');
  await page.click('[data-chip]:not([data-chip=""])');
  await page.reload();
  await page.waitForSelector('.pl-row');
  ok(!(await page.$('[data-chip]:not([data-chip=""])[aria-pressed="true"]')), 'a fresh start has no filters');
  await page.evaluate((h) => { location.hash = h; }, here);
  await page.waitForSelector('.detail .step .seg');
  // drawing the same recipe again keeps the place on the page
  await page.waitForTimeout(600);
  await page.evaluate(() => window.scrollTo(0, 400));
  const at = await page.evaluate(() => window.scrollY);
  await page.click('[data-act="more"]');
  await page.waitForTimeout(600);
  await page.click('[data-m="reset"]');
  await page.waitForTimeout(900);
  ok(at > 100 && Math.abs((await page.evaluate(() => window.scrollY)) - at) < 3, `the recipe stays where it was ${at}`);
  // a recipe that is gone (deleted meanwhile, tapped in the saved list) goes back to the library
  await page.evaluate(() => { location.hash = '#/r/nothere'; });
  await page.waitForSelector('.pl-row');
  ok(true, 'a missing recipe leads back to the library');
  ok((await page.evaluate(() => location.hash)) === '#/' && (await page.textContent('#toast')).includes('deleted'), 'and says it was deleted');
  { // opening the app: the saved list shows at once (even with an expired token), the server's list
    // replaces it right after, and there is no /settings call at start
    await page.waitForTimeout(500);
    const asked = [];
    const onReq = (q) => { if (q.url().includes('/api/recipes/settings')) asked.push(q.url()); };
    await page.addInitScript(() => {
      if (!sessionStorage.getItem('recipes.keepList')) return;
      window.__seen = new Set();
      window.__splash = false;
      new MutationObserver(() => {
        for (const e of document.querySelectorAll('.card-title')) window.__seen.add(e.textContent);
        if (document.querySelector('.splash')) window.__splash = true;
      }).observe(document, { childList: true, subtree: true });
    });
    await page.evaluate(() => {
      sessionStorage.setItem('recipes.keepList', '1');
      const c = JSON.parse(localStorage.getItem('recipes.list'));
      c.data.recipes.unshift({ ...c.data.recipes.find((r) => r.status === 'ready'), id: 'feedfeedfeed', title: 'Deleted meanwhile' });
      localStorage.setItem('recipes.list', JSON.stringify(c));
    });
    page.on('request', onReq);
    await page.goto('/recipes/');
    await page.waitForFunction(() => window.__seen?.has('Deleted meanwhile') && ![...document.querySelectorAll('.card-title')].some((e) => e.textContent === 'Deleted meanwhile'), null, { timeout: 10000 });
    ok(!(await page.evaluate(() => window.__splash)), 'the saved list shows at once, without the splash');
    ok(true, 'a recipe deleted meanwhile disappears after the refresh');
    await page.waitForTimeout(800);
    ok(!asked.length, `no /settings call at start ${asked}`);
    ok(!(await page.$('.splash')) && (await page.$$('.grid .card')).length > 0, 'the refreshed library stays on screen');
    page.off('request', onReq);
    await page.evaluate(() => sessionStorage.removeItem('recipes.keepList'));
  }
  // one timer pill per timer, kept while its clock runs
  await page.evaluate(() => localStorage.setItem('recipes.timerMode', '"app"'));
  // any recipe with a timer button
  const ids = await page.evaluate(async () => {
    const t = JSON.parse(localStorage.getItem('recipes.auth'));
    const token = await (await fetch('/auth/token', { method: 'POST', body: new URLSearchParams({ grant_type: 'refresh_token', refresh_token: t.refresh, client_id: location.origin + '/' }) })).json();
    const get = async (path) => (await fetch('/api/recipes' + path, { headers: { Authorization: 'Bearer ' + token.access_token } })).json();
    for (const r of (await get('')).recipes) {
      if (r.status === 'ready' && ((await get('/' + r.id)).steps || []).some((x) => (x.timers || []).length)) return r.id;
    }
    return null;
  });
  await page.evaluate((id) => { location.hash = '#/r/' + id; }, ids);
  await page.locator('.timer-chip').first().click();
  await page.evaluate(() => { window.pill = document.querySelector('.dock-pill'); window.was = window.pill.textContent; });
  await page.waitForTimeout(2300);
  const pill = await page.evaluate(() => ({ kept: document.querySelector('.dock-pill') === window.pill, was: window.was, now: window.pill.textContent }));
  ok(pill.kept && pill.was !== pill.now, `a timer counts down in place ${pill.was.trim()} to ${pill.now.trim()}`);
  await page.locator('.dock-pill').last().click();
  await page.evaluate(() => localStorage.removeItem('recipes.timerMode'));
  await page.evaluate((h) => { location.hash = h; }, here);
  await page.waitForSelector('.detail .step .seg');
  // offline with an expired token (this context starts each load with one): what was opened before still shows
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await page.waitForSelector('.detail .step');
  await page.waitForTimeout(800);
  await page.evaluate(() => { location.hash = '#/'; });
  await page.waitForSelector('.pl-row');
  await ctx.setOffline(true);
  await page.reload().catch(() => {});
  const list = await page.waitForSelector('.pl-row', { timeout: 8000 }).then(() => true, () => false);
  await page.evaluate((h) => { location.hash = h; }, here);
  const offline = list && await page.waitForSelector('.detail .step', { timeout: 8000 }).then(() => true, () => false);
  ok(offline, 'offline, the list and a recipe opened before still show after the token expired');
  await ctx.setOffline(false);
  await page.evaluate(() => { location.hash = '#/'; });
  await page.waitForSelector('.pl-row');
  await page.evaluate((h) => { location.hash = h; }, here);
  await page.waitForSelector('.detail .step .seg');
  await page.locator('.units').scrollIntoViewIfNeeded();
  await page.click('[data-units="original"]');
  ok((await page.$eval('#ings', (e) => e.querySelector('.qty').textContent)) === '1 cup', 'Original shows cups');
  await shot('29-original-units');
  await page.click('[data-units="metric"]');
  await page.click('[data-act="tips"]');
  await page.fill('#tips', 'Less salt next time');
  await page.click('#tips-save');
  await page.waitForFunction(() => document.querySelector('.notes-box').textContent.includes('Less salt'));
  await page.waitForTimeout(500);
  await page.locator('[data-act="tips"]').scrollIntoViewIfNeeded();
  await shot('30-tips');

  await page.click('[data-act="more"]');
  await page.waitForTimeout(600);
  await shot('31-menu');
  await page.click('[data-m="restore"]');
  await page.waitForTimeout(900);
  rec = await stored();
  ok(rec.restore === 'mine' && rec.steps.length === stepCount && rec.my_notes === 'Less salt next time', `original restored ${rec.restore}`);
  await page.evaluate(() => { location.hash = '#/'; });
  await page.waitForSelector('.pl-row');

  // "This week": add from the recipe page and from Shuffle, the grid with days left, remove, expiry
  const api_ = (path, method, body) => page.evaluate(async ([path, method, body]) => {
    const t = JSON.parse(localStorage.getItem('recipes.auth')).access;
    const res = await fetch('/api/recipes' + path, { method, headers: { Authorization: 'Bearer ' + t, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
    return res.ok ? res.json() : null;
  }, [path, method, body]);
  for (const x of (await api_('', 'GET')).recipes) if (x.week_until) await api_('/' + x.id, 'PATCH', { this_week: false });
  await page.reload();
  await page.waitForSelector('.pl-row');
  const weekSub = () => page.$eval('[data-pl="week"] .card-sub', (e) => e.textContent);
  const pressed = () => page.$eval('[data-act="week"]', (e) => e.getAttribute('aria-pressed'));
  ok((await weekSub()) === 'Nothing yet', 'This week starts empty');
  await page.click('[data-pl="week"]');
  await page.waitForSelector('.week .empty');
  await page.waitForTimeout(500);
  await shot('32-week-empty');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');

  await page.click('.grid .card >> nth=0');
  await page.waitForSelector('.detail [data-act="week"]');
  const first = await page.evaluate(() => location.hash.split('/').pop());
  await page.click('[data-act="week"]');
  await page.waitForSelector('[data-act="week"][aria-pressed="true"]');
  await page.waitForTimeout(500);
  ok(!!(await api_('/' + first, 'GET')).week_until, 'added from the recipe page, saved on the server');
  await shot('33-week-added');
  await page.click('[data-act="week"]');
  await page.waitForSelector('[data-act="week"][aria-pressed="false"]');
  ok((await api_('/' + first, 'GET')).week_until === null, 'tapping again removes it');
  await page.click('[data-act="week"]');
  await page.waitForSelector('[data-act="week"][aria-pressed="true"]');
  await page.evaluate(() => window.scrollTo(0, 900));
  await page.waitForTimeout(500);
  await shot('33b-week-recipe-scrolled');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');
  ok((await weekSub()) === '1 recipe', 'the tile counts it');

  await page.click('[data-pl="shuffle"]');
  await page.waitForSelector('.detail.shuffling [data-act="week"]');
  for (let i = 0; i < 5 && (await pressed()) === 'true'; i++) { await page.keyboard.press('ArrowRight'); await page.waitForTimeout(500); }
  const second = await page.$eval('.detail.shuffling', (c) => c.dataset.id);
  await page.click('[data-act="week"]');
  await page.waitForSelector('[data-act="week"][aria-pressed="true"]');
  await page.waitForTimeout(2800);
  ok(!!(await api_('/' + second, 'GET')).week_until && second !== first, 'added from Shuffle');
  await shot('34-week-shuffle');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');
  ok((await weekSub()) === '2 recipes', `the tile counts both ${await weekSub()}`);
  await shot('35-week-tile');

  await page.click('[data-pl="week"]');
  await page.waitForSelector('.week .card');
  await page.waitForTimeout(700);
  const subs = () => page.$$eval('.week .card-sub', (e) => e.map((x) => x.textContent));
  ok((await subs()).join() === '7 days left,7 days left', `days left on the cards ${await subs()}`);
  await shot('36-week-grid');
  await page.click(`.week .card[href="#/r/${first}"]`);
  await page.waitForSelector('.detail [data-act="week"][aria-pressed="true"]');
  await page.click('[data-act="week"]');
  await page.waitForSelector('[data-act="week"][aria-pressed="false"]');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.week .card');
  await page.waitForTimeout(500);
  ok((await subs()).length === 1, 'back on This week, the removed one is gone');
  // the phone's clock runs ahead: five and a half days later, then past the week
  const later = (days) => page.evaluate((ms) => { window.__now ||= Date.now.bind(Date); Date.now = () => window.__now() + ms; location.hash = '#/'; }, days * 864e5);
  const openWeek = async () => { await page.waitForSelector('.pl-row'); await page.click('[data-pl="week"]'); await page.waitForSelector('.week'); await page.waitForTimeout(500); };
  await later(5.5);
  await openWeek();
  ok((await subs()).join() === '2 days left', `counting down ${await subs()}`);
  await later(8);
  await page.waitForSelector('.pl-row');
  ok((await weekSub()) === 'Nothing yet', 'dropped off the tile after 7 days');
  await openWeek();
  ok(!(await page.$('.week .card')), 'and off the page');
  ok(!!(await api_('/' + second, 'GET')), 'the recipe itself is still there');
  await page.evaluate(() => { Date.now = window.__now; location.hash = '#/'; });
  await page.waitForSelector('.pl-row');

  { // cooked log: the button at the end of a recipe, Undo, the two playlists
  for (const x of (await api_('', 'GET')).recipes) {
    for (let d = x.last_cooked; d;) d = (await api_('/' + x.id, 'PATCH', { cooked: false, date: d })).last_cooked;
  }
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  const tileSub = (id) => page.$eval(`.pl-card[data-pl="${id}"] .card-sub`, (e) => e.textContent);
  const ready = (await api_('', 'GET')).recipes.filter((x) => x.status === 'ready').length;
  ok((await tileSub('untried')) === `${ready} recipes` && (await tileSub('awhile')) === 'Nothing yet', `nothing cooked yet: ${await tileSub('untried')}`);
  await page.click('.pl-card[data-pl="awhile"]');
  await page.waitForSelector('.playlist.awhile .empty');
  await page.waitForTimeout(500);
  await shot('42-awhile-empty');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');
  await page.click('.grid .card >> nth=0');
  await page.waitForSelector('.detail [data-act="cooked"]');
  const made1 = await page.evaluate(() => location.hash.split('/').pop());
  const button = () => page.$eval('[data-act="cooked"]', (e) => e.textContent);
  const line = () => page.$eval('.made-line', (e) => (e.hidden ? '' : e.textContent));
  const toEnd = async () => { await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(600); };
  ok((await button()) === 'Cooked it' && (await line()) === '', 'not made yet');
  await toEnd();
  await shot('43-cooked-button');
  await page.click('[data-act="cooked"]');
  await page.waitForSelector('[data-act="cooked"][aria-pressed="true"]');
  await page.waitForTimeout(400);
  ok((await button()) === 'Cooked todayUndo' && (await line()) === 'Last made today · once', `logged ${await line()}`);
  ok((await api_('/' + made1, 'GET')).times_cooked === 1, 'saved on the server');
  await shot('44-cooked-today');
  await page.click('[data-act="cooked"]');
  await page.waitForSelector('[data-act="cooked"][aria-pressed="false"]');
  ok((await api_('/' + made1, 'GET')).times_cooked === 0 && (await line()) === '', 'undo');
  // made before: three weeks ago, another one long ago, a third twice
  const day = (ago) => page.evaluate((n) => new Date(Date.now() - n * 864e5).toLocaleDateString('sv'), ago);
  const others = (await api_('', 'GET')).recipes.filter((x) => x.status === 'ready' && x.id !== made1);
  const [made2, made3] = [others[0].id, others[1].id];
  await api_('/' + made1, 'PATCH', { cooked: true, date: await day(21) });
  for (const ago of [200, 60]) await api_('/' + made2, 'PATCH', { cooked: true, date: await day(ago) });
  await api_('/' + made3, 'PATCH', { cooked: true, date: await day(120) });
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  ok((await tileSub('untried')) === `${ready - 3} recipes` && (await tileSub('awhile')) === '2 recipes', `tiles count ${await tileSub('untried')} / ${await tileSub('awhile')}`);
  ok((await page.$eval(`.grid .card[href="#/r/${made1}"] .card-made`, (e) => e.textContent)) === 'Made 3 weeks ago · 1×', 'the card says when and how often');
  await page.$eval(`.grid .card[href="#/r/${made1}"]`, (e) => e.scrollIntoView({ block: 'center' }));
  await page.waitForTimeout(800);
  await shot('45-library-made');
  await page.click(`.grid .card[href="#/r/${made1}"]`);
  await page.waitForSelector('.made-line:not([hidden])');
  await page.waitForTimeout(700);
  ok((await line()) === 'Last made 3 weeks ago · once' && (await button()) === 'Cooked it', `the page says it ${await line()}`);
  await shot('46-made-page');
  await toEnd();
  await shot('46b-made-bottom');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.$eval('.pl-row', (e) => { e.scrollLeft = e.scrollWidth; });
  await page.waitForTimeout(600);
  await shot('47-playlist-tiles');
  await page.click('.pl-card[data-pl="awhile"]');
  await page.waitForSelector('.playlist.awhile .card');
  await page.waitForTimeout(700);
  const order = await page.$$eval('.playlist .card', (c) => c.map((x) => x.getAttribute('href').split('/').pop()));
  ok(order.join() === [made3, made2].join(), `longest ago first, three weeks is too recent ${order}`);
  await shot('48-awhile');
  await page.click(`.playlist .card[href="#/r/${made3}"]`);
  await page.waitForSelector('.detail [data-act="cooked"]');
  await page.click('[data-act="cooked"]');
  await page.waitForSelector('[data-act="cooked"][aria-pressed="true"]');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.playlist.awhile');
  await page.waitForTimeout(500);
  ok((await page.$$('.playlist .card')).length === 1, 'made today: off Been a while');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');
  await page.click('.pl-card[data-pl="untried"]');
  await page.waitForSelector('.playlist.untried .card');
  await page.waitForTimeout(700);
  ok((await page.$$('.playlist .card')).length === ready - 3 && !(await page.$(`.playlist .card[href="#/r/${made1}"]`)), 'Not tried yet leaves out what was made');
  await shot('49-untried');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');

  }

  // ingredient search, pantry staples and "Check this", on two recipes made for it
  const made = async (title, lines, servings, steps) => {
    const id = (await api_('', 'POST', { text: title + ' is a test recipe with enough words to be read by the fake AI', force: true })).id;
    for (let i = 0; i < 60 && (await api_('/' + id, 'GET')).status !== 'ready'; i++) await page.waitForTimeout(500);
    await api_('/' + id, 'PATCH', { title, servings, ingredient_groups: [{ items: lines.map((line) => ({ line })) }], steps: steps.map((text) => ({ text })) });
    return id;
  };
  const green = await made('Green rice bowl', ['200 g tofu', '100 g spinach', '150 g basmati rice', '1 tsp salt', 'black pepper to taste', '1 red bell pepper', '2 tbsp olive oil'], 2, ['Cook the rice.']);
  const bare = await made('Mystery noodles', ['noodles', '100 g spinach'], null, []);
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  await page.click('[data-act="search"]');
  const cards = () => page.$$eval('.grid .card', (c) => c.map((x) => [x.querySelector('.card-title').textContent, x.querySelector('.card-sub').textContent]));
  await page.fill('#q', 'tofu, spinach, rice');
  await page.waitForTimeout(500);
  const found = await cards();
  ok(found[0][0] === 'Green rice bowl' && found[0][1].startsWith('3 of 3'), `most matches first ${JSON.stringify(found.slice(0, 3))}`);
  ok(found.some(([t, sub]) => t === 'Mystery noodles' && sub.startsWith('1 of 3')), 'and partly matching ones after it');
  await shot('37-search-ingredients');
  await page.fill('#q', 'spinach');
  await page.waitForTimeout(300);
  const one = await cards();
  ok(one.length >= 2 && one.every(([, sub]) => !sub.includes(' of ')), `one ingredient is found too ${one.length}`);
  await page.click('[data-act="close-search"]');

  // flagged on the card and the page; "It's fine" takes it away
  const flagged = (id) => page.$(`.card[href="#/r/${id}"] .flag`);
  ok(!!(await flagged(bare)) && !(await flagged(green)), 'only the incomplete recipe is flagged');
  await shot('38-check-library');
  await page.click(`.grid .card[href="#/r/${bare}"]`);
  await page.waitForSelector('#checkpanel');
  await page.waitForTimeout(600);
  const why = await page.$$eval('#checkpanel li', (l) => l.map((x) => x.textContent));
  ok(why.join(';') === 'No amount for noodles;No steps;No number of servings', `why ${why}`);
  await shot('39-check-recipe');
  await page.click('[data-act="check-ok"]');
  await page.waitForSelector('#checkpanel', { state: 'detached' });
  await page.click('[data-act="back"]');
  await page.waitForSelector('.grid .card');
  await page.waitForTimeout(500);
  ok(!(await flagged(bare)) && (await api_('/' + bare, 'GET')).check.length === 0, 'dismissed for good');

  // staples are listed but not selected; the list is edited in Settings
  const picked = async () => {
    await page.click('[data-act="shop"]');
    await page.waitForSelector('#shop');
    await page.waitForTimeout(600);
    return page.$$eval('#shop .ing:not(.done) .txt', (l) => l.map((x) => x.textContent));
  };
  await page.goto('/recipes/#/r/' + green);
  await page.waitForSelector('[data-act="shop"]');
  const off = await picked();
  ok(off.join(';') === '1 tsp salt;black pepper, to taste;2 tbsp olive oil', `staples unticked, bell pepper not ${off}`);
  await shot('40-shopping-staples');
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  await page.click('[data-act="settings"]');
  await page.waitForSelector('#staples');
  await page.waitForTimeout(500);
  await page.$eval('#staples', (e) => { e.value += '\ntofu'; e.scrollIntoView({ block: 'center' }); });
  await shot('41-settings-staples');
  await page.click('#staples-save');
  await page.waitForTimeout(600);
  ok((await api_('/staples', 'GET')).staples.includes('tofu'), 'staples saved from Settings');
  await page.goto('/recipes/#/r/' + green);
  await page.waitForSelector('[data-act="shop"]');
  ok((await picked()).join(';').includes('200 g tofu'), 'own staple is unticked too');
  await api_('/staples', 'POST', { staples: null });
  await api_('/' + bare, 'DELETE');
  await api_('/' + green, 'DELETE');
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');

  { // Albert Heijn: products for a recipe. The link is only read, never opened.
  await ctx.route(/ah\.nl/, (route) => { fails.push('ah.nl was opened'); route.abort(); });
  const fresh = await api_('', 'POST', { text: 'Noodle bowl is a test recipe with enough words to be read by the fake AI', force: true });
  for (let i = 0; i < 60 && (await api_('/' + fresh.id, 'GET')).status !== 'ready'; i++) await page.waitForTimeout(250);
  await page.evaluate(() => fetch('/api/services/fake_ai/ah_test?return_response', { method: 'POST', body: '{"forget_matches": true, "forget_pictures": true, "photos": {"900036": "FOUND", "900015": "FOUND2", "900032": "FOUND3"}}',
    headers: { Authorization: 'Bearer ' + JSON.parse(localStorage.getItem('recipes.auth')).access, 'Content-Type': 'application/json' } }));
  const L = (line) => ({ line });
  await api_('/' + fresh.id, 'PATCH', { title: 'Noodle bowl', servings: 4, ingredient_groups: [
    { name: null, items: ['500 g chicken thighs', '2 cloves garlic', '400 ml coconut milk', '2 onions', '1 red onion', '1 tsp chili flakes', '1 bunch thai basil', '1 tsp salt', '200 g unicorn steak'].map(L) },
    { name: 'Per bowl', items: ['100 g fresh noodles', '1 egg'].map(L) }] });
  await page.goto('/recipes/#/r/' + fresh.id);
  await page.waitForSelector('[data-act="shop"]');
  await page.click('[data-star="4"]'); // changes the recipe's "updated": the products still open
  await page.waitForTimeout(1200);
  await page.click('[data-ing] >> nth=5'); // chili flakes: got it
  await page.click('[data-act="shop"]');
  await page.waitForSelector('#shop-ah');
  await page.waitForTimeout(600);
  ok((await page.$$eval('#shop .ing:not(.done) .txt', (l) => l.map((x) => x.textContent))).join(';') === '1 tsp chili flakes;1 tsp salt', 'AH: the same ticks as before');
  ok((await page.$$eval('#shop-pick .actions .btn', (l) => l.map((x) => x.textContent))).join(';') === 'Choose AH products;Add to Home Assistant list', 'AH: two actions');
  await page.$eval('.sheet', (s) => s.scrollTo(0, 9999));
  await shot('56-ah-1-list');
  // pictures: one that loads late, some broken, the rest gets icons. Invented, and answered here.
  const PIC = (name) => `https://static.ah.nl/dam/product/AHI_TEST_${name}?fileType=binary`;
  const pack = (w, h, c) => `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="${w}" height="${h}" rx="30" fill="${c}"/><rect x="${w * 0.15}" y="${h * 0.4}" width="${w * 0.7}" height="${h * 0.25}" fill="#fff"/></svg>`;
  const asked = [];
  let slow;
  const late = new Promise((r) => { slow = r; });
  const answer = async (route) => {
    const u = route.request().url();
    asked.push([u, route.request().headers().referer]);
    if (u.includes('BROKEN')) return route.fulfill({ status: 404, body: '' });
    if (u.includes('LATE')) await late;
    return route.fulfill({ contentType: 'image/svg+xml', body: u.includes('WIDE') ? pack(800, 300, '#c23') : pack(300, 800, '#2a7d4f') });
  };
  await ctx.route(/static\.ah\.nl/, answer);
  const imported = await page.evaluate((pictures) => fetch('/api/services/recipes/set_ah_pictures?return_response', { method: 'POST', body: JSON.stringify({ pictures }),
    headers: { Authorization: 'Bearer ' + JSON.parse(localStorage.getItem('recipes.auth')).access, 'Content-Type': 'application/json' } }).then((r) => r.json()),
  { wi900010: PIC('LATE'), wi900006: PIC('BROKEN'), wi900014: PIC('TALL'), wi900013: PIC('WIDE'), wi900032: PIC('BROKEN2') });
  ok(imported.service_response?.total === 5, `AH: pictures imported ${JSON.stringify(imported)}`);
  await page.click('#shop-ah');
  await page.waitForSelector('#ah .ah-item');
  const tops = () => page.$$eval('#ah .ah-item', (l) => l.map((x) => Math.round(x.getBoundingClientRect().top)).join());
  // links Albert Heijn (a pretend one) gave after drawing: the tile fills in, nothing else changes
  const found = page.locator('#ah .ah-item', { hasText: 'Verse noedels' }).locator('.ah-tile.photo img');
  const placed = await tops();
  const tileOf = (name) => page.locator('#ah .ah-item', { hasText: name }).first().locator('.ah-tile').evaluate((t) => ({
    photo: t.classList.contains('photo'), img: !!t.querySelector('img')?.naturalWidth, icon: getComputedStyle(t.querySelector('svg')).visibility, w: t.offsetWidth, h: t.offsetHeight }));
  await found.waitFor();
  await page.waitForFunction(() => document.querySelectorAll('#ah .ah-tile img').length === 3); // the broken one is gone
  ok((await tops()) === placed && (await found.getAttribute('src')).includes('AHI_TEST_FOUND?'), 'AH: a photo found later fills its tile, nothing moves');
  // the stepper while a picture is still coming: packs and focus stay when it arrives
  const chicken = page.locator('#ah .ah-item', { hasText: 'Kipdijfilet' });
  const packs = async () => Number(await chicken.locator('.stepper span').textContent());
  const start = await packs(), checked = await chicken.locator('.ah-check').count();
  await chicken.locator('[data-a="more"]').click();
  const moved = await tops(); // "Check" goes once you set the packs yourself
  slow();
  await page.waitForFunction(() => [...document.querySelectorAll('#ah .ah-tile img')].every((i) => i.naturalWidth));
  ok((checked || moved === placed) && (await tops()) === moved && (await packs()) === start + 1 && await page.evaluate(() => document.activeElement?.dataset.a === 'more'), 'AH: a late or broken picture moves nothing, packs and focus stay');
  await chicken.locator('[data-a="less"]').click();
  const looks = [await tileOf('Kipdijfilet'), await tileOf('Knoflook'), await tileOf('Gele uien')];
  const noPhoto = { photo: false, img: false, icon: 'visible', w: 76, h: 76 };
  ok(JSON.stringify(looks) === JSON.stringify([{ photo: true, img: true, icon: 'hidden', w: 76, h: 76 }, noPhoto, noPhoto]), `AH: photo, broken photo and icon ${JSON.stringify(looks)}`);
  const attrs = await page.$$eval('#ah .ah-tile img', (l) => l.map((i) => [i.getAttribute('alt'), i.loading, i.referrerPolicy].join('|')));
  ok(attrs.every((a) => a === '|lazy|no-referrer') && asked.every(([, ref]) => !ref) && asked.filter(([u]) => u.includes('TEST_BROKEN?')).length === 1, `AH: lazy, no referrer, a broken one is asked for once ${attrs} ${asked.length}`);
  await page.waitForTimeout(300);
  await shot('57-ah-2-products');
  const item = (name) => page.locator('#ah .ah-item', { hasText: name }).first();
  const href = () => page.$eval('#ah-open', (a) => [a.getAttribute('href'), a.target, a.rel]);
  const [url0, target, rel] = await href();
  ok(/^https:\/\/www\.ah\.nl\/mijnlijst\/add-multiple\?p=\d+:\d+(&p=\d+:\d+)+$/.test(url0) && target === '_blank' && rel === 'noopener', `AH: a real link ${url0}`);
  ok((await item('Verse noedels').textContent()).includes('100 g fresh noodles × 4 servings'), 'AH: per bowl counts per serving');
  ok((await item('Peterselie').textContent()).includes('Check is this the right product?'), 'AH: a substitute says Check');
  ok((await item('unicorn').textContent()).includes('No product found'), 'AH: without a product, apart');
  const total = () => page.$eval('.ah-total b', (b) => b.textContent);
  const before = await total();
  await item('Kokosmelk').locator('[data-a="more"]').click();
  ok((await total()) !== before && (await href())[0] !== url0, `AH: stepper changes total and link ${before} ${await total()}`);
  await page.$eval('.sheet', (s) => s.scrollTo(0, 9999));
  await page.waitForTimeout(200);
  await shot('58-ah-3-products-end');
  // another product: shortlist, search, and it stays chosen
  await item('Kokosmelk').locator('.ah-main').click();
  await page.waitForSelector('#ah-results button');
  await page.locator('#ah-results button', { hasText: 'light' }).locator('.ah-tile.photo').waitFor();
  ok(true, 'AH: photos in the shortlist too');
  await shot('59-ah-4-choose');
  await page.fill('#ah-q', 'citroen');
  await page.waitForFunction(() => document.querySelector('#ah-results button b')?.textContent === 'Proef Citroen');
  await page.waitForFunction(() => document.querySelector('#ah-results .ah-tile') && !document.querySelector('#ah-results img')); // its picture is broken
  ok(await page.$eval('#ah-results .ah-tile', (t) => t.offsetWidth === 92 && t.offsetHeight === 92 && !t.classList.contains('photo')), 'AH: bigger tiles, and an icon for a broken picture, in the search');
  await shot('60-ah-5-search');
  await page.fill('#ah-q', '');
  await page.locator('#ah-results button', { hasText: 'light' }).click();
  await page.waitForSelector('#ah .ah-total');
  ok((await item('Kokosmelk light').textContent()).includes('400 ml coconut milk'), 'AH: another product chosen');
  await item('Knoflook').locator('.ah-main').click();
  await page.click('.ah-none button');
  await page.waitForSelector('#ah .ah-total');
  ok((await item('garlic').textContent()).includes('Not at AH'), 'AH: not at AH');
  let sent = null;
  await page.route('**/shopping', (route) => { sent = JSON.parse(route.request().postData()).items; route.fulfill({ json: { ok: true, added: sent.length } }); });
  await page.click('[data-a="rest"]');
  await page.waitForTimeout(300);
  ok(sent?.length === 2 && sent[0] === '2 cloves garlic' && sent[1] === '200 g unicorn steak', `AH: only the rest goes to Home Assistant ${sent}`);
  await page.unroute('**/shopping');
  await page.click('[data-a="back"]');
  ok((await page.$$eval('#shop .ing:not(.done) .txt', (l) => l.map((x) => x.textContent))).join(';') === '1 tsp chili flakes;1 tsp salt', 'AH: back keeps the ticks');
  // landscape, on another device
  const wide = await browser.newContext({ viewport: { width: 1180, height: 760 }, colorScheme: 'dark', baseURL: BASE });
  await wide.route(/ah\.nl/, (route) => { fails.push('ah.nl was opened'); route.abort(); });
  await wide.route(/static\.ah\.nl/, answer);
  await wide.addInitScript((r) => localStorage.setItem('recipes.auth', JSON.stringify({ access: 'x', refresh: r, exp: 0 })), refresh);
  const wp = await wide.newPage();
  wp.on('pageerror', (e) => errors.push(String(e)));
  await wp.goto('/recipes/#/r/' + fresh.id);
  await wp.click('[data-act="shop"]');
  await wp.waitForTimeout(700);
  await wp.screenshot({ path: path.join(out, '61-ah-landscape-list.png') });
  await wp.click('#shop-ah');
  await wp.waitForSelector('#ah .ah-item');
  await wp.waitForFunction(() => document.querySelectorAll('#ah .ah-tile img').length === 3 && [...document.querySelectorAll('#ah .ah-tile img')].every((i) => i.naturalWidth));
  ok(await wp.$$eval('#ah .ah-tile', (l) => l.length > 5 && l.every((t) => t.offsetWidth === 76 && t.offsetHeight === 76)), 'AH: tiles on the wide screen');
  await wp.waitForTimeout(400);
  await wp.screenshot({ path: path.join(out, '62-ah-landscape-products.png') });
  ok((await wp.$eval('#ah-open', (a) => a.href)).startsWith('https://www.ah.nl/mijnlijst/add-multiple?p='), 'AH: the same link on a laptop');
  ok((await wp.locator('#ah .ah-item', { hasText: 'Kokosmelk light' }).count()) === 1, 'AH: the choice is there on another device');
  await wide.close();
  await api_('/' + fresh.id, 'DELETE');
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  }

  { // your own collections: made and filled from the recipe page, a tile each, rename, delete
  for (const c of (await api_('/collections', 'GET')).collections) await api_('/collections/' + c.id, 'DELETE');
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  await page.click('.grid .card >> nth=0');
  await page.waitForSelector('.detail [data-act="collect"]');
  const rid = await page.evaluate(() => location.hash.split('/').pop());
  const chip = () => page.$eval('[data-act="collect"]', (e) => e.textContent);
  const rows = () => page.$$eval('#colls [data-c]', (b) => b.map((x) => `${x.textContent}:${x.getAttribute('aria-pressed')}`).join());
  const rowsAre = (want) => page.waitForFunction((w) => [...document.querySelectorAll('#colls [data-c]')].map((x) => `${x.textContent}:${x.getAttribute('aria-pressed')}`).join() === w, want).catch(() => {});
  ok((await chip()) === 'Add to collection', 'in no collection yet');
  await page.waitForTimeout(600);
  await shot('43-collection-button');
  await page.click('[data-act="collect"]');
  await page.waitForSelector('#coll-new');
  await page.fill('#coll-new', 'Guests');
  await page.click('#coll-add');
  await rowsAre('Guests:true');
  await page.fill('#coll-new', 'Meal prep');
  await page.press('#coll-new', 'Enter');
  await rowsAre('Guests:true,Meal prep:true');
  ok((await rows()) === 'Guests:true,Meal prep:true' && (await chip()) === 'Guests · Meal prep', `made and added from the recipe: ${await chip()}`);
  await page.click('#colls [data-c] >> nth=1');
  await rowsAre('Guests:true,Meal prep:false');
  ok((await chip()) === 'Guests' && (await api_('/' + rid, 'GET')).collections.length === 1, 'taken out again, saved on the server');
  await page.waitForTimeout(600);
  await shot('44-collection-sheet');
  await page.mouse.click(10, 40); // the backdrop
  await page.waitForTimeout(500);
  await shot('45-collection-recipe');
  await page.click('[data-act="back"]');
  await page.waitForSelector('.pl-row');
  const titles = () => page.$$eval('.pl-row .card-title', (e) => e.map((x) => x.textContent).join());
  ok((await titles()) === 'Shuffle,This week,Not tried yet,Been a while,Guests,Meal prep', `a tile per collection ${await titles()}`);
  await page.$eval('.pl-row', (r) => { r.scrollIntoView({ block: 'center' }); r.scrollLeft = r.scrollWidth; });
  await page.waitForTimeout(500);
  await shot('46-collection-tiles');
  const gid = (await api_('/collections', 'GET')).collections[0].id;
  await page.click(`.pl-card[data-pl="${gid}"]`);
  await page.waitForSelector('.playlist .card');
  ok((await page.$$('.playlist .card')).length === 1 && !!(await page.$(`.playlist .card[href="#/r/${rid}"]`)), 'its page shows the recipe');
  await page.waitForTimeout(500);
  await shot('47-collection-page');
  await page.reload();
  await page.waitForSelector('.playlist .card');
  ok((await page.$eval('.playlist .large-title', (e) => e.textContent)) === 'Guests', 'the page survives a reload');
  await page.click('[data-act="coll-more"]');
  await page.waitForTimeout(600);
  await shot('48-collection-menu');
  await page.click('[data-m="rename"]');
  await page.fill('#coll-name', 'Friends over');
  await page.click('#coll-save');
  await page.waitForFunction(() => document.querySelector('.playlist .large-title').textContent === 'Friends over');
  ok((await api_('/collections', 'GET')).collections[0].name === 'Friends over', 'renamed');
  await page.waitForTimeout(500);
  await page.click('[data-act="coll-more"]');
  await page.waitForTimeout(600);
  await page.click('[data-m="delete"]'); // the confirm is accepted
  await page.waitForSelector('.library .pl-row');
  ok((await titles()) === 'Shuffle,This week,Not tried yet,Been a while,Meal prep', `deleted ${await titles()}`);
  ok((await api_('/' + rid, 'GET')).collections.length === 0, 'and the recipe stays');
  ok((await page.$eval('.pl-card[data-pl^="c-"] .card-sub', (e) => e.textContent)) === 'Empty', 'an empty collection says so');
  await page.click('.pl-card[data-pl^="c-"]');
  await page.waitForSelector('.playlist .empty');
  await page.waitForTimeout(500);
  await shot('49-collection-empty');
  await page.goto('/recipes/#/pl/' + gid);
  await page.reload();
  await page.waitForSelector('.library .pl-row');
  ok(true, 'a deleted collection opens the library');
  for (const c of (await api_('/collections', 'GET')).collections) await api_('/collections/' + c.id, 'DELETE');
  await page.goto('/recipes/');
  await page.waitForSelector('.grid .card');
  }

  // wide screen: developer sidebar next to the recipe
  const wide = await browser.newContext({ viewport: { width: 1280, height: 860 }, colorScheme: 'dark', baseURL: BASE });
  await wide.addInitScript((r) => localStorage.setItem('recipes.auth', JSON.stringify({ access: 'x', refresh: r, exp: 0 })), refresh);
  await wide.addInitScript(freshList);
  await watchButtons(wide);
  const wp = await wide.newPage();
  wp.on('pageerror', (e) => errors.push(String(e)));
  await wp.goto('/recipes/');
  await wp.waitForSelector('.grid .card');
  ok((await wp.$$('.pl-row .pl-card')).length === 4, 'playlist row on the wide screen');
  await wp.screenshot({ path: path.join(out, '9-wide-library.png') });
  await wp.locator('.card:has(.badge)').first().click();
  await wp.waitForSelector('.dev-panel #dev-run');
  await wp.waitForTimeout(600);
  const side = await wp.evaluate(() => [Math.round(document.querySelector('.detail').getBoundingClientRect().right), Math.round(document.querySelector('.dev-panel').getBoundingClientRect().left)]);
  ok(side[0] <= side[1], `sidebar sits next to the recipe ${side}`);
  await wp.screenshot({ path: path.join(out, '10-wide-developer.png') });
  await wp.click('[data-act="more"]');
  await wp.waitForTimeout(600);
  await wp.screenshot({ path: path.join(out, '11-wide-sheet.png') });

  // landscape: recipe left, video right; without a video the ingredients are on the right
  const videoHash = await wp.evaluate(() => location.hash);
  await wp.keyboard.press('Escape');
  const box = (p, sel) => p.$eval(sel, (e) => { const r = e.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height) }; });
  const plain = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: 'dark', baseURL: BASE });
  await plain.addInitScript((r) => { localStorage.setItem('recipes.auth', JSON.stringify({ access: 'x', refresh: r, exp: 0 })); localStorage.setItem('recipes.dev', 'false'); }, refresh);
  await plain.addInitScript(freshList);
  await watchButtons(plain);
  const lp = await plain.newPage();
  lp.on('pageerror', (e) => errors.push(String(e)));
  await lp.goto('/recipes/');
  await lp.waitForSelector('.grid .card');
  // read the video recipe again with the classic fake AI, so it has a "Get ready first" list
  await lp.evaluate(async (id) => {
    const t = JSON.parse(localStorage.getItem('recipes.auth')).access, headers = { Authorization: 'Bearer ' + t, 'Content-Type': 'application/json' };
    await fetch(`/api/recipes/${id}/retry`, { method: 'POST', headers });
    for (let i = 0; i < 60; i++) {
      await new Promise((ok) => setTimeout(ok, 1000));
      const r = await (await fetch('/api/recipes/' + id, { headers })).json();
      if (r.status === 'ready' && (r.prep || []).length) return;
    }
  }, videoHash.split('/').pop());
  await lp.goto('/recipes/' + videoHash);
  await lp.waitForSelector('#vid');
  await lp.waitForTimeout(900);
  let hero = await box(lp, '#hero'), head = await box(lp, '.detail > .head'), more = await box(lp, '[data-act="more"]');
  ok(hero.r === 1280 && hero.t === 0 && hero.h === 800 && head.r <= hero.l && more.r <= hero.l, `video fills the right side, recipe and buttons left ${JSON.stringify({ hero, head, more })}`);
  ok(await lp.$eval('#full', (b) => getComputedStyle(b).display) === 'none', 'no full screen button in landscape');
  await lp.screenshot({ path: path.join(out, '50-landscape.png') });
  await lp.mouse.click(hero.l + hero.w / 2, 300);
  await lp.waitForTimeout(600);
  await lp.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await lp.waitForTimeout(600);
  hero = await box(lp, '#hero');
  ok(hero.t === 0 && hero.h === 800 && await lp.$eval('#vid', (v) => !v.paused), 'video stays in view and keeps playing while reading on');
  await lp.screenshot({ path: path.join(out, '51-landscape-scrolled.png') });
  await lp.click('.jump-ings.show');
  await lp.waitForTimeout(900);
  ok((await box(lp, '.ing-block')).t >= 0 && (await box(lp, '.ing-block')).t < 120, 'Ingredients button jumps back up');

  {
  // a step's part of the video: tap the step, it plays that part and pauses; a tap on the video goes on
  // (the parts are put in by the page itself: the service worker's requests can't be intercepted)
  const withClips = (id) => {
    const real = window.fetch;
    window.fetch = async (...args) => {
      const res = await real(...args);
      if (new URL(args[0]?.url || args[0], location.href).pathname !== '/api/recipes/' + id) return res;
      const body = await res.json();
      if (body.steps?.length > 2) { delete body.steps[0].clip; body.steps[1].clip = { start: 1, end: 2.2 }; body.steps[2].clip = { start: 2.5, end: 3.4 }; }
      return new Response(JSON.stringify(body), { status: res.status, headers: { 'Content-Type': 'application/json' } });
    };
  };
  const film = (p) => p.$eval('#vid', (v) => ({ t: v.currentTime, playing: !v.paused, bottom: Math.round(v.getBoundingClientRect().bottom) }));
  const paused = (p) => p.waitForFunction(() => document.querySelector('#vid').paused, null, { timeout: 6000 }).then(() => true, () => false);
  const tp = await ctx.newPage(); // the phone, upright
  tp.on('pageerror', (e) => errors.push(String(e)));
  await tp.addInitScript(withClips, videoHash.split('/').pop());
  await tp.goto('/recipes/' + videoHash);
  await tp.waitForSelector('.step .at');
  ok((await tp.$$eval('.step .at', (b) => b.map((x) => x.textContent.trim()))).join() === '0:01,0:03', 'steps in the video show their time, the others none');
  await tp.waitForTimeout(600);
  await tp.locator('ol.steps').evaluate((e) => window.scrollTo(0, e.getBoundingClientRect().top + scrollY - 200));
  await tp.waitForTimeout(400);
  const hidden0 = (await film(tp)).bottom;
  await tp.screenshot({ path: path.join(out, '56-step-times.png') });
  await tp.tap('.step:nth-child(2) p');
  await tp.waitForTimeout(700);
  let now = await film(tp);
  ok(hidden0 < 0 && now.playing && now.t >= 1 && now.t < 2.3 && await tp.evaluate(() => scrollY) < 5, `a tap on a step jumps to the top and plays its part ${hidden0} ${JSON.stringify(now)}`);
  ok(await tp.$eval('.step:nth-child(2)', (e) => e.classList.contains('playing')), 'the step that plays is marked');
  ok(await paused(tp), 'the video pauses at the end of the part');
  now = await film(tp);
  ok(now.t >= 2.2 && now.t < 2.8 && !(await tp.$('.step.playing')), `paused at the end, not at the start of the video ${now.t}`);
  await tp.tap('#hero', { position: { x: 196, y: 250 } });
  await tp.waitForTimeout(700);
  const on = await film(tp);
  ok(on.playing && on.t > now.t + 0.3, `a tap on the video goes on from there ${on.t}`);
  await tp.close();
  await lp.addInitScript(withClips, videoHash.split('/').pop());
  await lp.reload();
  await lp.waitForSelector('.step .at');
  await lp.waitForTimeout(700);
  await lp.locator('.step:nth-child(3)').scrollIntoViewIfNeeded();
  await lp.waitForTimeout(300);
  const wasY = await lp.evaluate(() => scrollY);
  await lp.click('.step:nth-child(3) .at');
  await lp.waitForTimeout(400);
  now = await film(lp);
  ok(now.playing && now.t >= 2.5 && Math.abs(await lp.evaluate(() => scrollY) - wasY) < 2, `landscape: plays without scrolling ${JSON.stringify(now)}`);
  await lp.screenshot({ path: path.join(out, '57-landscape-step.png') });
  ok(await paused(lp), 'and pauses there too');
  const drag = await lp.$eval('.step:nth-child(1) p', (e) => { const b = e.getBoundingClientRect(); return { x: b.left + 30, y: b.top + 12 }; });
  await lp.mouse.move(drag.x, drag.y);
  await lp.mouse.down();
  await lp.mouse.move(drag.x + 75, drag.y + 2, { steps: 6 });
  await lp.screenshot({ path: path.join(out, '58-landscape-swipe.png') });
  await lp.mouse.move(drag.x + 150, drag.y + 3, { steps: 6 });
  await lp.mouse.up();
  await lp.waitForTimeout(400);
  ok(await lp.$eval('.step:nth-child(1)', (e) => e.classList.contains('done')), 'the mouse can swipe a step as well');
  }

  // Get ready first: a pop-up with ticks, above step 1, amounts follow the servings
  await lp.click('[data-act="prep"]');
  await lp.waitForTimeout(700);
  ok((await lp.$$('#prep .ing')).length === 2, 'get ready list opens');
  ok(/chicken thighs \(500 g\)/.test(await lp.textContent('#prep')), 'get ready shows the amount');
  await lp.click('#prep .ing');
  await lp.screenshot({ path: path.join(out, '52-get-ready.png') });
  await lp.mouse.click(20, 400);
  await lp.waitForTimeout(500);
  await lp.click('[data-act="prep"]');
  await lp.waitForTimeout(700);
  ok((await lp.$$('#prep .ing.done')).length === 1, 'get ready ticks are kept while the recipe is open');
  await lp.mouse.click(20, 400);
  await lp.waitForTimeout(500);

  // turned upright again: the ordinary page
  await lp.setViewportSize({ width: 800, height: 1100 });
  await lp.evaluate(() => window.scrollTo(0, 0));
  await lp.waitForTimeout(500);
  hero = await box(lp, '#hero');
  ok(hero.l === 0 && hero.w === 800, `portrait: video on top again ${JSON.stringify(hero)}`);

  // iPhone on its side
  await lp.setViewportSize({ width: 852, height: 393 });
  await lp.waitForTimeout(500);
  hero = await box(lp, '#hero');
  ok(hero.r === 852 && hero.h === 393 && hero.w >= 220 && hero.w < 400, `phone sideways ${JSON.stringify(hero)}`);
  await lp.screenshot({ path: path.join(out, '53-phone-landscape.png') });

  // without a video
  await lp.setViewportSize({ width: 1280, height: 800 });
  await lp.goto('/recipes/');
  await lp.waitForSelector('.grid .card');
  await lp.locator('.card:not(:has(.badge))').filter({ hasText: 'Test Dish' }).first().click();
  await lp.waitForSelector('.detail.with-ings .ing-block');
  await lp.waitForTimeout(900);
  const col = await box(lp, '.ing-block'), steps = await box(lp, 'ol.steps');
  ok(col.r === 1280 && col.t === 0 && col.h === 800 && steps.r <= col.l, `no video: ingredients on the right ${JSON.stringify({ col, steps })}`);
  await lp.screenshot({ path: path.join(out, '54-landscape-no-video.png') });

  // a shuffle session in landscape: same two columns, arrow keys go on
  await lp.goto('/recipes/');
  await lp.waitForSelector('.grid .card');
  await lp.locator('.pl-row .pl-card').first().click();
  await lp.waitForSelector('.detail.shuffling .title');
  for (let i = 0; i < 3; i++) {
    await lp.waitForTimeout(900);
    const at = await lp.evaluate(() => {
      const side = document.querySelector('.detail.with-video .hero, .detail.with-ings .ing-block'), head = document.querySelector('.detail > .head');
      return side && [Math.round(side.getBoundingClientRect().right), Math.round(side.getBoundingClientRect().height), head.getBoundingClientRect().right <= side.getBoundingClientRect().left + 1];
    });
    ok(at && at[0] === 1280 && at[1] === 800 && at[2], `shuffle in landscape keeps the columns ${at}`);
    if (i === 0) await lp.screenshot({ path: path.join(out, '55-landscape-shuffle.png') });
    await lp.keyboard.press('ArrowRight');
  }

  ok(unnamed.size === 0, `usage: every button says what it counts as ${[...unnamed].join(' ')}`);
  for (const c of [ctx, wide, plain]) await c.close(); // or they send counts of their own meanwhile
  await fixCheck.run({ browser, BASE, refresh, out, ok, errors });
  await usageCheck.run({ browser, BASE, refresh, out, ok, errors });

  ok(errors.length === 0, `no page errors ${errors}`);
  await browser.close();
  console.log('Screenshots in', out);
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
