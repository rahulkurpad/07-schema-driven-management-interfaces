// Transition replay over real schema histories. Three commands, all in the same local headless Chromium and with the
// same page setup as replay.mjs (file:// only, other requests aborted, clock, Math.random and performance.now pinned):
//   render <versions.json> <generator> <out.jsonl> [concurrency]   mount every schema version in an empty form
//   load   <cases.json> <generator> <out.jsonl> [concurrency]      open each record as the form's initial data, click Submit
//   typed  <cases.json> <generator> <out.jsonl> [concurrency]      enter each record through input events (replay.mjs run, one child process per case)
// The typed command runs replay.mjs unchanged. The load command differs only in how the record reaches the form.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { spawn } from "node:child_process";
import { tmpdir } from "node:os";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";
import * as playwright from "playwright";

// Browser engine: chromium (the default and the engine of every committed trace), firefox or webkit (BROWSER_ENGINE).
const ENGINE = process.env.BROWSER_ENGINE || "chromium";
const engine = playwright[ENGINE];
import { run, settle } from "./replay.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
// Mount budget per version; MOUNT_TIMEOUT_MS overrides it (the committed runs use the default).
const MOUNT_TIMEOUT = Number(process.env.MOUNT_TIMEOUT_MS || 15000);
const RECORD_TIMEOUT = 60000;

async function withTimeout(p, ms, what) {
  let t;
  const timer = new Promise((_, rej) => { t = setTimeout(() => rej(new Error(`timeout: ${what}`)), ms); });
  try { return await Promise.race([p, timer]); } finally { clearTimeout(t); }
}

async function newPage(browser) {
  const context = await browser.newContext({ locale: "en-US", timezoneId: "UTC", serviceWorkers: "block" });
  await context.route(/^(?!file:)/, (route) => route.abort());
  await context.clock.setFixedTime(new Date("2026-01-01T00:00:00Z"));
  await context.addInitScript(() => {
    let a = 0x9e3779b9;
    performance.now = () => 0;
    Math.random = () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  });
  const page = await context.newPage();
  page.setDefaultTimeout(3000);
  page.__errors = [];
  // Errors from file:// scripts reach window.onerror as an opaque "Script error."; Playwright reports the real message.
  page.on("pageerror", (e) => page.__errors.push(String(e.message || e).split("\n")[0].slice(0, 200)));
  return { context, page };
}

// Mount, then wait until the generator is ready or reports a page error.
async function mountWith(page, fn, schema, data) {
  page.__errors = [];
  await page.evaluate(([f, s, d]) => { window.__h.pageErrors.length = 0; window[f](s, d); }, [fn, schema, data]);
  await page.waitForFunction(() => (!window.__isReady || window.__isReady()) || window.__h.pageErrors.length > 0, null, { timeout: MOUNT_TIMEOUT }).catch(() => null);
  await settle(page);
  return page.evaluate(() => ({ ready: !window.__isReady || window.__isReady(), pageErrors: window.__h.pageErrors.slice() }));
}

function meta(browser, generator) {
  return { generator, engine: ENGINE, browser: browser.version(), playwright: JSON.parse(readFileSync(join(HERE, "node_modules/playwright/package.json"), "utf8")).version, node: process.version };
}

const GOTO_TIMEOUT = 30000;

// A page that is still busy with an abandoned mount cannot navigate; such a page is replaced by a fresh one, and the item
// that failed is reported through onError.
async function pool(items, concurrency, browser, fn, onError) {
  const queue = items.slice();
  async function worker() {
    let { context, page } = await newPage(browser);
    for (let it = queue.shift(); it; it = queue.shift()) {
      try {
        await fn(page, it);
      } catch (e) {
        const again = onError(it, String(e.message || e).split("\n")[0].slice(0, 200));
        if (Array.isArray(again)) queue.push(...again);
        await context.close().catch(() => null);
        ({ context, page } = await newPage(browser));
      }
    }
    await context.close();
  }
  await Promise.all(Array.from({ length: concurrency }, worker));
}

