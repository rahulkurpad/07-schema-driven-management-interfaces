// Generator adapters: turn one abstract plan step into browser input on the rendered form.
// Pointer and keyboard actions go through Playwright's input pipeline (trusted events). Native <select> elements
// cannot be operated by keyboard or pointer in headless Chromium, so they are set with Playwright's selectOption,
// which sets the value and dispatches input and change events from script; those steps carry via: "selectOption".
// Step results: ok, approx (closest entry a user can make, e.g. null as an empty field), widget_changed (the widget
// holds a different value than typed), unenterable (the control cannot take this value), no_control, error.

const SINGLE_LINE = /[\n\r]/;
const DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
const DATETIME = /^(\d{4})-(\d{2})-(\d{2})[Tt ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:[Zz]|[+-]\d{2}:\d{2})?$/;

async function info(loc) {
  return loc.evaluate((e) => ({ tag: e.tagName.toLowerCase(), locked: Boolean(e.readOnly || e.disabled), type: (e.getAttribute("type") || "").toLowerCase(), value: e.value,
    checked: e.checked, multiple: e.multiple, options: e.tagName === "SELECT" ? [...e.options].map((o) => ({ text: o.text.trim(), value: o.value })) : null }));
}

// One frame after every key, so that each keystroke is handled before the next one, as with a person typing.
export async function frame(page) {
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))));
}

async function keys(page, text) {
  for (const ch of text) {
    if (page.__aborted) throw new Error("aborted");
    await page.keyboard.type(ch);
    await frame(page);
  }
}

async function typeText(page, loc, text) {
  await loc.click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.press("Backspace");
  await frame(page);
  await keys(page, text);
}

// A click in the middle of a date input lands on a segment that depends on the layout; the left edge selects the month.
async function clickStart(loc) {
  const box = await loc.boundingBox();
  await loc.click({ position: { x: 6, y: box ? box.height / 2 : 5 } });
}

async function typeDate(page, loc, m) {
  await clickStart(loc);
  await keys(page, m[2] + m[3] + m[1]);
}

async function typeDateTime(page, loc, m) {
  let hh = Number(m[4]);
  const ampm = hh >= 12 ? "P" : "A";
  hh = hh % 12 || 12;
  await clickStart(loc);
  await keys(page, m[2] + m[3] + m[1]);
  await page.keyboard.press("ArrowRight");
  await keys(page, String(hh).padStart(2, "0") + m[5] + ampm);
}

// Enter a scalar into whatever control the generator rendered.
async function setControl(page, loc, step) {
  const v = step.value;
  const el = await info(loc);
  if (el.locked) return { status: "unenterable", detail: "read-only or disabled control", read: el.value };
  if (el.tag === "input" && el.type === "checkbox") {
    if (typeof v !== "boolean") return { status: "unenterable", detail: "checkbox" };
    if (el.checked !== v) await loc.click();
    return { status: "ok", action: "click", read: (await info(loc)).checked };
  }
  if (el.tag === "select") {
    const s = v === null ? "null" : String(v);
    const opt = el.options.find((o) => o.text === s) || el.options.find((o) => o.value === s);
    if (!opt) return { status: "unenterable", detail: `no option ${JSON.stringify(s).slice(0, 40)}` };
    await loc.selectOption({ value: opt.value });
    return { status: "ok", action: "selectOption", via: "selectOption", read: opt.text };
  }
  if (el.tag !== "input" && el.tag !== "textarea") return { status: "unenterable", detail: el.tag };
  if (v === null) {
    await typeText(page, loc, "");
    await page.keyboard.press("Tab");
    return { status: "approx", action: "leave-empty", read: (await info(loc)).value };
  }
  if (typeof v === "object") return { status: "unenterable", detail: "structured value in a text control" };
  const text = String(v);
  if (el.tag === "input" && SINGLE_LINE.test(text)) return { status: "unenterable", detail: "line break in single-line input" };
  if (el.type === "date") {
    const m = DATE.exec(text);
    if (!m) return { status: "unenterable", detail: "not a date for a date picker" };
    await typeDate(page, loc, m);
  } else if (el.type === "datetime-local") {
    const m = DATETIME.exec(text);
    if (!m) return { status: "unenterable", detail: "not a date-time for a date-time picker" };
    await typeDateTime(page, loc, m);
  } else {
    await typeText(page, loc, text);
  }
  const read = (await info(loc)).value;
  await page.keyboard.press("Tab");
  const same = read === text || (el.type === "date" && read === text) || (el.type === "number" && read !== "" && Number(read) === Number(text));
  return { status: same ? "ok" : "widget_changed", action: "type", read };
}

