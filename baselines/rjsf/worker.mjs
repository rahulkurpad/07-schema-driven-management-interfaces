// Headless react-jsonschema-form baseline and Ajv validator. Reads one JSON request per line on stdin, writes one JSON reply per line.
// Request:  {id, schema, instances: [...], render: <instance or null>}
// Reply:    {id, results: [{errors: n, raw_errors: n, value}], html, draft}
// errors:     Ajv errors on the form state that rjsf computes with getDefaultFormState (what rjsf would submit).
// raw_errors: Ajv errors on the instance itself, with rjsf's validator, so validator and form state can be separated.
import readline from "node:readline";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import Form from "@rjsf/core";
import { getDefaultFormState } from "@rjsf/utils";
import { customizeValidator } from "@rjsf/validator-ajv8";
import Ajv2020 from "ajv/dist/2020.js";
import Ajv2019 from "ajv/dist/2019.js";
import AjvDraft7 from "ajv";
import AjvDraft4 from "ajv-draft-04";

// The draft is chosen from "$schema" the same way the Python reference validator chooses it; 2020-12 is the default.
function draftOf(schema) {
  const s = String((schema && schema.$schema) || "");
  if (s.includes("draft-04")) return "draft-04";
  if (s.includes("draft-06") || s.includes("draft-07")) return "draft-07";
  if (s.includes("2019-09")) return "2019-09";
  return "2020-12";
}
const CLASSES = { "draft-04": AjvDraft4, "draft-07": AjvDraft7, "2019-09": Ajv2019, "2020-12": Ajv2020 };
const validators = {};
function validatorFor(draft, fresh) {
  // Ajv refuses a second schema with the same $id, and snapshots of one public schema share it, so such schemas get a new validator.
  if (fresh) return customizeValidator({ AjvClass: CLASSES[draft], ajvOptionsOverrides: { strict: false } });
  if (!validators[draft]) {
    validators[draft] = customizeValidator({ AjvClass: CLASSES[draft], ajvOptionsOverrides: { strict: false } });
  }
  return validators[draft];
}

function evaluate(validator, schema, instance) {
  const value = getDefaultFormState(validator, schema, instance, schema);
  const { errors } = validator.validateFormData(value, schema);
  const raw = validator.rawValidation(schema, instance);
  // rjsf swallows schema compile errors and returns no errors; treat that as a failure of the whole version.
  if (raw.validationError) throw new Error(String(raw.validationError.message || raw.validationError));
  const rawErrors = raw.errors || [];
  const first = rawErrors.length ? rawErrors[0] : null;
  const kw = first ? String(first.keyword || first.name || "") : "";
  const detail = first && kw === "format" && first.params ? "format:" + first.params.format : kw;
  return { errors: errors.length, raw_errors: rawErrors.length, raw_kw: detail,
           raw_first: first ? { keyword: kw, path: first.instancePath || first.property || "", schemaPath: first.schemaPath || "" } : null, value };
}

function handle(req) {
  const draft = draftOf(req.schema);
  const out = { id: req.id, results: [], html: null, draft };
  try {
    const validator = validatorFor(draft, Boolean(req.schema && (req.schema.$id || req.schema.id)));
    for (const inst of req.instances) out.results.push(evaluate(validator, req.schema, inst));
    if (req.render !== null && req.render !== undefined) {
      out.html = renderToStaticMarkup(React.createElement(Form, { schema: req.schema, formData: req.render, validator }));
    }
  } catch (e) {
    out.error = String(e && e.message ? e.message : e).slice(0, 300);
  }
  return out;
}

const rl = readline.createInterface({ input: process.stdin });
rl.on("line", (line) => {
  if (!line.trim()) return;
  process.stdout.write(JSON.stringify(handle(JSON.parse(line))) + "\n");
});
