// Editing a recipe: title, servings, ingredients, steps, timers, alternatives (5A / 5B), tips
// and copying parts from another recipe. A classic script (no build step); app.js calls
// RecipeEditor(env) with the helpers it needs.
//
// Nothing is saved until Done. The draft is kept in localStorage, so leaving the app (or an
// accidental swipe back) does not lose it. Ingredients that were not touched are sent back as
// they were; only changed lines are read again by the server's parser.
window.RecipeEditor = (env) => {
  const { count, $, $$, esc, I, api, toast, openSheet, store, secondsLabel, unitLabel, itemHTML } = env;
  const LETTERS = "ABCDEFGH";
  const ICON_PASTE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><rect x="5" y="4.5" width="14" height="16.5" rx="2.5"/><path d="M9 4.5V3h6v1.5"/></svg>';

  let recipe = null, draft = null, initial = "", root = null, seq = 0, undoTimer = null;
  const key = () => "k" + Date.now().toString(36) + (++seq);

  // ---------------------------------------------------------------- the draft

  // An amount exactly as the parser reads it back ("1½", "0.33"), never rounded for display.
  function exact(q) {
    const whole = Math.floor(q), rest = q - whole;
    const frac = [[0.5, "½"], [0.25, "¼"], [0.75, "¾"], [0.333, "⅓"], [0.667, "⅔"], [0.125, "⅛"]].find(([v]) => Math.abs(rest - v) < 0.0006);
    if (frac) return (whole || "") + frac[1];
    return String(Math.round(q * 1000) / 1000);
  }
  function lineOf(it) {
    let amount = "";
    if (it.qty != null) amount = exact(it.qty) + (it.qty_max != null ? "–" + exact(it.qty_max) : "");
    const unit = it.unit ? unitLabel(it.unit, it.qty_max ?? it.qty) : "";
    return [amount, unit, it.name].filter(Boolean).join(" ") + (it.note ? ", " + it.note : "");
  }
  const newItem = (was = null) => ({ k: key(), was, line: was ? lineOf(was) : "", read: was });
  const newStep = (s = {}) => ({
    k: key(), text: s.text || "", tip: s.tip || "", label: s.label || "", alt: !!s.alt,
    timers: (s.timers || []).map((t) => ({ ...t })), manual: !!s.manual_timers, auto: false, uses: s.uses || [], clip: s.clip,
    orig: { text: s.text || "", timers: (s.timers || []).map((t) => ({ ...t })) },
  });

  function draftFrom(r) {
    return {
      base: r.updated, title: r.title || "", servings: r.servings || null, myTips: r.my_notes || "", sourceTips: r.source_notes || "",
      groups: (r.ingredient_groups || []).map((g) => ({ k: key(), name: g.name || "", items: g.items.map(newItem) })),
      steps: (r.steps || []).map(newStep),
    };
  }

  // What Done sends; also used to see whether anything changed.
  function payload(d) {
    return {
      title: d.title.trim(), servings: d.servings, ...(d.total ? { total_min: d.total } : {}), my_notes: d.myTips.trim(), source_notes: d.sourceTips.trim(),
      ingredient_groups: d.groups.map((g) => ({
        name: g.name.trim() || null,
        items: g.items.filter((i) => i.line.trim()).map((i) => (i.was && i.line === lineOf(i.was) ? i.was : { line: i.line.trim(), was: i.was })),
      })).filter((g) => g.items.length),
      steps: d.steps.filter((s) => s.text.trim()).map((s) => ({
        text: s.text.trim(), tip: s.tip.trim(), label: s.label.trim(), alt: s.alt,
        manual_timers: s.manual, uses: s.uses, clip: s.clip, ...(s.auto ? {} : { timers: s.timers }),
      })),
    };
  }
  const dirty = () => JSON.stringify(payload(draft)) !== initial;
  const draftKey = () => "draft." + recipe.id;
  // kept with the state it started from: it only comes back while the recipe is still that
  function remember() { if (dirty()) store.set(draftKey(), { draft, initial }); else forget(); }
  const forget = () => { try { localStorage.removeItem("recipes." + draftKey()); } catch { /* ignore */ } };

  // steps as blocks: an "alt" step belongs to the block of the step before it
  function blocks() {
    const out = [];
    draft.steps.forEach((s) => { if (s.alt && out.length) out.at(-1).push(s); else out.push([s]); });
    return out;
  }
  const findStep = (k) => draft.steps.find((s) => s.k === k);
  const findItem = (k) => { for (const g of draft.groups) { const i = g.items.find((x) => x.k === k); if (i) return [g, i]; } return []; };

  // ---------------------------------------------------------------- markup

  const remove = `<button data-use="?edit.remove-step" class="ed-del" data-del aria-label="Remove"><i></i></button>`;
  const grab = `<span class="ed-grab" aria-label="Drag to reorder" role="button">≡</span>`;
  const reads = (it) => !it.line.trim() ? "Type it like you would write it: 200 g tofu, cubed"
    : it.read ? "Shows as " + itemHTML(it.read) : "Reading…";
  const itemRow = (it) => `<div class="ed-row" data-item="${it.k}">${remove}<div class="ed-main">
      <input value="${esc(it.line)}" data-line enterkeyhint="next" autocomplete="off" aria-label="Ingredient">
      <div class="ed-reads">${reads(it)}</div></div>${grab}</div>`;
  const groupHTML = (g) => `<div class="ed-group" data-group="${g.k}">
      <div class="ed-ghead"><input value="${esc(g.name)}" placeholder="Section name (optional)" data-gname autocomplete="off" aria-label="Section name">
        <button data-use="edit.section-menu" data-gmenu aria-label="Section options">${I.more}</button></div>
      <div class="ed-list" data-items>${g.items.map(itemRow).join("")}</div>
      <button data-use="edit.add-ingredient" class="ed-add" data-act="additem">${I.plus}Add ingredient</button></div>`;

  const timerChips = (s) => s.timers.map((t, i) => `<button data-use="?edit.timer-change" class="ed-chip" data-timer="${i}">${I.timer}${esc(secondsLabel(t.seconds))}</button>`).join("");
  const stepChips = (s) => `${timerChips(s)}<button data-use="?edit.timer-add" class="ed-chip ghost" data-timer="new">+ Timer</button>
      ${s.showTip || s.tip ? "" : '<button data-use="edit.add-tip" class="ed-chip ghost" data-act="addtip">+ Tip</button>'}<button data-use="edit.add-alternative" class="ed-chip ghost" data-act="addalt">+ Alternative</button>`;
  const stepRow = (s, number, many, first) => `<div class="ed-row" data-step="${s.k}">${remove}<span class="ed-n">${number}</span><div class="ed-main">
      ${many ? `<label class="ed-name"><span>Name on the switch</span><input value="${esc(s.label)}" data-label placeholder="e.g. ${first ? "Oven" : "Air fryer"}" autocomplete="off" enterkeyhint="done" aria-label="Name of alternative ${number}">${I.pen}</label>` : ""}
      <textarea rows="1" data-text placeholder="What happens in this step?" aria-label="Step ${number}">${esc(s.text)}</textarea>
      ${s.showTip || s.tip ? `<div class="ed-tip"><span>My tip</span><textarea rows="1" data-tip placeholder="Something to remember here" aria-label="Tip">${esc(s.tip)}</textarea></div>` : ""}
      <div class="ed-chips">${stepChips(s)}</div></div>${first ? grab : '<span class="ed-grab off"></span>'}</div>`;
  const stepsHTML = () => blocks().map((b, i) => `<div class="ed-block">${b.map((s, j) =>
    stepRow(s, (i + 1) + (b.length > 1 ? LETTERS[j % 8] : ""), b.length > 1, j === 0)).join("")}</div>`).join("");

  function html() {
    return `<div class="ed-bar glass dense"><button data-use="?edit.cancel" class="ed-pill press" data-act="cancel">Cancel</button><b>Edit recipe</b><button data-use="?edit.done" class="ed-pill go press" data-act="done">Done</button></div>
      <div class="ed-body">
        <div class="ed-lbl">Title</div><input class="field" data-title value="${esc(draft.title)}" aria-label="Title" autocomplete="off">
        <div class="ed-serv"><span>Amounts are for</span><div class="stepper glass"><button data-use="edit.servings" data-run class="press" data-serv="-1" aria-label="Fewer servings">${I.minus}</button>
          <span id="ed-serv">${servingsLabel()}</span><button data-use="edit.servings" data-run class="press" data-serv="1" aria-label="More servings">${I.plus}</button></div></div>
        <h2>Ingredients</h2>
        <div id="ed-groups">${draft.groups.map(groupHTML).join("")}</div>
        <div class="ed-more">${pasteSectionButton()}<button data-use="edit.add-section" class="ed-add" data-act="addgroup">${I.plus}Add section</button>
          <button data-use="edit.copy-from" class="ed-add" data-act="copy">${I.copy}Copy from another recipe</button></div>
        <h2>Steps</h2>
        <div data-steps>${stepsHTML()}</div>
        <button data-use="edit.add-step" class="ed-add" data-act="addstep">${I.plus}Add step</button>
        <button data-use="?edit.steps-copy" class="ed-add" data-act="copysteps">${I.copy}Copy steps</button>${pasteStepsButton()}
        <h2>Tips</h2>
        <div class="ed-lbl">My tips</div><textarea class="field" rows="3" data-my aria-label="My tips">${esc(draft.myTips)}</textarea>
        <div class="ed-lbl">From the source</div><textarea class="field" rows="3" data-src aria-label="Tips from the source">${esc(draft.sourceTips)}</textarea>
      </div>
      <div class="ed-undo" hidden><span></span><button data-use="edit.undo">Undo</button></div>`;
  }
  const clipboard = () => store.get("clipboard", {});
  function pasteSectionButton() {
    const c = clipboard().section;
    return c ? `<button data-use="edit.section-paste" class="ed-add" data-act="pastesection">${ICON_PASTE}Paste “${esc(c.name || c.title)}” (${c.items.length})</button>` : "";
  }
  function pasteStepsButton() {
    const c = clipboard().steps;
    return c ? `<button data-use="edit.steps-paste" class="ed-add" data-act="pastesteps">${ICON_PASTE}Paste ${c.steps.length} step${c.steps.length === 1 ? "" : "s"} from ${esc(c.title)}</button>` : "";
  }
  const servingsLabel = () => draft.servings ? `${draft.servings} serving${draft.servings === 1 ? "" : "s"}` : "– servings";

  function grow(t) { t.style.height = "auto"; t.style.height = t.scrollHeight + "px"; }
  function paint() {
    const y = window.scrollY;
    root.innerHTML = html();
    $$("textarea[data-text], textarea[data-tip]", root).forEach(grow);
    window.scrollTo(0, y);
  }
  function paintSteps() {
    const box = $("[data-steps]", root);
    box.innerHTML = stepsHTML();
    $$("textarea", box).forEach(grow);
  }
  const flash = (keys) => {
    const els = keys.map((k) => $(`[data-item="${k}"], [data-step="${k}"], [data-group="${k}"]`, root)).filter(Boolean);
    els.forEach((e) => e.classList.add("ed-flash"));
    els[0]?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  function undoBar(message) {
    const before = JSON.stringify(draft);
    return (change) => {
      change();
      paint(); remember();
      const bar = $(".ed-undo", root);
      $("span", bar).textContent = message;
      bar.hidden = false;
      $("button", bar).onclick = () => { draft = JSON.parse(before); paint(); remember(); };
      clearTimeout(undoTimer);
      undoTimer = setTimeout(() => { if (bar.isConnected) bar.hidden = true; }, 5000);
    };
  }

  // ---------------------------------------------------------------- reading typed text (server)

  const pending = new Map();
  function later(id, ms, fn) { clearTimeout(pending.get(id)); pending.set(id, setTimeout(fn, ms)); }

  async function readLine(item, row) {
    const line = item.line;
    if (item.was && line === lineOf(item.was)) item.read = item.was;
    else if (line.trim()) {
      try { item.read = (await api("/parse", { method: "POST", body: { lines: [{ line, was: item.was }] } })).items[0]; }
      catch { item.read = null; }
    }
    if (item.line !== line || !row.isConnected) return;
    $(".ed-reads", row).innerHTML = reads(item);
  }

  // Timers follow the text of a step until you set them yourself.
  async function readTimers(step) {
    if (step.manual) return;
    const text = step.text;
    if (text.trim() === step.orig.text) { step.timers = step.orig.timers.map((t) => ({ ...t })); step.auto = false; }
    else {
      step.auto = true;
      try { step.timers = (await api("/parse", { method: "POST", body: { texts: [text] } })).timers[0] || []; }
      catch { return; }
    }
    if (step.text !== text) return;
    const row = root.isConnected && $(`[data-step="${step.k}"]`, root);
    if (row) $(".ed-chips", row).innerHTML = stepChips(step);
    remember();
  }

  // ---------------------------------------------------------------- sheets

  function timerSheet(step, index) {
    const isNew = index === "new";
    let seconds = isNew ? 300 : step.timers[index].seconds;
    openSheet(`<h3>${isNew ? "Add timer" : "Change timer"}</h3>
      <div class="ed-big"><button data-use="-" class="press" data-d="-1" aria-label="Less">−</button><strong></strong><button data-use="-" class="press" data-d="1" aria-label="More">+</button></div>
      <div class="ed-presets">${[30, 60, 120, 300, 600, 900, 1200, 1800, 3600].map((s) => `<button data-use="-" class="ed-chip" data-p="${s}">${esc(secondsLabel(s))}</button>`).join("")}</div>
      <div class="actions">${isNew ? "" : '<button data-use="edit.timer-remove" class="btn danger press" data-rm>Remove</button>'}<button data-use="?edit.timer-add" class="btn primary press" data-ok>${isNew ? "Add" : "Save"}</button></div>`,
    (sh, close) => {
      const show = () => { $("strong", sh).textContent = secondsLabel(seconds); };
      show();
      $$("[data-d]", sh).forEach((b) => b.onclick = () => {
        const d = Number(b.dataset.d);
        const size = seconds < 120 || (seconds === 120 && d < 0) ? 30 : seconds < 900 || (seconds === 900 && d < 0) ? 60 : 300;
        seconds = Math.max(10, Math.min(48 * 3600, seconds + d * size));
        show();
      });
      $$("[data-p]", sh).forEach((b) => b.onclick = () => { seconds = Number(b.dataset.p); show(); });
      const done = () => { step.manual = true; step.auto = false; close(); paintSteps(); remember(); };
      $("[data-ok]", sh).onclick = () => {
        if (isNew) { if (step.timers.length >= 6) return toast("Six timers is the most for one step"); step.timers.push({ seconds, label: null }); }
        else step.timers[index] = { ...step.timers[index], seconds };
        count(isNew ? "edit.timer-add" : "edit.timer-change");
        done();
      };
      $("[data-rm]", sh)?.addEventListener("click", () => { step.timers.splice(index, 1); done(); });
    });
  }

  function groupSheet(group) {
    const i = draft.groups.indexOf(group), clip = clipboard().section;
    openSheet(`<div class="menu">
      <button data-use="?edit.section-copy" data-m="copy">${I.copy}Copy section</button>
      ${clip ? `<button data-use="edit.section-paste" data-m="paste">${ICON_PASTE}Paste “${esc(clip.name || clip.title)}” below</button>` : ""}
      ${i > 0 ? '<button data-use="edit.section-move" data-m="up">↑&nbsp; Move section up</button>' : ""}
      ${i < draft.groups.length - 1 ? '<button data-use="edit.section-move" data-m="down">↓&nbsp; Move section down</button>' : ""}
      <button data-use="edit.section-delete" data-m="del" class="danger">${I.trash}Delete section</button></div>`,
    (sh, close) => $$("[data-m]", sh).forEach((b) => b.onclick = () => {
      const m = b.dataset.m;
      close();
      if (m === "copy") return copySection(group);
      if (m === "paste") return pasteSection(group);
      const change = () => {
        draft.groups.splice(i, 1);
        if (m === "up") draft.groups.splice(i - 1, 0, group);
        if (m === "down") draft.groups.splice(i + 1, 0, group);
      };
      if (m === "del") undoBar("Section removed")(change);
      else { change(); paint(); remember(); }
    }));
  }

  // ---------------------------------------------------------------- copy and paste
  // The app's own clipboard (one section and one set of steps), kept on the device so it works
  // across recipes. The same text also goes to the phone's clipboard, for Notes or Messages.

  function scaled(it, factor) {
    if (factor === 1 || it.qty == null) return { ...it };
    const times = (v) => (v == null ? null : Math.round(v * factor * 100) / 100);
    return { ...it, qty: times(it.qty), qty_max: times(it.qty_max), original: it.original ? env.scaleOriginal(it.original, factor) : null };
  }

  function putOnClipboard(slot, value, text, message) {
    store.set("clipboard", { ...clipboard(), [slot]: { ...value, title: draft.title, servings: draft.servings } });
    navigator.clipboard?.writeText(text).catch(() => {});
    paint();
    toast(message);
  }

  function copySection(group) {
    const items = group.items.filter((i) => i.line.trim()).map((i) => ({ line: i.line, it: i.was && i.line === lineOf(i.was) ? i.was : i.read }));
    if (!items.length) return toast("This section is empty");
    const name = group.name.trim();
    count("edit.section-copy");
    putOnClipboard("section", { name, items }, [name, ...items.map((i) => i.line)].filter(Boolean).join("\n"), "Section copied");
  }

  // a section or steps from a recipe for another number of people: ask before pasting
  function withFactor(servings, paste) {
    const factor = draft.servings && servings ? draft.servings / servings : 1;
    if (factor === 1) return paste(1);
    openSheet(`<h3>Amounts</h3><p class="hint">This was written for ${servings} serving${servings === 1 ? "" : "s"}, this recipe is for ${draft.servings}.</p>
      <div class="actions"><button data-use="edit.keep-amounts" class="btn plain press" data-f="1">Keep as written</button><button data-use="edit.scale" class="btn primary press" data-f="${factor}">Scale to ${draft.servings}</button></div>`,
    (sh, close) => $$("[data-f]", sh).forEach((b) => b.onclick = () => { close(); paste(Number(b.dataset.f)); }));
  }

  function pasted(keys) {
    paint(); remember();
    setTimeout(() => flash(keys), 450); // after the page is unpinned
  }

  // at the end, or right below the section whose menu was used
  function pasteSection(after) {
    const c = clipboard().section;
    withFactor(c.servings, (factor) => {
      const name = c.name || (draft.groups.length ? c.title : "");
      const items = c.items.map((x) => (x.it ? newItem(scaled(x.it, factor)) : { k: key(), was: null, line: x.line, read: null }));
      const group = { k: key(), name, items };
      draft.groups.splice(after ? draft.groups.indexOf(after) + 1 : draft.groups.length, 0, group);
      pasted([group.k]);
    });
  }

  function pasteSteps() {
    const added = clipboard().steps.steps.map((s) => {
      const step = newStep(s);
      step.manual = !s.auto; step.auto = !!s.auto;
      return step;
    });
    if (added.length && !draft.steps.length) added[0].alt = false;
    draft.steps.push(...added);
    pasted(added.map((s) => s.k));
  }

  function copyStepsSheet() {
    const list = blocks().filter((b) => b.some((s) => s.text.trim()));
    if (!list.length) return toast("There are no steps to copy");
    const check = `<span class="check">${I.check}</span>`;
    openSheet(`<h3>Copy Steps</h3>
      <ul class="ingredients ed-parts">${list.map((b, i) => `<li data-use="-" class="ing done" data-cs="${i}">${check}<span class="txt">${b.map((s) => esc(s.text)).join("<small>or</small>")}</span></li>`).join("")}</ul>
      <div class="actions"><button data-use="-" class="btn plain press" data-all>None</button><button data-use="?edit.steps-copy" class="btn primary press" data-ok></button></div>`,
    (sh, close) => {
      const ok = $("[data-ok]", sh), all = $("[data-all]", sh);
      const count = () => {
        const n = $$("[data-cs].done", sh).length;
        ok.disabled = !n;
        ok.textContent = n ? `Copy ${n} step${n === 1 ? "" : "s"}` : "Nothing selected";
        all.textContent = n ? "None" : "All";
      };
      count();
      $$("li.ing", sh).forEach((li) => li.onclick = () => { li.classList.toggle("done"); count(); });
      all.onclick = () => { const on = !$$("[data-cs].done", sh).length; $$("li.ing", sh).forEach((li) => li.classList.toggle("done", on)); count(); };
      ok.onclick = () => {
        const chosen = $$("[data-cs].done", sh).map((li) => list[li.dataset.cs]);
        const steps = chosen.flatMap((b) => b.filter((s) => s.text.trim()).map((s, i) => ({
          text: s.text, tip: s.tip, label: s.label, alt: i > 0, timers: s.timers, manual_timers: s.manual, auto: s.auto, uses: s.uses,
        })));
        close();
        count("edit.steps-copy");
        putOnClipboard("steps", { steps }, steps.map((s) => s.text).join("\n\n"), `${chosen.length} step${chosen.length === 1 ? "" : "s"} copied`);
      };
    });
  }

  // Copy from another recipe: pick it, then the sections and steps to take along.
  function copySheet() {
    const others = env.recipes().filter((r) => r.status === "ready" && r.id !== recipe.id);
    openSheet(`<h3>Copy from…</h3>
      <input class="field" type="search" placeholder="Search recipes" autocomplete="off" style="margin:8px 0">
      <div>${others.map((r) => `<button data-use="-" class="ed-pick" data-id="${r.id}">${r.image_url ? `<img src="${esc(r.image_url)}" alt="" loading="lazy">` : "<span></span>"}<b>${esc(r.title || "Untitled")}</b></button>`).join("")
        || '<p class="hint">No other recipes yet.</p>'}</div>`,
    (sh) => {
      $("input", sh).oninput = (e) => {
        const q = e.target.value.trim().toLowerCase();
        $$("[data-id]", sh).forEach((b) => { b.hidden = !b.textContent.toLowerCase().includes(q); });
      };
      $$("[data-id]", sh).forEach((b) => b.onclick = async () => {
        try { partsSheet(await api("/" + b.dataset.id)); } catch (err) { toast(err.message); }
      });
    });
  }

  function partsSheet(source) {
    const groups = source.ingredient_groups || [];
    const stepBlocks = [];
    (source.steps || []).forEach((s) => { if (s.alt && stepBlocks.length) stepBlocks.at(-1).push(s); else stepBlocks.push([s]); });
    const factor = draft.servings && source.servings ? draft.servings / source.servings : 1;
    const check = `<span class="check">${I.check}</span>`;
    openSheet(`<h3>${esc(source.title || "Recipe")}</h3><p class="hint">Tick what you want in “${esc(draft.title)}”.</p>
      ${groups.length ? `<div class="sub-h">Ingredients</div><ul class="ingredients ed-parts">${groups.map((g, i) =>
        `<li data-use="-" class="ing" data-pg="${i}">${check}<span class="txt">${esc(g.name || "Ingredients")}<small>${esc(g.items.map((x) => x.name).join(", "))}</small></span></li>`).join("")}</ul>` : ""}
      ${stepBlocks.length ? `<div class="sub-h">Steps</div><ul class="ingredients ed-parts">${stepBlocks.map((b, i) =>
        `<li data-use="-" class="ing" data-ps="${i}">${check}<span class="txt">${b.map((s) => esc(s.text)).join("<small>or</small>")}</span></li>`).join("")}</ul>` : ""}
      ${factor !== 1 ? `<div class="sub-h">Amounts</div><div class="seg"><button data-use="-" class="on" data-sc="1">Scale to ${draft.servings} servings</button><button data-use="-" data-sc="0">Keep as written (${source.servings})</button></div>` : ""}
      <div class="actions"><button data-use="?edit.copy-from-done" class="btn primary press" data-ok disabled>Nothing selected</button></div>`,
    (sh, close) => {
      let scale = factor !== 1;
      const ok = $("[data-ok]", sh);
      const count = () => {
        const g = $$("[data-pg].done", sh).length, s = $$("[data-ps].done", sh).length;
        ok.disabled = !g && !s;
        ok.textContent = g || s ? "Copy " + [g && `${g} section${g > 1 ? "s" : ""}`, s && `${s} step${s > 1 ? "s" : ""}`].filter(Boolean).join(" and ") : "Nothing selected";
      };
      $$("li.ing", sh).forEach((li) => li.onclick = () => { li.classList.toggle("done"); count(); });
      $$("[data-sc]", sh).forEach((b) => b.onclick = () => { scale = b.dataset.sc === "1"; $$("[data-sc]", sh).forEach((x) => x.classList.toggle("on", x === b)); });
      ok.onclick = () => {
        const added = [];
        $$("[data-pg].done", sh).forEach((li) => {
          const g = groups[li.dataset.pg];
          const name = g.name || (draft.groups.length ? source.title || "" : "");
          const group = { k: key(), name, items: g.items.map((it) => newItem(scaled(it, scale ? factor : 1))) };
          draft.groups.push(group);
          added.push(group.k);
        });
        $$("[data-ps].done", sh).forEach((li) => stepBlocks[li.dataset.ps].forEach((s) => {
          const step = newStep(s);
          step.manual = true; // keep its timers as they are
          delete step.clip; // that is a moment in the other recipe's video
          draft.steps.push(step);
          added.push(step.k);
        }));
        close();
        count("edit.copy-from-done");
        paint(); remember();
        setTimeout(() => flash(added), 450); // after the page is unpinned
        toast("Copied into this recipe");
      };
    });
  }

  // ---------------------------------------------------------------- events

  function addItem(groupEl, after = null) {
    const group = draft.groups.find((g) => g.k === groupEl.dataset.group);
    const item = newItem();
    group.items.splice(after ? group.items.findIndex((i) => i.k === after.dataset.item) + 1 : group.items.length, 0, item);
    // inserted, not repainted: the keyboard stays up on the phone
    if (after) after.insertAdjacentHTML("afterend", itemRow(item));
    else $("[data-items]", groupEl).insertAdjacentHTML("beforeend", itemRow(item));
    $(`[data-item="${item.k}"] input`, groupEl).focus();
  }

  function removeRow(row) {
    count(row.dataset.item ? "edit.remove-ingredient" : "edit.remove-step");
    if (row.dataset.item) {
      const [group, item] = findItem(row.dataset.item);
      undoBar("Ingredient removed")(() => { group.items.splice(group.items.indexOf(item), 1); });
    } else {
      const step = findStep(row.dataset.step);
      undoBar("Step removed")(() => {
        const i = draft.steps.indexOf(step);
        if (!step.alt && draft.steps[i + 1]?.alt) draft.steps[i + 1].alt = false; // 5B becomes step 5
        draft.steps.splice(i, 1);
      });
    }
  }

  function onClick(e) {
    const b = e.target.closest("button");
    if (!b) return;
    const act = b.dataset.act;
    const row = b.closest(".ed-row");
    if (b.hasAttribute("data-del")) return removeRow(row);
    if (b.dataset.timer != null) return timerSheet(findStep(row.dataset.step), b.dataset.timer === "new" ? "new" : Number(b.dataset.timer));
    if (b.dataset.serv) {
      draft.servings = Math.max(1, Math.min(99, Math.round(draft.servings || 0) + Number(b.dataset.serv)));
      $("#ed-serv", root).textContent = servingsLabel();
      return remember();
    }
    if (b.hasAttribute("data-gmenu")) return groupSheet(draft.groups.find((g) => g.k === b.closest("[data-group]").dataset.group));
    if (act === "additem") return addItem(b.closest("[data-group]"));
    if (act === "addgroup") {
      const group = { k: key(), name: "", items: [] };
      draft.groups.push(group);
      $("#ed-groups", root).insertAdjacentHTML("beforeend", groupHTML(group));
      return $(`[data-group="${group.k}"] [data-gname]`, root).focus();
    }
    if (act === "addstep") {
      const step = newStep();
      step.auto = true;
      draft.steps.push(step);
      paintSteps();
      return $(`[data-step="${step.k}"] [data-text]`, root).focus();
    }
    if (act === "addalt") {
      const step = findStep(row.dataset.step);
      let i = draft.steps.indexOf(step) + 1;
      while (draft.steps[i]?.alt) i++;
      const other = newStep({ alt: true });
      other.auto = true;
      draft.steps.splice(i, 0, other);
      paintSteps();
      return $(`[data-step="${other.k}"] [data-text]`, root).focus();
    }
    if (act === "addtip") {
      findStep(row.dataset.step).showTip = true;
      paintSteps();
      return $(`[data-step="${row.dataset.step}"] [data-tip]`, root).focus();
    }
    if (act === "copy") return copySheet();
    if (act === "copysteps") return copyStepsSheet();
    if (act === "pastesection") return pasteSection();
    if (act === "pastesteps") return pasteSteps();
    if (act === "cancel") {
      if (dirty() && !window.confirm("Discard your changes?")) return;
      count("edit.cancel");
      forget();
      return env.onClose(recipe);
    }
    if (act === "done") return save(b);
  }

  function onInput(e) {
    const t = e.target, d = t.dataset;
    const row = t.closest(".ed-row");
    if (d.line != null) {
      const [, item] = findItem(row.dataset.item);
      item.line = t.value; item.read = null;
      $(".ed-reads", row).innerHTML = reads(item);
      later(item.k, 350, () => readLine(item, row));
    } else if (d.gname != null) draft.groups.find((g) => g.k === t.closest("[data-group]").dataset.group).name = t.value;
    else if (d.text != null) { const s = findStep(row.dataset.step); s.text = t.value; grow(t); later(s.k, 500, () => readTimers(s)); }
    else if (d.tip != null) { findStep(row.dataset.step).tip = t.value; grow(t); }
    else if (d.label != null) findStep(row.dataset.step).label = t.value;
    else if (d.title != null) draft.title = t.value;
    else if (d.my != null) draft.myTips = t.value;
    else if (d.src != null) draft.sourceTips = t.value;
    remember();
  }

  function onFocus(e) {
    if (e.target.dataset.line == null) return;
    $$(".ed-row.on", root).forEach((r) => r.classList.remove("on"));
    e.target.closest(".ed-row").classList.add("on");
  }

  function onKey(e) {
    const t = e.target;
    if (t.dataset.line == null) return;
    const row = t.closest(".ed-row");
    if (e.key === "Enter") { e.preventDefault(); count("edit.next-ingredient"); addItem(t.closest("[data-group]"), row); }
    else if (e.key === "Backspace" && !t.value) {
      e.preventDefault();
      const prev = row.previousElementSibling;
      const [group, item] = findItem(row.dataset.item);
      group.items.splice(group.items.indexOf(item), 1);
      prev?.querySelector("input").focus();
      row.remove();
      remember();
    }
  }

  // Drag the ≡ handle. An ingredient can move to another section; steps move with their alternatives.
  function onDrag(e) {
    const handle = e.target.closest(".ed-grab:not(.off)");
    if (!handle) return;
    e.preventDefault();
    document.activeElement?.blur();
    const row = handle.closest(".ed-row");
    const isItem = !!row.dataset.item;
    const moving = isItem ? row : row.closest(".ed-block");
    moving.classList.add("ed-dragging");
    const order = () => $$("[data-item], [data-step]", root).map((el) => `${el.closest("[data-group]")?.dataset.group} ${el.dataset.item || el.dataset.step}`).join();
    const before = order();
    let y = e.clientY;
    const place = () => {
      const lists = isItem ? $$("[data-items]", root) : $$("[data-steps]", root);
      let list = null, best = Infinity;
      lists.forEach((l) => {
        const box = l.getBoundingClientRect();
        const dist = y < box.top ? box.top - y : y > box.bottom ? y - box.bottom : 0;
        if (dist < best) { best = dist; list = l; }
      });
      const next = [...list.children].filter((c) => c !== moving).find((c) => { const box = c.getBoundingClientRect(); return y < box.top + box.height / 2; }) || null;
      if (moving.parentNode !== list || moving.nextElementSibling !== next) list.insertBefore(moving, next);
    };
    const scroll = setInterval(() => {
      const step = y < 120 ? -12 : y > window.innerHeight - 100 ? 12 : 0;
      if (step) { window.scrollBy(0, step); place(); }
    }, 16);
    const move = (ev) => { y = ev.clientY; place(); };
    const end = () => {
      clearInterval(scroll);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      if (order() !== before) count(isItem ? "edit.move-ingredient" : "edit.move-step");
      if (isItem) {
        const all = new Map(draft.groups.flatMap((g) => g.items).map((i) => [i.k, i]));
        draft.groups.forEach((g) => { g.items = $$(`[data-group="${g.k}"] [data-item]`, root).map((el) => all.get(el.dataset.item)); });
      } else draft.steps = $$("[data-step]", root).map((el) => findStep(el.dataset.step));
      paint(); remember();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  }

  // Done, and which parts were changed (the servings are counted by their own buttons).
  const PART_USE = { title: "edit.title", ingredient_groups: "edit.ingredients", steps: "edit.steps", my_notes: "edit.my-tips", source_notes: "edit.source-tips" };
  function countChanges(body) {
    const was = JSON.parse(initial);
    count("edit.done");
    for (const [part, name] of Object.entries(PART_USE)) if (JSON.stringify(body[part]) !== JSON.stringify(was[part])) count(name);
  }

  async function save(button) {
    const body = payload(draft);
    if (!body.title) return toast("A recipe needs a title");
    if (!dirty()) { count("edit.done"); forget(); return env.onClose(recipe); }
    button.disabled = true;
    try {
      const saved = await api("/" + recipe.id, { method: "PATCH", body: { ...body, base_updated: draft.base } });
      countChanges(body);
      forget();
      env.onSaved(saved);
      toast("Saved");
    } catch (err) { button.disabled = false; toast(err.message); }
  }

  // ---------------------------------------------------------------- guided fixing ("Check this")
  // The flagged things of a recipe, one at a time in a sheet (suggest.py says what they are and
  // what they could be). Every choice is kept as an action; the changes are made on a fresh draft
  // when they are needed, so a choice can be changed afterwards. Saved at the end as one edit.

  // What the reading reported stays flagged after a guided save, so it has to be ticked off itself.
  const REPORTED = ["source", "reread", "steps_made_up", "unheard"];
  const FIX_BLANK = " "; // in front of a name without amount, so "200 g" can be typed right away
  let guide = null; // {r, list, at, did: {id: {do} | {fine} | {skip}}, guess: {id: suggestion}, asked}

  const guideKey = (id) => "fix." + id;
  const keepGuide = (g) => { if (Object.keys(g.did).length) store.set(guideKey(g.r.id), { base: g.r.updated, did: g.did, guess: g.guess }); else dropGuide(g); };
  const dropGuide = (g) => { try { localStorage.removeItem("recipes." + guideKey(g.r.id)); } catch { /* ignore */ } };

  // The recipe with the chosen changes, as the editor's own draft. `but`: leave one problem out.
  function guidedDraft(g, but = null) {
    const d = draftFrom(g.r);
    if (!d.groups.length) d.groups.push({ k: key(), name: "", items: [] });
    const items = d.groups.map((x) => [...x.items]), steps = [...d.steps]; // by their place in the recipe
    const retype = (s, text) => { if (text === s.text) return; s.text = text; s.auto = !s.manual; };
    for (const f of g.list) {
      const a = f.id !== but && g.did[f.id]?.do;
      if (!a) continue;
      if (a.line != null) items[a.group][a.item].line = a.line;
      else if (a.add) d.groups[a.group].items.push({ ...newItem(), line: a.add });
      else if (a.newstep) d.steps.push({ ...newStep(), text: a.newstep, auto: true });
      else if (a.servings) d.servings = a.servings;
      else if (a.total_min) d.total = a.total_min;
      else if (a.remove) {
        const i = d.steps.indexOf(steps[a.step]);
        if (!d.steps[i].alt && d.steps[i + 1]?.alt) d.steps[i + 1].alt = false;
        d.steps.splice(i, 1);
      } else if (a.timers) { steps[a.step].manual = false; steps[a.step].auto = true; }
      else if (a.text != null) retype(steps[a.step], a.text);
      else if (a.find) retype(steps[a.step], steps[a.step].text.replace(a.find, () => a.put));
    }
    d.items = items; d.places = steps;
    return d;
  }

  const minutesText = (m) => secondsLabel(m * 60);
  // [now, before] of a chosen change, for the last screen
  function changeText(g, a) {
    const before = draftFrom(g.r);
    const step = a.step != null ? before.steps[a.step].text : "";
    if (a.line != null) return [a.line || "Removed", lineOf(before.groups[a.group].items[a.item].was)];
    if (a.add) return [a.add, "new in the list"];
    if (a.newstep) return [a.newstep, "new step"];
    if (a.servings) return [`${a.servings} servings`, g.r.servings ? `${g.r.servings} servings` : "no number"];
    if (a.total_min) return [`${minutesText(a.total_min)} in total`, minutesText(g.r.total_min)];
    if (a.remove) return [`Step ${a.step + 1} removed`, step];
    if (a.timers) return [`Step ${a.step + 1}: timer from its text`, step];
    if (a.find) return [`Step ${a.step + 1}: ${a.put}`, a.find];
    return [`Step ${a.step + 1}: ${a.text}`, step];
  }

  // The sentence of a step a problem is about, with the words marked; the whole step without words.
  function quoteHTML(g, q) {
    const text = (g.r.steps[q.step] || {}).text || "";
    const at = q.mark ? text.toLowerCase().indexOf(q.mark.toLowerCase()) : -1;
    if (at < 0) return `<p class="fx-quote"><b>${q.step + 1}</b>${esc(text)}</p>`;
    const from = Math.max(text.lastIndexOf(". ", at) + 2, 0) || 0, stop = text.indexOf(". ", at + q.mark.length);
    const a = text.lastIndexOf(". ", at) < 0 ? 0 : from, b = stop < 0 ? text.length : stop + 1;
    return `<p class="fx-quote"><b>${q.step + 1}</b>${a ? "… " : ""}${esc(text.slice(a, at))}<mark>${esc(text.slice(at, at + q.mark.length))}</mark>${esc(text.slice(at + q.mark.length, b))}${b < text.length ? " …" : ""}</p>`;
  }

  const TAB = { line: () => "Ingredient", add: () => "Add to the list", step: (f) => `Change step ${f.step + 1}`, newstep: () => "Add a step" };

  function guideSheet(g) {
    let field = null, start = "", tab = 0, reading = null;
    const f = () => g.list[g.at];
    env.openSheet(`<div id="fx"><div class="fx-wait"><span class="spinner"></span></div></div>`, (sh, close) => {
      const box = $("#fx", sh);

      const valueOf = (x) => {
        const chosen = g.did[f().id]?.do, d = guidedDraft(g, f().id);
        if (x.type === "line") return chosen?.line ?? lineOf(d.items[x.group][x.item].was);
        if (x.type === "add") return chosen?.add ?? x.value;
        if (x.type === "step") return chosen?.text ?? d.places[x.step].text;
        if (x.type === "newstep") return chosen?.newstep ?? "";
        if (x.type === "servings") return String(chosen?.servings ?? "");
        return String(chosen?.total_min ?? "");
      };
      // what the typed value does; null when nothing was typed or it is not valid
      const typed = () => {
        if (!field) return null;
        const x = f().fields[tab], v = field.value.trim();
        if (!v || v === start.trim()) return null;
        if (x.type === "line") return { line: v, group: x.group, item: x.item };
        if (x.type === "add") return { add: v, group: x.group };
        if (x.type === "step") return { step: x.step, text: v };
        if (x.type === "newstep") return { newstep: v };
        const n = Math.round(Number(v));
        if (x.type === "servings") return n >= 1 && n <= 99 ? { servings: n } : null;
        return n >= 1 && n <= 20160 ? { total_min: n } : null;
      };

      const fieldHTML = (x) => {
        if (x.type === "step" || x.type === "newstep") return `<textarea class="field" rows="2" data-fx placeholder="What happens in this step?" aria-label="Step">${esc(valueOf(x))}</textarea>`;
        if (x.type === "servings" || x.type === "total") {
          return `<label class="fx-num"><input class="field" data-fx inputmode="numeric" pattern="[0-9]*" maxlength="5" enterkeyhint="next" value="${esc(valueOf(x))}" placeholder="4"><span>${x.type === "total" ? "minutes" : "servings"}</span></label>`;
        }
        const item = x.type === "line" ? g.r.ingredient_groups[x.group].items[x.item] : null, v = valueOf(x);
        const blank = (item ? item.qty == null && !g.did[f().id]?.do : v === x.value) ? FIX_BLANK : "";
        return `<input class="field" data-fx enterkeyhint="next" autocomplete="off" autocapitalize="off" aria-label="Ingredient" value="${esc(blank + v)}"><div class="fx-reads" aria-live="polite"></div>`;
      };

      const sameDo = (a, b) => JSON.stringify(a) === JSON.stringify(b);
      const ideaHTML = (s, i) => `<button data-use="?check.accept" class="fx-idea press ${sameDo(g.did[f().id]?.do, s.do) ? "on" : ""}" data-idea="${i}"><span><b>${esc(s.say)}</b><small>${s.from === "estimate" ? '<i class="fx-guess">Estimate</i>' : ""}${esc(s.why)}</small></span><em>${sameDo(g.did[f().id]?.do, s.do) ? I.check : "Use"}</em></button>`;
      const ideas = () => [...f().suggest, ...(g.guess[f().id] ? [g.guess[f().id]] : [])];
      const askHTML = () => {
        if (!f().estimate || g.guess[f().id]) return "";
        if (g.asked === "done") return `<p class="fx-info">The AI has no estimate for this.</p>`;
        return `<button data-use="check.estimate" class="fx-idea press" data-ask ${g.asked ? "disabled" : ""}><span><b>${g.asked ? "Estimating…" : "Estimate with AI"}</b><small>A guess, not from the source</small></span><em>${g.asked ? '<span class="spinner"></span>' : "Ask"}</em></button>`;
      };
      const barHTML = () => `<div class="fx-bar" aria-hidden="true">${g.list.map((x, i) => `<i class="${i === g.at ? "now" : g.did[x.id] ? "on" : ""}"></i>`).join("")}</div>`;

      function paintProblem(focus) {
        const x = f();
        tab = Math.max(0, x.fields.findIndex((y) => { const a = g.did[x.id]?.do; return a && ((y.type === "step" && a.text != null) || (y.type === "newstep" && a.newstep)); }));
        const quote = x.quote && x.fields[0]?.type !== "step" ? quoteHTML(g, x.quote) : "";
        box.innerHTML = `<div class="fx-top"><button data-use="check.close" data-go="close">Close</button><b>${g.at + 1} of ${g.list.length}</b><button data-use="check.full" data-go="full">Full editor</button></div>${barHTML()}
          <p class="fx-why">${esc(x.why)}</p><h3 class="fx-what">${esc(x.what)}</h3>${x.info ? `<p class="fx-info">${esc(x.info)}</p>` : ""}${quote}
          <div class="fx-ideas">${ideas().map(ideaHTML).join("")}${askHTML()}</div>
          ${x.fields.length > 1 ? `<div class="seg fx-tabs">${x.fields.map((y, i) => `<button data-use="-" data-tab="${i}" class="${i === tab ? "on" : ""}">${esc(TAB[y.type](y))}</button>`).join("")}</div>` : ""}
          <div class="fx-field"></div>
          <div class="actions"><button data-use="check.fine" class="btn plain press ${g.did[x.id]?.fine ? "on" : ""}" data-go="fine">It's fine</button><button data-use="?check.skip" class="btn plain press" data-go="next">Skip</button></div>`;
        sh.scrollTop = 0;
        paintField(focus);
      }
      function paintField(focus) {
        const x = f().fields[tab];
        $(".fx-field", box).innerHTML = x ? fieldHTML(x) : "";
        field = $("[data-fx]", box);
        start = field?.value || "";
        if (field?.tagName === "TEXTAREA") grow(field);
        showNext();
        if (!focus || !field) return;
        field.focus({ preventScroll: true });
        if (field.value.startsWith(FIX_BLANK)) field.setSelectionRange(0, 0);
      }
      function showNext() {
        const b = $('.actions [data-go="next"]', box), ready = typed() || g.did[f().id]?.do;
        b.textContent = ready ? "Next" : "Skip";
        b.classList.toggle("primary", !!ready); b.classList.toggle("plain", !ready);
      }
      async function read() {
        const x = f().fields[tab], out = $(".fx-reads", box), line = field.value.trim();
        if (!out) return;
        const a = typed();
        if (!a) { out.innerHTML = ""; return; }
        const asked = reading = {};
        let it = null;
        try { it = (await api("/parse", { method: "POST", body: { lines: [{ line, was: x.type === "line" ? g.r.ingredient_groups[x.group].items[x.item] : null }] } })).items[0]; } catch { /* no preview */ }
        if (asked === reading && out.isConnected) out.innerHTML = it ? "Shows as " + itemHTML(it) : "";
      }

      function paintReview() {
        field = null;
        const rows = g.list.map((x, i) => {
          const a = g.did[x.id];
          const [now, was] = a?.do ? changeText(g, a.do) : [x.what, a?.fine ? "It's fine" : "Skipped, stays in Check this"];
          return `<button data-use="-" class="fx-row ${a?.do ? "" : "quiet"}" data-to="${i}"><span>${esc(now)}</span><small>${a?.do ? "was: " : ""}${esc(was)}</small></button>`;
        });
        const n = changes().length, fine = Object.values(g.did).some((a) => a.fine);
        box.innerHTML = `<h3>${n || fine ? "Ready to save" : "Nothing changed"}</h3><p class="hint">Tap one to change it.</p><div class="fx-rows">${rows.join("")}</div>
          <div class="actions">${n || fine ? '<button data-use="check.discard" class="btn plain press" data-go="discard">Discard</button><button data-use="?check.save" class="btn primary press" data-go="save"></button>'
            : '<button data-use="check.close" class="btn plain press" data-go="discard">Close</button>'}</div>`;
        const b = $('[data-go="save"]', box);
        if (b) b.textContent = n ? `Save ${n} change${n === 1 ? "" : "s"}` : "Save";
        sh.scrollTop = 0;
      }
      const changes = () => g.list.filter((x) => g.did[x.id]?.do);

      const go = (i, focus = true) => {
        g.at = i;
        if (i >= g.list.length) return paintReview();
        paintProblem(focus && !ideas().length); // with a suggestion the keyboard stays out of its way
      };
      const choose = (what) => { g.did[f().id] = what; keepGuide(g); go(g.at + 1); };
      function next() {
        const a = typed();
        if (a) { count("check.type"); return choose({ do: a }); }
        if (g.did[f().id]?.do) return go(g.at + 1);
        count("check.skip");
        choose({ skip: true });
      }

      async function ask(button) {
        g.asked = "busy";
        button.outerHTML = askHTML();
        try {
          const got = await api("/" + g.r.id + "/check", { method: "POST", body: {} });
          if (got.updated !== g.r.updated) throw new Error("The recipe was changed in the meantime. Open it again.");
          g.guess = got.estimates; g.asked = "done"; keepGuide(g);
        } catch (err) { g.asked = null; toast(err.message); }
        if (guide !== g || !box.isConnected || g.at >= g.list.length) return;
        $(".fx-ideas", box).innerHTML = ideas().map(ideaHTML).join("") + askHTML(); // what is being typed stays
      }

      async function save(button) {
        const d = guidedDraft(g), done = changes();
        const keys = g.list.filter((x) => g.did[x.id]?.fine || (g.did[x.id]?.do && REPORTED.includes(x.kind))).flatMap((x) => x.keys);
        button.disabled = true;
        try {
          const saved = await api("/" + g.r.id, { method: "PATCH", body: done.length
            ? { ...payload(d), base_updated: g.r.updated, guided: true, ...(keys.length ? { check_ok: keys } : {}) } : { check_ok: keys } });
          count("check.save");
          dropGuide(g); close();
          env.onSaved(saved);
          toast("Saved");
        } catch (err) { button.disabled = false; toast(err.message); }
      }

      // The full editor takes over with the changes made so far; what is fine is saved right away (not an edit).
      async function full() {
        const a = f() && typed();
        if (a) g.did[f().id] = { do: a };
        const keys = g.list.filter((x) => g.did[x.id]?.fine).flatMap((x) => x.keys);
        try { if (keys.length) await api("/" + g.r.id, { method: "PATCH", body: { check_ok: keys } }); } catch (err) { return toast(err.message); }
        if (changes().length) {
          const d = guidedDraft(g);
          delete d.items; delete d.places;
          store.set("draft." + g.r.id, { draft: d, initial: JSON.stringify(payload(draftFrom(g.r))) });
        }
        dropGuide(g); close();
        env.openEditor(g.r);
      }

      box.addEventListener("input", (e) => {
        if (e.target !== field) return;
        if (field.tagName === "TEXTAREA") grow(field);
        showNext();
        later("fix", 350, () => field && read());
      });
      box.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target === field && field.tagName === "INPUT") { e.preventDefault(); next(); } });
      box.addEventListener("click", (e) => {
        const b = e.target.closest("button");
        if (!b || b.disabled) return;
        const act = b.dataset.go;
        if (b.dataset.idea != null) { count("check.accept"); return choose({ do: ideas()[b.dataset.idea].do }); }
        if (b.dataset.to != null) return go(Number(b.dataset.to));
        if (b.dataset.tab != null) { tab = Number(b.dataset.tab); $$("[data-tab]", box).forEach((t) => t.classList.toggle("on", t === b)); return paintField(true); }
        if (b.hasAttribute("data-ask")) return ask(b);
        if (act === "fine") return choose({ fine: true });
        if (act === "next") return next();
        if (act === "full") return full();
        if (act === "save") return save(b);
        if (act === "discard") { dropGuide(g); return close(); }
        if (act === "close") { // with changes: ask what to do with them, on the last screen
          const a = typed();
          if (a) g.did[f().id] = { do: a };
          if (Object.values(g.did).some((x) => !x.skip)) { keepGuide(g); return go(g.list.length); }
          dropGuide(g); close();
        }
      });

      const ready = (data) => {
        if (guide !== g || !box.isConnected) return;
        if (data.updated !== g.r.updated || !data.fixes.length) { close(); return env.onClose(g.r); } // changed meanwhile: draw the new one
        g.list = data.fixes;
        const kept = store.get(guideKey(g.r.id), null);
        if (kept?.base === g.r.updated) {
          g.guess = kept.guess || {};
          for (const x of g.list) if (kept.did[x.id]) g.did[x.id] = kept.did[x.id];
          if (Object.keys(g.guess).length) g.asked = "done";
        } else dropGuide(g);
        const at = g.list.findIndex((x) => !g.did[x.id]);
        go(at < 0 ? g.list.length : at);
      };
      if (g.data.now) ready(g.data.now); // already there: then the keyboard may open with the tap
      else g.data.wait.then(ready, (err) => { if (box.isConnected) { close(); toast(err.message); } });
    });
  }

  // ---------------------------------------------------------------- open

  return {
    lineOf,
    // "Check this" → Fix: data is {now, wait}, what GET /<id>/check gave (or will give)
    fix(r, data) {
      guide = { r, data, list: [], at: 0, did: {}, guess: {}, asked: null };
      guideSheet(guide);
    },
    open(r, container, { copy = false } = {}) {
      recipe = r;
      draft = draftFrom(r);
      initial = JSON.stringify(payload(draft));
      const saved = store.get(draftKey(), null);
      const restored = saved?.initial === initial;
      if (restored) draft = { ...saved.draft, base: r.updated }; else forget();
      // its own element, so the listeners go when the page is replaced
      root = document.createElement("div");
      root.className = "editor page";
      container.replaceChildren(root);
      window.scrollTo(0, 0);
      paint();
      root.addEventListener("click", onClick);
      root.addEventListener("input", onInput);
      root.addEventListener("keydown", onKey);
      root.addEventListener("focusin", onFocus);
      root.addEventListener("pointerdown", onDrag);
      if (restored) toast("Your unsaved changes are back");
      if (copy) copySheet();
    },
  };
};
