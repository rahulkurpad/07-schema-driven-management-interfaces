import React from "react";
import { createRoot } from "react-dom/client";
import Form from "@rjsf/core";
import defaultValidator, { customizeValidator } from "@rjsf/validator-ajv8";
import Ajv2020 from "ajv/dist/2020.js";
import { installHarness } from "./harness.js";

const h = installHarness();
let root = null;
// Default rjsf configuration (draft-07 Ajv from @rjsf/validator-ajv8). For 2020-12 schemas the validator is built with
// Ajv's 2020 class, as the rjsf documentation describes for that draft.
const v2020 = customizeValidator({ AjvClass: Ajv2020 });
function validatorFor(schema) {
  return String((schema && schema.$schema) || "").includes("2020-12") ? v2020 : defaultValidator;
}
window.__generator = { name: "rjsf", version: "__RJSF_VERSION__" };
window.__mount = (schema) => {
  h.submit = null; h.last = null; h.pageErrors.length = 0; h.consoleErrors = 0;
  const validator = validatorFor(schema);
  const el = document.getElementById("app");
  if (root) root.unmount();
  el.innerHTML = "";
  root = createRoot(el);
  root.render(
    <Form schema={schema} validator={validator}
      onChange={(e) => { h.last = e.formData; }}
      onSubmit={(e) => { h.submit = { accepted: true, data: e.formData, errors: [] }; }}
      onError={(errs) => { h.submit = { accepted: false, data: h.last, errors: errs.map((x) => ({ keyword: x.name, path: x.property, message: x.message })) }; }} />
  );
};
// Load path for the transition replay: the form opens with a stored record as its initial data, as an application does
// when it edits a saved record. The record is never typed; the replay then clicks Submit.
window.__mountData = (schema, data) => {
  h.submit = null; h.last = data; h.pageErrors.length = 0; h.consoleErrors = 0;
  const validator = validatorFor(schema);
  const el = document.getElementById("app");
  if (root) root.unmount();
  el.innerHTML = "";
  root = createRoot(el);
  root.render(
    <Form schema={schema} validator={validator} formData={data}
      onChange={(e) => { h.last = e.formData; }}
      onSubmit={(e) => { h.submit = { accepted: true, data: e.formData, errors: [] }; }}
      onError={(errs) => { h.submit = { accepted: false, data: h.last, errors: errs.map((x) => ({ keyword: x.name, path: x.property, message: x.message })) }; }} />
  );
};
window.__rawValidate = (schema, record) => {
  const r = validatorFor(schema).rawValidation(schema, record);
  if (r.validationError) return { compileError: String(r.validationError.message || r.validationError) };
  return { errors: (r.errors || []).map((x) => ({ keyword: x.keyword, path: x.instancePath, params: x.params })) };
};
window.__submitSelector = "button[type=submit]";
