// The guided fixing of "Check this" (edit.js, suggest.py) on an emulated iPhone: accept, type, skip,
// fine, estimate, change your mind, close and go on, the full editor, a recipe changed meanwhile.
// Part of ui_check.js; on its own, against a dev HA with the fake AI:
//
//     node dev/ui_fix.js
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const { watchButtons } = require('./ui_usage');

async function run({ browser, BASE, refresh, out, ok, errors }) {
  const bare = new Set();
  const open = async (options) => {
    const context = await browser.newContext({ colorScheme: 'dark', baseURL: BASE, serviceWorkers: 'block', ...options });
    await watchButtons(context, bare);
    await context.addInitScript((r) => { localStorage.setItem('recipes.auth', JSON.stringify({ access: 'x', refresh: r, exp: 0 })); localStorage.setItem('recipes.dev', 'false'); }, refresh);
    const p = await context.newPage();
    p.on('pageerror', (e) => errors.push(String(e)));
    await p.goto('/recipes/');
    await p.waitForSelector('.large-title');
    return p;
  };
  const page = await open(devices['iPhone 15 Pro']);
  const api = (where, method = 'GET', body) => page.evaluate(async ([where, method, body]) => {
    const t = JSON.parse(localStorage.getItem('recipes.auth')).access;
    const res = await fetch('/api/recipes' + where, { method, headers: { Authorization: 'Bearer ' + t, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
    return res.ok ? res.json() : null;
  }, [where, method, body]);
  const shot = (n, p = page) => p.screenshot({ path: path.join(out, n + '.png') });

  const { id } = await api('', 'POST', { text: 'Smoky bean stew is a test recipe with enough words to be read by the fake AI', force: true });
  for (let i = 0; i < 60 && (await api('/' + id)).status !== 'ready'; i++) await page.waitForTimeout(250);
  const LINES = ['red lentils', 'smoked paprika', '12 tsp cumin', '2 onions', '1 l stock', '300 g kale', '1 can white beans'];
  const STEPS = ['Fry the onions with the cumin and smoked paprika.', 'Stir in the tomato paste and the lentils.', 'Bake at 180 °C (400 °F) until crisp.', 'Pour in the stock and simmer until soft.'];
  const reset = () => api('/' + id, 'PATCH', { title: 'Smoky Bean Stew', servings: 4, ingredient_groups: [{ items: LINES.map((line) => ({ line })) }], steps: STEPS.map((text) => ({ text })) });
  await reset();
  const show = async (p = page) => {
    await p.goto('/recipes/#/');
    await p.goto('/recipes/#/r/' + id);
    await p.waitForSelector('#checkpanel');
    await p.waitForTimeout(500);
  };
  const what = () => page.$eval('#fx .fx-what', (e) => e.textContent);
  const at = () => page.$eval('#fx .fx-top b', (e) => e.textContent);
  const go = (name) => page.click(`#fx [data-go="${name}"]`);
  const start = async () => { await page.click('[data-act="fix"]'); await page.waitForSelector('#fx .fx-what, #fx .fx-rows'); await page.waitForTimeout(500); };
  const items = (r) => r.ingredient_groups[0].items.map((i) => [i.qty, i.unit, i.name].filter((x) => x != null).join(' '));

  await show();
  const before = await api('/' + id);
  ok((await page.textContent('[data-act="fix"]')) === 'Fix 6 things', `fix: the button counts them ${await page.textContent('[data-act="fix"]')}`);
  await shot('70-check-panel');

  // no amount: the keyboard is ready, the name stays behind what is typed
  await start();
  ok(await at() === '1 of 6' && await what() === 'red lentils', 'fix: the first one');
  ok(await page.evaluate(() => document.activeElement.matches('[data-fx]')), 'fix: ready to type');
  await page.keyboard.type('200 g');
  await page.waitForFunction(() => /200\s*g/.test(document.querySelector('.fx-reads').textContent));
  ok(await page.$eval('#fx [data-fx]', (e) => e.value) === '200 g red lentils', 'fix: typed in front of the name');
  await page.waitForTimeout(400);
  await shot('71-fix-type');
  await page.keyboard.press('Enter');
  ok(await what() === 'smoked paprika', 'fix: Return goes on');

  // the estimate only comes when asked, and says what it is
  ok(!(await page.$('#fx .fx-guess')), 'fix: no estimate by itself');
  await page.click('#fx [data-ask]');
  await page.waitForSelector('#fx .fx-guess');
  await page.waitForTimeout(300);
  ok((await page.textContent('#fx .fx-idea')).includes('by the AI, not from the source'), 'fix: called an estimate');
  await shot('72-fix-estimate');
  await go('fine');

  // a suggestion that was worked out: one tap
  ok(await what() === '12 tsp cumin' && !(await page.evaluate(() => document.activeElement.matches('[data-fx]'))), 'fix: with a suggestion the keyboard stays away');
  await shot('73-fix-suggestion');
  await page.click('#fx [data-idea="0"]');

  // no step uses them: a new step, or change the last one
  ok(await what() === 'kale, white beans', `fix: together ${await what()}`);
  await shot('74-fix-unused');
  await page.click('#fx [data-tab="1"]');
  await page.fill('#fx [data-fx]', STEPS[3] + ' Stir in the kale and beans.');
  await go('next');

  // used, not listed
  ok(await what() === 'tomato paste' && (await page.textContent('#fx .fx-quote mark')) === 'tomato paste', 'fix: the step with the words marked');
  await shot('75-fix-unlisted');
  await go('next'); // Skip
  ok(await at() === '6 of 6', 'fix: skipped');
  await shot('76-fix-temperature');
  await page.click('#fx [data-idea="0"]');

  // the last screen: everything on one page, tap one to change it
  await page.waitForSelector('#fx .fx-rows');
  await page.waitForTimeout(300);
  ok((await page.textContent('#fx [data-go="save"]')) === 'Save 4 changes', `fix: ${await page.textContent('#fx [data-go="save"]')}`);
  await shot('77-fix-review');
  ok((await api('/' + id)).updated === before.updated, 'fix: nothing saved yet');
  await page.click('#fx [data-to="0"]');
  ok(await page.$eval('#fx [data-fx]', (e) => e.value) === '200 g red lentils', 'fix: a choice comes back');
  await page.fill('#fx [data-fx]', '250 g red lentils');
  await go('close');
  await page.waitForSelector('#fx .fx-rows');

  // dragged away or the app closed: goes on where it was
  await page.mouse.click(200, 40);
  await page.waitForTimeout(500);
  await show();
  await start();
  ok((await page.textContent('#fx [data-to="0"]')).includes('250 g red lentils'), 'fix: the choices are kept');
  await go('save');
  await page.waitForFunction(() => !document.querySelector('.sheet') && document.querySelector('#checkpanel'));
  let r = await api('/' + id);
  ok(items(r).slice(0, 3).join(';') === '250 g red lentils;smoked paprika;0.5 tsp cumin' && r.steps[3].text.endsWith('Stir in the kale and beans.') && r.steps[2].text.includes('200 °C (400 °F)') && r.steps.length === 4,
    `fix: saved ${items(r)} ${JSON.stringify(r.steps.map((s) => s.text))}`);
  ok(r.restore === 'original' && r.check.join() === 'Step 2 uses tomato paste, which is not in the list' && r.to_fix === 1, `fix: only what was skipped is left ${r.check}`);
  ok((await page.textContent('[data-act="fix"]')) === 'Fix it', 'fix: one left');
  await page.waitForTimeout(400);
  await shot('78-check-after');

  // adding it without an amount is not a new problem
  await start();
  await page.click('#fx [data-idea="0"]');
  await go('save');
  await page.waitForSelector('#checkpanel', { state: 'detached' });
  r = await api('/' + id);
  ok(items(r).at(-1) === 'tomato paste' && r.check.length === 0, `fix: added, all done ${r.check}`);

  // discard changes nothing
  await reset();
  await show();
  await start();
  await page.keyboard.type('1 kg');
  await go('close');
  await go('discard');
  await page.waitForTimeout(500);
  const same = await api('/' + id);
  ok(items(same)[0] === 'red lentils' && !(await page.evaluate((x) => localStorage.getItem('recipes.fix.' + x), id)), 'fix: discarded');

  // the full editor takes over what was done
  await start();
  await page.keyboard.type('1 kg');
  await go('full');
  await page.waitForSelector('.editor');
  await page.waitForTimeout(500);
  ok(await page.$eval('.editor [data-line]', (e) => e.value) === '1 kg red lentils', 'fix: the full editor goes on with it');
  page.once('dialog', (d) => d.accept());
  await page.click('.editor [data-act="cancel"]');
  await page.waitForSelector('#checkpanel');

  // changed on another device meanwhile: refused, nothing lost or overwritten
  await show();
  await start();
  await page.keyboard.type('200 g');
  await go('close');
  await page.waitForTimeout(1100); // "updated" is in seconds
  await api('/' + id, 'PATCH', { title: 'Changed elsewhere' });
  await go('save');
  await page.waitForFunction(() => /changed in the meantime/.test(document.querySelector('#toast').textContent));
  r = await api('/' + id);
  ok(r.title === 'Changed elsewhere' && items(r)[0] === 'red lentils', 'fix: a recipe changed meanwhile is not overwritten');
  await page.mouse.click(200, 40);
  await page.waitForTimeout(500);
  await page.click('[data-act="fix"]');
  await page.waitForFunction(() => !document.querySelector('.sheet') || document.querySelector('#fx .fx-what'));

  // wide screen
  const w = await open({ viewport: { width: 1280, height: 800 } });
  await show(w);
  await w.click('[data-act="fix"]');
  await w.waitForSelector('#fx .fx-what');
  await w.waitForTimeout(700);
  await shot('79-fix-wide', w);
  await w.context().close();

  ok(bare.size === 0, `fix: every button says what it counts as ${[...bare].join(' ')}`);
  await api('/' + id, 'DELETE');
  await page.context().close();
}

module.exports = { run };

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
