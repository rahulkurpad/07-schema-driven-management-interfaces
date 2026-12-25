import { JSONEditor } from "@json-editor/json-editor";
import { installHarness } from "./harness.js";

const h = installHarness();
let editor = null;
// Default JSON Editor configuration. It validates with its own validator, not Ajv. The submit button is added by the
// harness because JSON Editor has none; it calls the documented validate() and getValue().
window.__generator = { name: "jsoneditor", version: "__JSONEDITOR_VERSION__" };
window.__mount = (schema) => {
  h.submit = null; h.last = undefined; h.ready = false; h.pageErrors.length = 0; h.consoleErrors = 0;
  if (editor) { editor.destroy(); editor = null; }
  const el = document.getElementById("app");
  el.innerHTML = "<div id='__editor'></div><button id='__submit' type='button'>Submit</button>";
  editor = new JSONEditor(document.getElementById("__editor"), { schema });
  editor.on("ready", () => { h.ready = true; h.last = editor.getValue(); });
  editor.on("change", () => { if (h.ready) h.last = editor.getValue(); });
  document.getElementById("__submit").addEventListener("click", () => {
    const errors = editor.validate().map((e) => ({ keyword: e.property, path: e.path, message: e.message }));
    h.submit = { accepted: errors.length === 0, data: editor.getValue(), errors };
  });
};
// Load path for the transition replay: the editor opens with a stored record as its start value (the documented startval
// option), as an application does when it edits a saved record. The replay then clicks Submit.
window.__mountData = (schema, data) => {
  h.submit = null; h.last = undefined; h.ready = false; h.pageErrors.length = 0; h.consoleErrors = 0;
  if (editor) { editor.destroy(); editor = null; }
  const el = document.getElementById("app");
  el.innerHTML = "<div id='__editor'></div><button id='__submit' type='button'>Submit</button>";
  editor = new JSONEditor(document.getElementById("__editor"), { schema, startval: data });
  editor.on("ready", () => { h.ready = true; h.last = editor.getValue(); });
  editor.on("change", () => { if (h.ready) h.last = editor.getValue(); });
  document.getElementById("__submit").addEventListener("click", () => {
    const errors = editor.validate().map((e) => ({ keyword: e.property, path: e.path, message: e.message }));
    h.submit = { accepted: errors.length === 0, data: editor.getValue(), errors };
  });
};
// JSON Editor's own validator on the raw record (validate(value) on a detached editor), and the value setValue() keeps.
window.__rawValidate = (schema, record) => new Promise((resolve) => {
  const holder = document.createElement("div");
  const ed = new JSONEditor(holder, { schema });
  ed.on("ready", () => {
    const errors = ed.validate(record).map((e) => ({ keyword: e.property, path: e.path, message: e.message }));
    ed.setValue(record);
    const value = ed.getValue();
    ed.destroy();
    resolve({ errors, value });
  });
});
window.__isReady = () => Boolean(h.ready);
window.__submitSelector = "#__submit";
