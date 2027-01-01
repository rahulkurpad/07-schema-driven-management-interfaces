// Browser interaction replay. Loads a bundled generator page from file:// into a local headless Chromium (no server,
// no network), enters every record of data/browser/cases.json through input events, presses Submit and records what
// the generator stored, what it reported and every action taken.
// Usage: node replay.mjs <cases.json> <generator: rjsf|jsoneditor> <out.jsonl> [concurrency]
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";
import * as playwright from "playwright";

// Browser engine: chromium (the default and the engine of every committed trace), firefox or webkit (BROWSER_ENGINE).
const ENGINE = process.env.BROWSER_ENGINE || "chromium";
const engine = playwright[ENGINE];
import { ADAPTERS } from "./adapters.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const STEP_TIMEOUT = 3000;
const RECORD_TIMEOUT = 180000;

export async function settle(page) {
  for (let i = 0; i < 2; i++) {
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))));
  }
}

async function withTimeout(p, ms, what) {
  let t;
  const timer = new Promise((_, rej) => { t = setTimeout(() => rej(new Error(`timeout: ${what}`)), ms); });
  try { return await Promise.race([p, timer]); } finally { clearTimeout(t); }
}

async function mount(page, schema, readyTimeout = STEP_TIMEOUT) {
  await page.evaluate((s) => window.__mount(s), schema);
  await page.waitForFunction(() => !window.__isReady || window.__isReady(), null, { timeout: readyTimeout });
  await settle(page);
}

async function replayRecord(page, adapter, schema, rec) {
  const out = { rid: rec.rid, steps: [], submit: null, page_errors: [], console_errors: 0, error: null };
  try {
    await mount(page, schema);
    await page.evaluate(() => window.__resetCounters());
    const ctx = { page, schema, state: {} };
    for (const step of rec.plan) {
      let res;
      try {
        res = await adapter[step.op](ctx, step);
      } catch (e) {
        res = { status: "error", detail: String(e.message || e).split("\n")[0].slice(0, 200) };
      }
      await settle(page);
      out.steps.push({ op: step.op, path: step.path, ...res });
    }
    await page.locator(await page.evaluate(() => window.__submitSelector)).click();
    // Native constraint validation (required, pattern, min/max attributes) can stop the submit event before the
    // generator sees it; the blocking controls and their browser messages are then recorded as the rejection.
    await page.waitForFunction(() => window.__h.submit !== null, null, { timeout: 1500 }).catch(() => null);
    await page.evaluate(() => {
      if (window.__h.submit !== null) return;
      const form = document.querySelector("#app form");
      const bad = form ? [...form.elements].filter((e) => e.willValidate && !e.checkValidity()) : [];
      window.__h.submit = { accepted: false, data: window.__h.last, native_blocked: bad.length > 0,
        errors: bad.map((e) => ({ keyword: "native:" + ["valueMissing", "typeMismatch", "patternMismatch", "tooLong", "tooShort", "rangeUnderflow", "rangeOverflow", "stepMismatch", "badInput", "customError"].filter((k) => e.validity[k]).join("+"), path: e.id || e.name, message: e.validationMessage })) };
    });
    const h = await page.evaluate(() => ({ submit: window.__h.submit, events: window.__h.events, trusted: window.__h.trusted,
      untrusted: window.__h.untrusted, pageErrors: window.__h.pageErrors.slice(), consoleErrors: window.__h.consoleErrors,
      unsupported: (document.querySelector("#app").innerText.match(/Unsupported field[^\n]*/g) || []).slice(0, 5) }));
    out.submit = h.submit;
    out.events = h.events;
    out.trusted_events = h.trusted;
    out.untrusted_events = h.untrusted;
    out.page_errors = h.pageErrors;
    out.console_errors = h.consoleErrors;
    out.unsupported_text = h.unsupported;
  } catch (e) {
    out.error = String(e.message || e).split("\n")[0].slice(0, 300);
  }
  return out;
}

async function rawVerdict(page, schema, value) {
  if (!(await page.evaluate(() => typeof window.__rawValidate === "function"))) return null;
  return page.evaluate(([s, v]) => window.__rawValidate(s, v), [schema, value]);
}