async function exists(page, sel) {
  return (await page.locator(sel).count()) > 0;
}

// rjsf: element ids are "root" followed by "_<segment>" per path segment.
const rid = (path) => "root" + path.map((p) => "_" + p).join("");
const css = (id) => `[id="${id.replace(/"/g, '\\"')}"]`;

export const rjsf = {
  async branch({ page, state }, step) {
    state["branch:" + rid(step.path)] = true;
    const sel = css(`${rid(step.path)}__${step.keyword.toLowerCase()}_select`);
    if (!(await exists(page, sel))) return { status: "no_control", detail: "no branch selector" };
    await page.locator(sel).selectOption({ index: step.index });
    return { status: "ok", action: "selectOption", via: "selectOption", read: step.index };
  },
  async items({ page, state }, step) {
    const id = rid(step.path);
    if (await exists(page, `select[multiple]${css(id)}`)) { state[id] = "multiselect"; return { status: "ok", action: "none", detail: "multiple select" }; }
    const add = css(`${id}__add`);
    const count = () => page.evaluate((p) => {
      const re = new RegExp("^" + p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "_(\\d+)$");
      return [...document.querySelectorAll("[id]")].filter((e) => re.test(e.id)).length;
    }, id);
    const boxes = page.locator(`input[type=checkbox][id^="${id}-"]`);
    if (!(await exists(page, add)) && (await boxes.count()) > 0) { state[id] = "checkboxes"; return { status: "ok", action: "none", detail: "checkbox group" }; }
    let have = await count();
    let guard = 0;
    while (have < step.n && guard++ < step.n + 3) {
      if (!(await exists(page, add))) return { status: have ? "unenterable" : "no_control", detail: `no add button at ${have} items` };
      await page.locator(add).click();
      have = await count();
    }
    while (have > step.n && guard++ < 50) {
      const rm = css(`${id}_${have - 1}__remove`);
      if (!(await exists(page, rm)) || (await page.locator(rm).isDisabled())) return { status: "unenterable", detail: `cannot go below ${have} items` };
      await page.locator(rm).click();
      const now = await count();
      if (now === have) return { status: "unenterable", detail: `cannot go below ${have} items` };
      have = now;
    }
    return { status: have === step.n ? "ok" : "unenterable", action: `items ${have}` };
  },
  async key({ page }, step) {
    const id = rid(step.path);
    const add = css(`${id}__add`);
    if (!(await exists(page, add))) return { status: "no_control", detail: "no add-property button" };
    const before = await page.locator(`input[id^="${id}_"][id$="-key"]`).evaluateAll((es) => es.map((e) => e.id));
    await page.locator(add).click();
    const keyInput = page.locator(`input[id^="${id}_"][id$="-key"]`);
    await page.waitForFunction(([p, n]) => document.querySelectorAll(`input[id^="${p}_"][id$="-key"]`).length > n, [id, before.length], { timeout: 3000 });
    const ids = await keyInput.evaluateAll((es) => es.map((e) => e.id));
    const fresh = ids.find((x) => !before.includes(x));
    const loc = page.locator(css(fresh));
    await typeText(page, loc, step.key);
    await page.keyboard.press("Tab");
    const ok = await page.locator(css(`${id}_${step.key}`)).count();
    return { status: ok ? "ok" : "widget_changed", action: "click add, type key", read: step.key };
  },
  async set({ page, state }, step) {
    const parent = rid(step.path.slice(0, -1));
    if (state[parent] === "multiselect") {
      const loc = page.locator(css(parent));
      const opts = await loc.evaluate((e) => [...e.options].map((o) => ({ text: o.text.trim(), value: o.value, on: o.selected })));
      const opt = opts.find((o) => o.text === String(step.value));
      if (!opt) return { status: "unenterable", detail: "no option for value" };
      await loc.selectOption([...opts.filter((o) => o.on).map((o) => o.value), opt.value]);
      return { status: "ok", action: "selectOption", via: "selectOption", read: step.value };
    }
    if (state[parent] === "checkboxes") {
      const box = page.locator(`input[type=checkbox][id^="${parent}-"][value="${String(step.value).replace(/"/g, '\\"')}"]`);
      const byLabel = page.locator(`label:has(input[type=checkbox][id^="${parent}-"])`).filter({ hasText: new RegExp(`^\\s*${String(step.value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*$`) }).locator("input");
      const loc = (await box.count()) ? box.first() : byLabel.first();
      if (!(await loc.count())) return { status: "unenterable", detail: "no checkbox for value" };
      if (!(await loc.isChecked())) await loc.click();
      return { status: "ok", action: "click", read: true };
    }
    const sel = css(rid(step.path));
    if (!(await exists(page, sel))) {
      if (step.value === null && state["branch:" + rid(step.path)]) return { status: "ok", action: "none", detail: "null chosen through the branch selector" };
      return { status: "no_control" };
    }
    return setControl(page, page.locator(sel).first(), step);
  },
};

