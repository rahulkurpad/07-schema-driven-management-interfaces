// The rjsf native validation profile, headless: the validator of src/rjsf-app.jsx (the default @rjsf/validator-ajv8
// validator, or the one built with Ajv's 2020 class for 2020-12 schemas), one fresh validator per schema version so that
// no compiled schema is reused across versions that share an $id. No page, no network.
// Usage: node native.mjs <cases.json> <out.jsonl>   cases: {cases: [{case, schema, records: [{rid, value}]}]}
// Output, one line per record: {rid, case, compileError} or {rid, case, errors: [{keyword, instancePath, schemaPath, params}]}
import { readFileSync, writeFileSync } from "node:fs";
import { customizeValidator } from "@rjsf/validator-ajv8";
import Ajv2020 from "ajv/dist/2020.js";

export function validatorFor(schema) {
  return String((schema && schema.$schema) || "").includes("2020-12") ? customizeValidator({ AjvClass: Ajv2020 }) : customizeValidator();
}

export function nativeVerdicts(cases) {
  const rows = [];
  for (const c of cases) {
    const v = validatorFor(c.schema);
    for (const rec of c.records) {
      const r = v.rawValidation(c.schema, rec.value);
      if (r.validationError) rows.push({ rid: rec.rid, case: c.case, compileError: String(r.validationError.message || r.validationError).slice(0, 200) });
      else rows.push({ rid: rec.rid, case: c.case, errors: (r.errors || []).map((e) => ({ keyword: e.keyword, instancePath: e.instancePath, schemaPath: e.schemaPath, params: e.params })) });
    }
  }
  return rows;
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())) {
  const [input, out] = process.argv.slice(2);
  const { cases } = JSON.parse(readFileSync(input, "utf8"));
  const rows = nativeVerdicts(cases);
  writeFileSync(out, rows.map((r) => JSON.stringify(r)).join("\n") + "\n");
  process.stdout.write(JSON.stringify({ records: rows.length, ajv: JSON.parse(readFileSync(new URL("node_modules/ajv/package.json", import.meta.url))).version }) + "\n");
}
