"""Freeze the transition browser replay plan before any browser run.

The plan covers every one of the pinned SchemaStore transitions (consecutive distinct contents of a file). For each
transition it draws records from the old and from the new version with the seeded sampler, using the same seeds as the
compatibility analysis in scripts/public_history.py (hist:<schema>:<k>:old and :new, 20 per side), and labels each
record by the reference validator under both versions. Records are selected by that label only, never by a browser
outcome:

* load set: per side, the first LOAD_PER_CLASS records valid under both versions and the first LOAD_PER_CLASS records
  valid under their own version only (stale for old records, new-only for new records);
* typed set: per side, the first record of each of the two classes.

Every selected record is replayed into the form of its own version (control) and of the other version (migration:
old record into the new form, new record into the old form). Each record also carries its error keywords under the
strict2020 and standard validation profiles (schemaui.profiles), which are never used to select or classify. Every
validator resolves the external references of a version from the pinned copies of data/public/external/.

Writes data/transitions/plan.json.gz (gzip, mtime 0) and data/transitions/manifest.json with the SHA-256 of the
decompressed plan, the counts and the sampler settings. With --corpus compose, the same plan is built for the
compose-spec history into data/transitions/compose/. Usage: build_transition_plan.py [--corpus schemastore|compose]
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import referencing.exceptions  # noqa: E402

from schemaui.browser import build_plan  # noqa: E402
from schemaui.corpus import history_rows  # noqa: E402
from schemaui.diff import diff_schemas, normalize  # noqa: E402
from schemaui.formatoracle import strict_errors  # noqa: E402
from schemaui.profiles import profile_errors  # noqa: E402
from schemaui.instances import valid_instances  # noqa: E402
from schemaui.refs import Model, validator_for_model  # noqa: E402

OUT = ROOT / "data" / "transitions"
POOL = 20
LOAD_PER_CLASS = 3
TYPED_PER_CLASS = 1
FAMILIES = ("tightening", "loosening", "structural", "composition", "annotation", "additive", "refactor", "unsupported")


def family_of(c) -> str:
    # Same rule as scripts/public_history.py.
    if c.annotation:
        return "annotation"
    if c.kind.startswith("other:"):
        return "unsupported"
    if c.kind == "property-added":
        return "additive"
    if c.kind.startswith(("oneOf", "anyOf")):
        return "composition"
    if c.backward and c.forward:
        return "structural"
    if c.backward:
        return "tightening"
    if c.forward:
        return "loosening"
    return "refactor"


def change_class(fam: dict[str, int]) -> str:
    """Schema-only stratum of a transition, from the differ's families (no instance and no outcome is used)."""
    n = sum(fam.values())
    if n == 0:
        return "no_change"
    if fam["annotation"] == n:
        return "annotation_only"
    if fam["additive"] + fam["annotation"] == n:
        return "additive"
    return "other_change"


def reference_errors(model: Model, value) -> list[str]:
    try:
        return sorted({f"format:{e.validator_value}" if e.validator == "format" else str(e.validator)
                       for e in validator_for_model(model).iter_errors(value)})
    except referencing.exceptions.Unresolvable:
        return ["unresolvable"]


def ref_ok(model: Model, value) -> int:
    errs = reference_errors(model, value)
    if errs == ["unresolvable"]:
        return -1
    return int(not errs)


def plan_or_none(model: Model, value):
    """Entry plan for the typed mode; None when the planner cannot resolve a reference of the schema."""
    try:
        return build_plan(model, value)
    except (referencing.exceptions.Unresolvable, Exception):  # noqa: BLE001 - any planner failure makes the record unplannable
        return None


def label(old: Model, new: Model, value) -> dict:
    return {"ref_old": ref_ok(old, value), "ref_new": ref_ok(new, value),
            "ref_errors_old": reference_errors(old, value), "ref_errors_new": reference_errors(new, value),
            "strict_errors_old": strict_errors(old, value), "strict_errors_new": strict_errors(new, value),
            "standard_errors_old": profile_errors("standard", old, value), "standard_errors_new": profile_errors("standard", new, value)}


