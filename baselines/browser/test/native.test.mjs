// The headless rjsf native profile: same validator choice as the page, fresh per version, draft-04 not compiled,
// $ref siblings applied, ajv-formats asserting a format outside the draft.
import { test } from "node:test";
import assert from "node:assert/strict";
import { nativeVerdicts } from "../native.mjs";

const S7 = "http://json-schema.org/draft-07/schema#";

test("valid and invalid records, and a version that shares an $id with another", () => {
  const v1 = { $schema: S7, $id: "https://example.org/a.json", type: "object", properties: { n: { type: "integer", maximum: 9 } } };
  const v2 = { ...v1, properties: { n: { type: "integer", maximum: 1 } } };
  const rows = nativeVerdicts([{ case: "a@0", schema: v1, records: [{ rid: "r0", value: { n: 5 } }] },
    { case: "a@1", schema: v2, records: [{ rid: "r1", value: { n: 5 } }] }]);
  assert.deepEqual(rows[0].errors, []);
  assert.equal(rows[1].errors[0].keyword, "maximum");
});

test("draft-04 is not compiled; $ref siblings and byte are asserted", () => {
  const d4 = { $schema: "http://json-schema.org/draft-04/schema#", type: "object" };
  const sib = { $schema: S7, definitions: { s: { type: "string" } }, properties: { x: { $ref: "#/definitions/s", maxLength: 1 }, b: { type: "string", format: "byte" } } };
  const rows = nativeVerdicts([{ case: "d4", schema: d4, records: [{ rid: "a", value: {} }] },
    { case: "s", schema: sib, records: [{ rid: "b", value: { x: "ab" } }, { rid: "c", value: { b: "***" } }] }]);
  assert.ok(rows[0].compileError);
  assert.equal(rows[1].errors[0].keyword, "maxLength");
  assert.equal(rows[2].errors[0].params.format, "byte");
});
