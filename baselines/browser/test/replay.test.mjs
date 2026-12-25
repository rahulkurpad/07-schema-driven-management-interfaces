// End-to-end check of the replay harness on two small records per generator, in the same local headless Chromium.
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { run } from "../replay.mjs";

const schema = {
  $schema: "https://json-schema.org/draft/2020-12/schema",
  type: "object",
  properties: { name: { type: "string", minLength: 3 }, tags: { type: "array", items: { type: "string" } } },
  required: ["name"],
};
const plan = (v) => [
  { op: "set", path: ["name"], value: v.name, type: "string" },
  { op: "items", path: ["tags"], n: v.tags.length },
  ...v.tags.map((t, i) => ({ op: "set", path: ["tags", i], value: t, type: "string" })),
];
const records = [{ name: "alpha", tags: ["x1", "y2"] }, { name: "ab", tags: [] }]
  .map((value, i) => ({ rid: `t/${i}`, kind: i ? "invalid" : "valid", value, plan: plan(value) }));

for (const generator of ["rjsf", "jsoneditor"]) {
  test(`${generator}: typed input is stored, a short name is rejected, events are trusted`, async () => {
    const dir = mkdtempSync(join(tmpdir(), "replay-"));
    writeFileSync(join(dir, "cases.json"), JSON.stringify({ cases: [{ case: "t", schema, records }] }));
    const meta = await run(join(dir, "cases.json"), generator, join(dir, "out.jsonl"), 1);
    assert.equal(meta.generator, generator);
    const rows = readFileSync(join(dir, "out.jsonl"), "utf8").trim().split("\n").map((l) => JSON.parse(l));
    assert.equal(rows.length, 2);
    const [ok, bad] = rows;
    assert.ok(ok.steps.every((s) => s.status === "ok"), JSON.stringify(ok.steps));
    assert.equal(ok.submit.accepted, true);
    assert.deepEqual(ok.submit.data, records[0].value);
    assert.ok(ok.trusted_events > 0);
    assert.equal(ok.untrusted_events, 0);
    assert.equal(bad.submit.accepted, false);
    assert.deepEqual(ok.page_errors, []);
  });
}