export async function render(versionsPath, generator, outPath, concurrency = 8) {
  const { versions } = JSON.parse(readFileSync(versionsPath, "utf8"));
  const url = pathToFileURL(join(HERE, "dist", `${generator}.html`)).href;
  const browser = await engine.launch({ headless: true });
  const m = meta(browser, generator);
  const rows = [];
  await pool(versions, concurrency, browser, async (page, v) => {
    await page.goto(url, { timeout: GOTO_TIMEOUT });
    m.version = await page.evaluate(() => window.__generator.version);
    const row = { vid: v.vid, generator, rendered: false, controls: 0, page_errors: [], ready: false, error: null };
    try {
      const st = await withTimeout(mountWith(page, "__mount", v.schema, undefined), MOUNT_TIMEOUT + 5000, v.vid);
      const h = await page.evaluate(() => ({ controls: document.querySelectorAll("#app input, #app select, #app textarea").length,
        unsupported: (document.querySelector("#app").innerText.match(/Unsupported field[^\n]*/g) || []).length }));
      Object.assign(row, { ready: st.ready, controls: h.controls, unsupported_fields: h.unsupported });
    } catch (e) {
      row.error = String(e.message || e).split("\n")[0].slice(0, 200);
    }
    row.page_errors = [...new Set(page.__errors)].slice(0, 3);
    row.rendered = row.ready && !row.page_errors.length && !row.error;
    rows.push(row);
    // A mount that ran out of time may still occupy the page; replace the page before the next version.
    if (row.error && row.error.startsWith("timeout")) throw new Error("recycle");
  }, (v, msg) => {
    if (msg !== "recycle") rows.push({ vid: v.vid, generator, rendered: false, controls: 0, page_errors: [], ready: false, error: `page did not respond: ${msg}` });
    return [];
  });
  await browser.close();
  rows.sort((a, b) => (a.vid < b.vid ? -1 : a.vid > b.vid ? 1 : 0));
  writeFileSync(outPath, rows.map((r) => JSON.stringify(r)).join("\n") + "\n");
  return m;
}

async function loadRecord(page, schema, rec) {
  const out = { rid: rec.rid, submit: null, page_errors: [], console_errors: 0, error: null };
  page.__errors = [];
  try {
    const st = await mountWith(page, "__mountData", schema, rec.value);
    if (!st.ready) throw new Error(st.pageErrors[0] || "form not ready");
    await page.evaluate(() => window.__resetCounters());
    const initial = await page.evaluate(() => window.__h.last);
    await page.locator(await page.evaluate(() => window.__submitSelector)).click();
    await page.waitForFunction(() => window.__h.submit !== null, null, { timeout: 3000 }).catch(() => null);
    await page.evaluate(() => {
      if (window.__h.submit !== null) return;
      const form = document.querySelector("#app form");
      const bad = form ? [...form.elements].filter((e) => e.willValidate && !e.checkValidity()) : [];
      window.__h.submit = { accepted: false, data: window.__h.last, native_blocked: bad.length > 0,
        errors: bad.map((e) => ({ keyword: "native:" + ["valueMissing", "typeMismatch", "patternMismatch", "tooLong", "tooShort", "rangeUnderflow", "rangeOverflow", "stepMismatch", "badInput", "customError"].filter((k) => e.validity[k]).join("+"), path: e.id || e.name, message: e.validationMessage })) };
    });
    const h = await page.evaluate(() => ({ submit: window.__h.submit, events: window.__h.events, trusted: window.__h.trusted,
      untrusted: window.__h.untrusted, pageErrors: window.__h.pageErrors.slice(), consoleErrors: window.__h.consoleErrors }));
    Object.assign(out, { initial, submit: h.submit, events: h.events, trusted_events: h.trusted, untrusted_events: h.untrusted,
      page_errors: h.pageErrors, console_errors: h.consoleErrors });
  } catch (e) {
    out.error = String(e.message || e).split("\n")[0].slice(0, 300);
  }
  // Page errors as Playwright reports them (the in-page handler sees only "Script error." for file:// scripts).
  out.pw_errors = [...new Set(page.__errors)].slice(0, 3);
  return out;
}