def _schema_plan(entry: dict) -> dict:
    rows = history_rows(ROOT, entry)
    name = entry["file"][:-5]
    versions: list[dict] = []
    last = None
    for r in rows:
        if r["sha256"] == last:
            continue
        last = r["sha256"]
        versions.append({"index": len(versions), "commit": r["commit"], "date": r["date"], "sha256": r["sha256"],
                         "model": Model(name, json.loads(r["text"]), "#", f"{name}@{r['commit']}")})
    transitions = []
    records = []
    for k in range(1, len(versions)):
        old, new = versions[k - 1]["model"], versions[k]["model"]
        changes = diff_schemas(normalize(old.doc, old.root_schema()), normalize(new.doc, new.root_schema()))
        fam = {f: 0 for f in FAMILIES}
        for c in changes:
            fam[family_of(c)] += 1
        tid = f"{name}/{k}"
        sel = {"load": 0, "typed": 0}
        pools = {}
        for side, model, seed in (("old", old, f"hist:{name}:{k}:old"), ("new", new, f"hist:{name}:{k}:new")):
            pool, _ = valid_instances(model, POOL, seed)
            labelled = []
            for i, v in enumerate(pool):
                lab = label(old, new, v)
                own = lab["ref_old"] if side == "old" else lab["ref_new"]
                other = lab["ref_new"] if side == "old" else lab["ref_old"]
                if own != 1 or other < 0:
                    continue
                labelled.append((i, v, lab, "both" if other == 1 else ("stale" if side == "old" else "new_only")))
            pools[side] = len(pool)
            for cls in ("both", "stale" if side == "old" else "new_only"):
                of_cls = [x for x in labelled if x[3] == cls]
                for j, (i, v, lab, _c) in enumerate(of_cls[:LOAD_PER_CLASS]):
                    modes = ["load"] + (["typed"] if j < TYPED_PER_CLASS else [])
                    for m in modes:
                        sel[m] += 1
                    records.append({"rid": f"{tid}/{side}/{i}", "transition": tid, "schema": name, "k": k, "side": side,
                                    "pool_index": i, "validity": cls, "modes": modes, "value": v, **lab,
                                    "plan_old": plan_or_none(old, v), "plan_new": plan_or_none(new, v)})
        transitions.append({"tid": tid, "schema": name, "k": k, "old": versions[k - 1]["index"], "new": versions[k]["index"],
                            "commit_old": versions[k - 1]["commit"], "commit_new": versions[k]["commit"], "date": versions[k]["date"],
                            "changes": len(changes), "families": fam, "change_class": change_class(fam),
                            "pool_old": pools["old"], "pool_new": pools["new"], "selected_load": sel["load"], "selected_typed": sel["typed"]})
    return {"schema": name, "file": entry["file"],
            "versions": [{k: v for k, v in x.items() if k != "model"} for x in versions],
            "transitions": transitions, "records": records}


def main() -> int:
    global OUT
    corpus = sys.argv[sys.argv.index("--corpus") + 1] if "--corpus" in sys.argv else "schemastore"
    if corpus != "schemastore":
        OUT = OUT / corpus
    prov = json.loads((ROOT / "data/public/provenance.json").read_text())
    entries = sorted(prov[corpus], key=lambda e: e["file"])
    with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as ex:
        schemas = list(ex.map(_schema_plan, entries))
    plan = {"pool": POOL, "load_per_class": LOAD_PER_CLASS, "typed_per_class": TYPED_PER_CLASS, "schemas": schemas}
    text = json.dumps(plan, sort_keys=True, separators=(",", ":")) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(OUT / "plan.json.gz", "wb", mtime=0) as f:
        f.write(text.encode())
    recs = [r for s in schemas for r in s["records"]]
    trs = [t for s in schemas for t in s["transitions"]]
    count = lambda mode, cls=None: sum(1 for r in recs if mode in r["modes"] and (cls is None or r["validity"] == cls))  # noqa: E731
    manifest = {
        "corpus": corpus,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "schemas": len(schemas), "versions": sum(len(s["versions"]) for s in schemas), "transitions": len(trs),
        "change_class": {c: sum(1 for t in trs if t["change_class"] == c) for c in ("no_change", "annotation_only", "additive", "other_change")},
        "records": {m: {"all": count(m), "both": count(m, "both"), "stale": count(m, "stale"), "new_only": count(m, "new_only")} for m in ("load", "typed")},
        "transitions_without_records": sum(1 for t in trs if t["selected_load"] == 0),
        "pool": POOL, "load_per_class": LOAD_PER_CLASS, "typed_per_class": TYPED_PER_CLASS,
        "seeds": "hist:<schema>:<k>:old and hist:<schema>:<k>:new, as in scripts/public_history.py",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(json.dumps(manifest, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