// JSON Editor: containers carry data-schemapath "root.a.0.b"; inputs carry name "root[a][0][b]".
const sp = (path) => ["root", ...path].join(".");
const nm = (path) => "root" + path.map((p) => `[${p}]`).join("");

async function ownButtons(page, schemapath, cls) {
  return page.locator(`[data-schemapath="${schemapath}"] button.${cls}`).evaluateAll((es, p) => es.map((e, i) => {
    const c = e.closest("[data-schemapath]");
    return c && c.getAttribute("data-schemapath") === p && !e.closest(".property-selector") && e.offsetParent !== null ? i : -1;
  }).filter((i) => i >= 0), schemapath);
}

async function clickOwn(page, schemapath, cls) {
  const idx = await ownButtons(page, schemapath, cls);
  if (!idx.length) return false;
  await page.locator(`[data-schemapath="${schemapath}"] button.${cls}`).nth(idx[0]).click();
  return true;
}

async function countItems(page, schemapath) {
  return page.evaluate((p) => {
    const re = new RegExp("^" + p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\.(\\d+)$");
    return new Set([...document.querySelectorAll("[data-schemapath]")].map((e) => re.exec(e.getAttribute("data-schemapath"))).filter(Boolean).map((m) => m[1])).size;
  }, schemapath);
}

export const jsoneditor = {
  async branch({ page }, step) {
    const p = sp(step.path);
    const loc = page.locator(`[data-schemapath="${p}"] select.je-switcher`);
    const idx = await loc.evaluateAll((es, q) => es.map((e, i) => (e.closest("[data-schemapath]").getAttribute("data-schemapath") === q ? i : -1)).filter((i) => i >= 0), p);
    if (!idx.length) return { status: "no_control", detail: "no branch selector" };
    await loc.nth(idx[0]).selectOption({ index: step.index });
    return { status: "ok", action: "selectOption", via: "selectOption", read: step.index };
  },
  async items({ page, state }, step) {
    const p = sp(step.path);
    const multi = page.locator(`select[name="${nm(step.path)}"][multiple], select[name="${nm(step.path)}[]"]`);
    if (await multi.count()) { state[p] = "multiselect"; return { status: "ok", action: "none", detail: "multiple select" }; }
    const boxes = page.locator(`[data-schemapath="${p}"] input[type=checkbox][name^="${nm(step.path)}"]`);
    if (await boxes.count()) { state[p] = "checkboxes"; return { status: "ok", action: "none", detail: "checkbox group" }; }
    let have = await countItems(page, p);
    let guard = 0;
    while (have < step.n && guard++ < step.n + 3) {
      if (!(await clickOwn(page, p, "json-editor-btn-add"))) return { status: "no_control", detail: "no add button" };
      have = await countItems(page, p);
    }
    while (have > step.n && guard++ < 50) {
      if (!(await clickOwn(page, p, "json-editor-btn-subtract"))) return { status: "unenterable", detail: `cannot go below ${have} items` };
      const now = await countItems(page, p);
      if (now === have) return { status: "unenterable", detail: `cannot go below ${have} items` };
      have = now;
    }
    return { status: have === step.n ? "ok" : "unenterable", action: `items ${have}` };
  },
  async key({ page, state }, step) {
    const p = sp(step.path);
    if (state[p] === "json") return { status: "ok", action: "none", detail: "entered through Edit JSON" };
    if (!(await ownButtons(page, p, "json-editor-btn-edit_properties")).length) {
      // No property-name control is shown; the generator's own Edit JSON text area is the remaining route.
      if (!(await clickOwn(page, p, "json-editor-btn-edit"))) return { status: "no_control", detail: "no properties button" };
      const area = page.locator(`[data-schemapath="${p}"] textarea.je-edit-json--textarea`).filter({ visible: true }).first();
      await typeText(page, area, JSON.stringify(step.subtree));
      await clickOwn(page, p, "json-editor-btn-save");
      state[p] = "json";
      return { status: "ok", action: "edit json, type, save", via: "edit_json" };
    }
    await clickOwn(page, p, "json-editor-btn-edit_properties");
    const input = page.locator(`[data-schemapath="${p}"] .property-selector-input`).filter({ visible: true }).first();
    try { await input.waitFor({ state: "visible", timeout: 1500 }); } catch { return { status: "no_control", detail: "no property name input" }; }
    await typeText(page, input, step.key);
    const add = input.locator("xpath=following-sibling::button[contains(@class,'json-editor-btn-add')][1]");
    const disabled = await add.isDisabled({ timeout: 1000 }).catch(() => true);
    if (disabled) { await clickOwn(page, p, "json-editor-btn-edit_properties"); return { status: "unenterable", detail: "add property disabled" }; }
    await add.click({ timeout: 1500 });
    await frame(page);
    await clickOwn(page, p, "json-editor-btn-edit_properties");
    const ok = await page.locator(`[data-schemapath="${p}.${step.key}"]`).count();
    return { status: ok ? "ok" : "unenterable", action: "properties, type key, add", read: step.key };
  },
  async set({ page, state }, step) {
    const parent = sp(step.path.slice(0, -1));
    for (let k = step.path.length - 1; k >= 0; k--) {
      if (state[sp(step.path.slice(0, k))] === "json") return { status: "ok", action: "none", detail: "entered through Edit JSON" };
    }
    if (state[parent] === "multiselect") {
      const loc = page.locator(`select[name="${nm(step.path.slice(0, -1))}"], select[name="${nm(step.path.slice(0, -1))}[]"]`).first();
      const chosen = await loc.evaluate((e) => [...e.selectedOptions].map((o) => o.value));
      await loc.selectOption([...chosen, String(step.value)]);
      return { status: "ok", action: "selectOption", via: "selectOption", read: step.value };
    }
    if (state[parent] === "checkboxes") {
      const loc = page.locator(`[data-schemapath="${parent}"] input[type=checkbox][value="${String(step.value)}"]`).first();
      if (!(await loc.count())) return { status: "unenterable", detail: "no checkbox for value" };
      if (!(await loc.isChecked())) await loc.click();
      return { status: "ok", action: "click", read: true };
    }
    const p = sp(step.path);
    if (step.value === null || step.type !== undefined) {
      const sw = page.locator(`[data-schemapath="${p}"] select.je-switcher`);
      const own = await sw.evaluateAll((es, q) => es.map((e, i) => (e.closest("[data-schemapath]").getAttribute("data-schemapath") === q ? i : -1)).filter((i) => i >= 0), p);
      if (own.length) {
        const opts = await sw.nth(own[0]).evaluate((e) => [...e.options].map((o) => o.text.trim().toLowerCase()));
        const want = step.type === "integer" ? ["integer", "number"] : [step.type];
        const i = opts.findIndex((o) => want.includes(o));
        if (i >= 0) await sw.nth(own[0]).selectOption({ index: i });
        if (step.value === null) return i >= 0 ? { status: "ok", action: "selectOption", via: "selectOption", read: null } : { status: "unenterable", detail: "no null option" };
      }
    }
    const loc = page.locator(`[name="${nm(step.path)}"]`);
    if (!(await loc.count())) return { status: "no_control" };
    return setControl(page, loc.first(), step);
  },
};

export const ADAPTERS = { rjsf, jsoneditor };