export async function load(casesPath, generator, outPath, concurrency = 8) {
  const { cases } = JSON.parse(readFileSync(casesPath, "utf8"));
  const url = pathToFileURL(join(HERE, "dist", `${generator}.html`)).href;
  const browser = await engine.launch({ headless: true });
  const m = meta(browser, generator);
  const rows = [];
  await pool(cases, concurrency, browser, async (page, c) => {
    await page.goto(url, { timeout: GOTO_TIMEOUT });
    m.version = await page.evaluate(() => window.__generator.version);
    for (const rec of c.records) {
      const r = await withTimeout(loadRecord(page, c.schema, rec), RECORD_TIMEOUT, rec.rid)
        .catch((e) => ({ rid: rec.rid, submit: null, error: String(e.message || e), abandoned: true }));
      r.case = c.case;
      r.generator = generator;
      if (r.abandoned) {
        // The page may still be running the abandoned replay; the rest of this case is reported, not replayed, on it.
        delete r.abandoned;
        rows.push(r);
        throw new Error(`abandoned after ${rec.rid}`);
      }
      r.raw = await withTimeout(page.evaluate(([s, v]) => (typeof window.__rawValidate === "function" ? window.__rawValidate(s, v) : null), [c.schema, rec.value]), RECORD_TIMEOUT, "raw")
        .catch((e) => ({ compileError: String(e.message || e).split("\n")[0].slice(0, 200) }));
      rows.push(r);
    }
  }, (c, msg) => {
    // The records of the case that were not replayed yet go back to the queue on a fresh page; a record whose own
    // navigation failed is reported.
    const done = new Set(rows.map((r) => r.rid));
    const rest = c.records.filter((rec) => !done.has(rec.rid));
    if (!msg.startsWith("abandoned") && rest.length) {
      rows.push({ rid: rest[0].rid, case: c.case, generator, submit: null, error: `page did not respond: ${msg}` });
      rest.shift();
    }
    return rest.length ? [{ ...c, records: rest }] : [];
  });
  await browser.close();
  rows.sort((a, b) => (a.rid < b.rid ? -1 : a.rid > b.rid ? 1 : 0));
  writeFileSync(outPath, rows.map((r) => JSON.stringify(r)).join("\n") + "\n");
  return m;
}

// Typed replay with one child process per schema version, each running replay.mjs's run() unchanged with one worker.
// A page that stops responding makes run() fail for its whole case; the case is then replayed one record per child, and
// a record whose own child fails is reported as a runtime failure.
function child(args, timeoutMs) {
  return new Promise((resolve) => {
    const p = spawn(process.execPath, [fileURLToPath(import.meta.url), ...args], { stdio: ["ignore", "pipe", "pipe"] });
    let out = "", err = "";
    p.stdout.on("data", (d) => { out += d; });
    p.stderr.on("data", (d) => { err += d; });
    const t = setTimeout(() => p.kill("SIGKILL"), timeoutMs);
    p.on("close", (code) => { clearTimeout(t); resolve({ code, out, err }); });
  });
}

export async function typedIsolated(casesPath, generator, outPath, concurrency = 8) {
  const { cases } = JSON.parse(readFileSync(casesPath, "utf8"));
  const dir = mkdtempSync(join(tmpdir(), "typed-"));
  const rows = [];
  let m = null, n = 0;
  const firstLine = (s) => (s.split("\n").find((l) => /Error|error/.test(l)) || s.split("\n")[0] || "").slice(0, 200);
  async function one(c, split) {
    const f = join(dir, `c${n++}`);
    writeFileSync(f + ".json", JSON.stringify({ cases: [c] }));
    const r = await child(["typed-one", f + ".json", generator, f + ".jsonl"], (c.records.length * 180 + 120) * 1000);
    if (r.code === 0) {
      m = m || JSON.parse(r.out.trim().split("\n").pop());
      for (const line of readFileSync(f + ".jsonl", "utf8").split("\n")) if (line.trim()) rows.push(JSON.parse(line));
      return [];
    }
    if (split && c.records.length > 1) return c.records.map((rec) => ({ ...c, records: [rec], single: true }));
    for (const rec of c.records) rows.push({ rid: rec.rid, case: c.case, generator, steps: [], submit: null, error: `page did not respond: ${firstLine(r.err)}` });
    return [];
  }
  const queue = cases.slice();
  async function worker() {
    for (let c = queue.shift(); c; c = queue.shift()) queue.push(...(await one(c, !c.single)));
  }
  await Promise.all(Array.from({ length: concurrency }, worker));
  rmSync(dir, { recursive: true, force: true });
  rows.sort((a, b) => (a.rid < b.rid ? -1 : a.rid > b.rid ? 1 : 0));
  writeFileSync(outPath, rows.map((r) => JSON.stringify(r)).join("\n") + "\n");
  return { ...(m || {}), engine: ENGINE, orchestration: "one child process per schema version" };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const [cmd, input, generator, outPath, conc] = process.argv.slice(2);
  const n = Number(conc || 8);
  let m;
  if (cmd === "render") m = await render(input, generator, outPath, n);
  else if (cmd === "load") m = await load(input, generator, outPath, n);
  else if (cmd === "typed") m = { ...(await typedIsolated(input, generator, outPath, n)), node: process.version };
  else if (cmd === "typed-one") m = { ...(await run(input, generator, outPath, 1)), node: process.version };
  else throw new Error(`unknown command ${cmd}`);
  process.stdout.write(JSON.stringify(m) + "\n");
}
