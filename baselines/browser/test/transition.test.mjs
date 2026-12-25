// End-to-end check of the transition commands: render a schema, open a stored record as initial data and submit it,
// once into the schema it was made for and once into a tightened version that makes it stale.
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { load, render, typedIsolated } from "../transition.mjs";

const v1 = {
  $schema: "https://json-schema.org/draft/2020-12/schema",
  type: "object",
  properties: { name: { type: "string" }, size: { type: "integer" } },
  required: ["name"],
};
const v2 = { ...v1, properties: { ...v1.properties, size: { type: "integer", maximum: 5 } } };
const broken = { $schema: v1.$schema, type: "object", properties: { a: { $ref: "https://example.org/x.json" } } };
const rows = (p) => readFileSync(p, "utf8").trim().split("\n").map((l) => JSON.parse(l));

for (const generator of ["rjsf", "jsoneditor"]) {
  test(`${generator}: render, load into own and tightened form`, async () => {
    const dir = mkdtempSync(join(tmpdir(), "transition-"));
    writeFileSync(join(dir, "v.json"), JSON.stringify({ versions: [{ vid: "a@0", schema: v1 }, { vid: "a@1", schema: broken }] }));
    await render(join(dir, "v.json"), generator, join(dir, "r.jsonl"), 2);
    const [ok, bad] = rows(join(dir, "r.jsonl"));
    assert.equal(ok.rendered, true);
    assert.equal(bad.rendered, false);
    const value = { name: "alpha", size: 9 };
    writeFileSync(join(dir, "c.json"), JSON.stringify({ cases: [{ case: "a@0", schema: v1, records: [{ rid: "r@old", value }] },
      { case: "a@1", schema: v2, records: [{ rid: "r@new", value }] }] }));
    await load(join(dir, "c.json"), generator, join(dir, "l.jsonl"), 2);
    const [own, cross] = rows(join(dir, "l.jsonl")).sort((a, b) => (a.rid < b.rid ? 1 : -1));
    assert.equal(own.rid, "r@old");
    assert.equal(own.submit.accepted, true);
    assert.deepEqual(own.submit.data, value);
    assert.ok(own.trusted_events > 0);
    assert.equal(cross.submit.accepted, false);
  });

  test(`${generator}: typed replay in a child process enters the record`, async () => {
    const dir = mkdtempSync(join(tmpdir(), "transition-"));
    const value = { name: "alpha" };
    const plan = [{ op: "set", path: ["name"], value: "alpha", type: "string" }];
    writeFileSync(join(dir, "t.json"), JSON.stringify({ cases: [{ case: "a@0", schema: v1, records: [{ rid: "r@old", value, plan }] }] }));
    const m = await typedIsolated(join(dir, "t.json"), generator, join(dir, "t.jsonl"), 1);
    assert.equal(m.generator, generator);
    const [r] = rows(join(dir, "t.jsonl"));
    assert.equal(r.submit.accepted, true);
    assert.equal(r.submit.data.name, value.name);
    assert.ok(r.trusted_events > 0);
  });
}