export async function run(casesPath, generator, outPath, concurrency = 4) {
  const adapter = ADAPTERS[generator];
  if (!adapter) throw new Error(`unknown generator ${generator}`);
  const { cases } = JSON.parse(readFileSync(casesPath, "utf8"));
  const url = pathToFileURL(join(HERE, "dist", `${generator}.html`)).href;
  const browser = await engine.launch({ headless: true });
  const meta = { generator, browser: browser.version(), playwright: JSON.parse(readFileSync(join(HERE, "node_modules/playwright/package.json"), "utf8")).version };
  const queue = cases.slice();
  const rows = [];
  async function worker() {
    const context = await browser.newContext({ locale: "en-US", timezoneId: "UTC", serviceWorkers: "block" });
    await context.route(/^(?!file:)/, (route) => route.abort());
    // Generated defaults (JSON Editor's uuid widget) draw on Math.random, Date.now and performance.now; all three are
    // pinned so traces repeat.
    await context.clock.setFixedTime(new Date("2026-01-01T00:00:00Z"));
    await context.addInitScript(() => {
      let a = 0x9e3779b9;
      performance.now = () => 0;
      Math.random = () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    });
    const page = await context.newPage();
    page.setDefaultTimeout(STEP_TIMEOUT);
    for (let c = queue.shift(); c; c = queue.shift()) {
      await page.goto(url);
      meta.version = await page.evaluate(() => window.__generator.version);
      for (const rec of c.records) {
        page.__aborted = false;
        const r = await withTimeout(replayRecord(page, adapter, c.schema, rec), RECORD_TIMEOUT, rec.rid)
          .catch(async (e) => {
            // Stop the abandoned replay before the page is reused, so that it cannot type into the next record.
            page.__aborted = true;
            await new Promise((res) => setTimeout(res, 500));
            await page.goto(url);
            return { rid: rec.rid, steps: [], submit: null, error: String(e.message || e) };
          });
        r.case = c.case;
        r.generator = generator;
        r.raw = await rawVerdict(page, c.schema, rec.value).catch((e) => ({ compileError: String(e.message || e) }));
        rows.push(r);
      }
    }
    await context.close();
  }
  await Promise.all(Array.from({ length: concurrency }, worker));
  await browser.close();
  rows.sort((a, b) => (a.rid < b.rid ? -1 : a.rid > b.rid ? 1 : 0));
  writeFileSync(outPath, rows.map((r) => JSON.stringify(r)).join("\n") + "\n");
  return meta;
}

// Render probe: mount each schema in an empty form and record whether it renders, how many controls it shows, and any
// runtime error. Used for the public schemas, whose records are not replayed.
export async function renderAll(schemasPath, generator, outPath) {
  const { schemas } = JSON.parse(readFileSync(schemasPath, "utf8"));
  const browser = await engine.launch({ headless: true });
  const context = await browser.newContext({ locale: "en-US", timezoneId: "UTC", serviceWorkers: "block" });
  await context.route(/^(?!file:)/, (route) => route.abort());
  await context.clock.setFixedTime(new Date("2026-01-01T00:00:00Z"));
  const page = await context.newPage();
  // Errors from file:// scripts reach window.onerror as an opaque "Script error."; Playwright reports the real message.
  let pageErrors = [];
  page.on("pageerror", (e) => pageErrors.push(String(e.message || e).split("\n")[0].slice(0, 200)));
  let aborted = [];
  page.on("requestfailed", (r) => aborted.push(r.url().slice(0, 120)));
  const url = pathToFileURL(join(HERE, "dist", `${generator}.html`)).href;
  const rows = [];
  for (const s of schemas) {
    await page.goto(url);
    pageErrors = [];
    aborted = [];
    const row = { name: s.name, generator, rendered: false, controls: 0, page_errors: [], console_errors: 0, error: null };
    try {
      await withTimeout(mount(page, s.schema, 15000), 20000, s.name);
      const h = await page.evaluate(() => ({
        controls: document.querySelectorAll("#app input, #app select, #app textarea").length,
        text: document.querySelector("#app").innerText.match(/Unsupported field[^\n]*/g) || [],
        pageErrors: window.__h.pageErrors.slice(), consoleErrors: window.__h.consoleErrors }));
      Object.assign(row, { rendered: true, controls: h.controls, unsupported_fields: h.text.length, unsupported_text: h.text.slice(0, 3), console_errors: h.consoleErrors });
    } catch (e) {
      row.error = String(e.message || e).split("\n")[0].slice(0, 200);
    }
    row.page_errors = pageErrors.slice();
    if (row.page_errors.length) row.rendered = false;
    row.blocked_requests = aborted.slice(0, 5);
    rows.push(row);
  }
  await browser.close();
  writeFileSync(outPath, rows.map((r) => JSON.stringify(r)).join("\n") + "\n");
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  if (process.argv[2] === "--render") {
    await renderAll(process.argv[3], process.argv[4], process.argv[5]);
    process.exit(0);
  }
  const [casesPath, generator, outPath, conc] = process.argv.slice(2);
  const meta = await run(casesPath, generator, outPath, Number(conc || 4));
  process.stdout.write(JSON.stringify(meta) + "\n");
}
