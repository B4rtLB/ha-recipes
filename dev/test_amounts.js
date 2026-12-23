// The amounts as the app shows them (formatQty, scaleOriginal, stepTexts in app.js), run against
// dev/golden/amounts.json: the same cases test_parser.py runs against their copies in pdf.py.
// No browser and no Home Assistant: the blocks between "// >>> amounts" and "// <<< amounts" in
// app.js are read as text and run on their own.
//
//     node dev/test_amounts.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const APP = path.join(__dirname, "..", "custom_components", "recipes", "frontend", "app.js");
const CASES = path.join(__dirname, "golden", "amounts.json");

const source = fs.readFileSync(APP, "utf8");
const blocks = [...source.matchAll(/^\/\/ >>> amounts.*\n([\s\S]*?)^\/\/ <<< amounts$/gm)].map((m) => m[1]);
if (!blocks.length) throw new Error("no '// >>> amounts' blocks found in app.js");

// esc is the page's HTML escape; plain text here, so the result reads like pdf.py's
const context = vm.createContext({ esc: (s) => String(s ?? ""), store: { get: (_key, fallback) => fallback } });
vm.runInContext(blocks.join("\n"), context, { filename: "app.js (amounts blocks)" });
const { formatQty, scaleOriginal, stepTexts } = vm.runInContext("({ formatQty, scaleOriginal, stepTexts })", context);

function run(input) {
  const factor = input.factor ?? 1;
  if (input.steps) {
    const texts = stepTexts({ ingredient_groups: input.ingredient_groups, steps: input.steps }, factor, input.units ?? "metric");
    return input.steps.map((s) => texts.get(s).replace(/<span class="amt">|<\/span>/g, ""));
  }
  if ("original" in input) return scaleOriginal(input.original, factor);
  return formatQty(input.qty == null ? null : input.qty * factor, input.unit ?? null);
}

const doc = JSON.parse(fs.readFileSync(CASES, "utf8"));
let failed = 0;
for (const c of doc.cases) {
  const got = run(c.input);
  if (JSON.stringify(got) !== JSON.stringify(c.expected)) {
    failed++;
    console.log(`FAIL ${c.name}\n  want ${JSON.stringify(c.expected)}\n  got  ${JSON.stringify(got)}`);
  }
}
console.log(`checked ${doc.cases.length} amount cases against app.js, ${failed} failed`);
process.exit(failed ? 1 : 0);
