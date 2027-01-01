"""Validation profiles on every (record, form version) pair of the transition plan, and the cause of every disagreement.

Profiles (schemaui.profiles): six (the reference), standard (draft-aware, every format the draft defines, ECMA-262
regular expressions), strict2020 (every 2020-12 format in every draft, Python re), rjsf native (headless, on the
bundled schema, baselines/browser/native.mjs) and jsoneditor native (from the load traces, where a replay exists).

For each pair that the reference (six) and another profile judge differently, the cause is found by counterfactual
switching: the six profile is re-run on the bundled schema with one known difference switched on at a time, then two at
a time, then all candidates together, and the smallest set that reproduces the other profile's verdict is the cause.
The differences are $ref siblings applied in drafts that ignore them, ECMA-262 regular expressions, the draft's format
set, the 2020-12 format set, formats outside the draft (all 2020-12 formats plus OpenAPI byte, int32 and int64, as
ajv-formats asserts them), whole-number floats accepted as integers, and draft-07 keywords on a draft-06 schema. A
native compile error is its own cause; a pair that no switch explains is "unexplained", with the native keywords.

Also checks the bundle: the reference verdict on schemaui.external.bundle() must equal the verdict with the pinned
registry. Writes results/validator_profiles.csv (one row per pair), results/validator_profiles.json (agreement tables,
cause counts, examples, bundle fidelity); with --corpus compose, the same under results/compose/.
Usage: validator_profiles.py [--plan PATH] [--out PREFIX] [--corpus schemastore|compose] [--traces DIR]
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import re  # noqa: E402

import referencing.exceptions  # noqa: E402
from jsonschema import Draft7Validator, Draft202012Validator, FormatChecker  # noqa: E402
from jsonschema.validators import extend, validator_for  # noqa: E402

from schemaui import external, profiles  # noqa: E402
from schemaui.formats import reference_format_checker  # noqa: E402
from schemaui.refs import Model, validation_schema  # noqa: E402
from schemaui.schema_util import ANNOTATIONS  # noqa: E402

BROWSER = ROOT / "baselines" / "browser"
OUT = ROOT / "results"
PAIRS = ("six", "standard", "strict2020", "rjsf", "jsoneditor")


SWITCHES = ("siblings", "regex", "formats", "formats2020", "ajvformats", "integer", "draft7")
LABEL = {"siblings": "draft: $ref siblings applied", "regex": "regex dialect (ECMA-262)", "formats": "format",
         "formats2020": "format", "ajvformats": "format (outside the draft)", "integer": "numeric: whole-number float as integer",
         "draft7": "draft: draft-07 keywords on a draft-06 schema"}
_B64 = re.compile(r"^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$")


def apply_siblings(x):
    """Rewrite {"$ref": r, k: v, ...} into {"allOf": [{"$ref": r}], k: v, ...}, so that siblings apply in any draft."""
    if isinstance(x, dict):
        y = {k: apply_siblings(v) for k, v in x.items()}
        if isinstance(y.get("$ref"), str) and len([k for k in y if k not in ANNOTATIONS and k != "$ref"]) > 0:
            r = y.pop("$ref")
            y["allOf"] = [{"$ref": r}] + list(y.get("allOf", []))
        return y
    if isinstance(x, list):
        return [apply_siblings(v) for v in x]
    return x


def switched(model: Model, on: frozenset):
    """The six profile with the named differences switched on, on the bundled schema (equivalent to the pinned
    registry, see bundle_fidelity)."""
    key = "_sw_" + "+".join(sorted(on))
    v = model.__dict__.get(key)
    if v is not None:
        return v
    schema = external.bundle(validation_schema(model), model.ext, model.name)
    base = validator_for(schema, default=Draft202012Validator)
    draft = profiles._CLASS_DRAFT.get(base, "2020-12")
    if "siblings" in on:
        schema = apply_siblings(schema)
    cls = Draft7Validator if ("draft7" in on and draft == "draft-06") else base
    if "regex" in on:
        cls = profiles._standard_class(cls)
    if "integer" in on:
        cls = extend(cls, type_checker=cls.TYPE_CHECKER.redefine("integer", lambda c, i: Draft7Validator.TYPE_CHECKER.is_type(i, "integer")))
    fc = FormatChecker(formats=())
    six = reference_format_checker()
    fc.checkers.update(six.checkers)
    if "formats" in on:
        fc.checkers.update(profiles.standard_checker(draft).checkers)
    if "formats2020" in on:
        fc.checkers.update(Draft202012Validator.FORMAT_CHECKER.checkers)
    if "ajvformats" in on:
        fc.checkers.update(profiles.standard_checker("2020-12").checkers)
        fc.checks("byte")(lambda v: not isinstance(v, str) or bool(_B64.match(v)))
        fc.checks("int32")(lambda v: not isinstance(v, (int, float)) or isinstance(v, bool) or -2**31 <= v < 2**31)
        fc.checks("int64")(lambda v: not isinstance(v, (int, float)) or isinstance(v, bool) or -2**63 <= v < 2**63)
    v = cls(schema, format_checker=fc)
    model.__dict__[key] = v
    return v


def sverdict(model, on, value) -> int:
    try:
        return int(switched(model, frozenset(on)).is_valid(value))
    except referencing.exceptions.Unresolvable:
        return -1


def _formats_in(model, on, value) -> list[str]:
    out = set()

    def walk(e):
        if e.validator == "format":
            out.add(str(e.validator_value))
        for c in e.context or []:
            walk(c)
    try:
        for e in switched(model, frozenset(on)).iter_errors(value):
            walk(e)
    except referencing.exceptions.Unresolvable:
        pass
    return sorted(out)


CANDIDATES = {"standard": ("formats", "regex"), "strict2020": ("formats2020",),
              "rjsf": ("siblings", "regex", "formats", "ajvformats", "integer", "draft7"),
              "jsoneditor": ("siblings", "regex", "formats", "ajvformats", "integer", "draft7")}


def explain(model: Model, value, other: str, six: int, target: int, native: dict | None = None) -> str:
    """Smallest set of switched differences that turns the six verdict into the other profile's verdict; single
    switches first, then pairs, then all candidates together. A native compile error is its own cause."""
    if native is not None and native.get("compileError") is not None:
        if other == "jsoneditor":
            return "generator: validator did not finish (" + str(native["compileError"])[:40] + ")"
        if profiles.draft_of(model.reference_schema()) == "draft-04":
            return "draft-04 schema not compiled"
        msg = native["compileError"]
        if "no schema with key or ref" in msg:
            return "schema not compiled: $schema " + str(model.reference_schema().get("$schema", "")).rstrip("#") + " not loaded in the Ajv class"
        return "schema not compiled: " + ("legacy id keyword" if 'keyword "id"' in msg else msg[:40])
    if sverdict(model, (), value) != six:
        return "external reference (bundle differs)"
    cands = CANDIDATES[other]
    tried = [(c,) for c in cands] + [(a, b) for i, a in enumerate(cands) for b in cands[i + 1:]] + [tuple(cands)]
    for on in tried:
        if sverdict(model, on, value) == target:
            parts = []
            for c in on:
                if c.startswith(("formats", "ajvformats")):
                    rej = on if target == 0 else ()
                    names = _formats_in(model, rej, value) if target == 0 else _formats_in(model, (), value)
                    if target == 0:
                        names = sorted(set(names) - set(_formats_in(model, (), value)))
                    parts.append(LABEL[c] + (":" + "+".join(names) if names else ""))
                else:
                    parts.append(LABEL[c])
            return " & ".join(parts)
    nerr = (native or {}).get("errors") or []
    if any("Unsupported" in str(e.get("message", "")) for e in nerr):
        return "generator: unsupported keyword reported as an error (" + "+".join(sorted({str(e.get("keyword")) for e in nerr})) + ")"
    if six == 0:
        leaf = profiles.leaf_errors("six", model, value)
        if leaf and all(e["keyword"] == "additionalProperties" and "/allOf/" in "/" + e["schema_path"] for e in leaf):
            return "composition: closed allOf members, merged by the generator"
    kws = sorted({str(e.get("keyword")) for e in nerr}) if native else []
    return "unexplained" + (" (native keywords: " + "+".join(kws) + ")" if kws else "")


def load_plan(path: Path | None) -> dict:
    import run_transitions as rt
    if path is None:
        raw = gzip.decompress((rt.DATA / "plan.json.gz").read_bytes())
        manifest = json.loads((rt.DATA / "manifest.json").read_text())
        if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
            raise SystemExit("plan differs from its manifest")
        return json.loads(raw)
    return json.loads(gzip.decompress(path.read_bytes()))


def models_of(plan: dict) -> dict[str, Model]:
    from run_transitions import version_models
    return version_models(plan)


def pairs_of(plan: dict) -> list[dict]:
    out = []
    for s in plan["schemas"]:
        trs = {t["tid"]: t for t in s["transitions"]}
        for r in s["records"]:
            t = trs[r["transition"]]
            for form in ("old", "new"):
                out.append({"pair": f"{r['rid']}@{form}", "schema": s["schema"], "vid": f"{s['schema']}@{t[form]}", "value": r["value"],
                            "plan_ref": r[f"ref_{form}"]})
    return out


_MODELS: dict[str, Model] = {}


def _init(plan_path, corpus):
    global _MODELS
    import run_transitions as rt
    rt.configure(corpus)
    _MODELS = models_of(load_plan(plan_path))


def _python_verdicts(p: dict) -> dict:
    m = _MODELS[p["vid"]]
    out = {"pair": p["pair"]}
    for prof in ("six", "standard", "strict2020"):
        out[prof] = profiles.verdict(prof, m, p["value"])
    bm = Model(m.name, external.bundle(m.doc, m.ext, m.name), "#")
    out["six_bundle"] = profiles.verdict("six", bm, p["value"])
    out["causes"] = {}
    for b in ("standard", "strict2020"):
        if out["six"] >= 0 and out[b] >= 0 and out["six"] != out[b]:
            out["causes"][f"six|{b}"] = explain(m, p["value"], b, out["six"], out[b])
    return out


def rjsf_native(plan: dict, models: dict[str, Model]) -> dict[str, dict]:
    cases: dict[str, list] = defaultdict(list)
    for p in pairs_of(plan):
        cases[p["vid"]].append({"rid": p["pair"], "value": p["value"]})
    with tempfile.TemporaryDirectory(prefix="native-") as tmp:
        cj = Path(tmp) / "cases.json"
        m = models
        cj.write_text(json.dumps({"cases": [{"case": vid, "schema": external.bundle(m[vid].doc, m[vid].ext, m[vid].name), "records": recs}
                                            for vid, recs in sorted(cases.items())]}))
        outp = Path(tmp) / "native.jsonl"
        proc = subprocess.run(["node", "native.mjs", str(cj), str(outp)], cwd=BROWSER, capture_output=True, text=True)
        if proc.returncode != 0:
            raise SystemExit(f"native.mjs failed:\n{proc.stderr[-2000:]}")
        return {r["rid"]: r for r in (json.loads(x) for x in outp.read_text().splitlines() if x.strip())}


def jsoneditor_native(trace_dir: Path) -> dict[str, dict]:
    path = trace_dir / "traces_load_jsoneditor.jsonl.gz"
    if not path.exists():
        return {}
    out = {}
    with gzip.open(path, "rt") as f:
        for line in f:
            r = json.loads(line)
            raw = r.get("raw") or {}
            if raw.get("compileError"):
                out[r["rid"]] = {"compileError": raw["compileError"]}
            elif raw.get("errors") is not None:
                out[r["rid"]] = {"errors": raw["errors"]}
    return out


def nverdict(n: dict | None) -> int:
    if n is None:
        return -2
    if n.get("compileError") is not None:
        return -1
    return int(not n.get("errors"))


def main() -> int:
    plan_path = Path(sys.argv[sys.argv.index("--plan") + 1]) if "--plan" in sys.argv else None
    prefix = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "validator_profiles"
    corpus = sys.argv[sys.argv.index("--corpus") + 1] if "--corpus" in sys.argv else "schemastore"
    import run_transitions as rt
    rt.configure(corpus)
    trace_dir = Path(sys.argv[sys.argv.index("--traces") + 1]) if "--traces" in sys.argv else rt.TR
    res = rt.RES
    plan = load_plan(plan_path)
    models = models_of(plan)
    ps = pairs_of(plan)
    with ProcessPoolExecutor(min(8, os.cpu_count() or 1), initializer=_init, initargs=(plan_path, corpus)) as ex:
        py = {r["pair"]: r for r in ex.map(_python_verdicts, ps, chunksize=64)}
    rn = rjsf_native(plan, models)
    jn = jsoneditor_native(trace_dir)
    rows = []
    causes: dict[str, Counter] = defaultdict(Counter)
    examples: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for p in ps:
        v = py[p["pair"]]
        m = models[p["vid"]]
        row = {"pair": p["pair"], "schema": p["schema"], "version": p["vid"], "draft": profiles.draft_of(m.reference_schema()),
               "external": int(bool(external.documents(m.ext))), "plan_six": p["plan_ref"],
               "six": v["six"], "standard": v["standard"], "strict2020": v["strict2020"], "six_bundle": v["six_bundle"],
               "rjsf": nverdict(rn.get(p["pair"])), "jsoneditor": nverdict(jn.get(p["pair"]))}
        for k, c in v["causes"].items():
            row[f"cause_{k.replace('|', '_')}"] = c
        for g in ("rjsf", "jsoneditor"):
            n = rn.get(p["pair"]) if g == "rjsf" else jn.get(p["pair"])
            c = ""
            if n is not None and row["six"] >= 0 and row[g] != row["six"]:
                c = explain(m, p["value"], g, row["six"], row[g] if row[g] >= 0 else -9, n)
            row[f"cause_six_{g}"] = c
        rows.append(row)
        for k in [k for k in row if k.startswith("cause_") and row[k]]:
            causes[k][row[k]] += 1
            ex_ = examples[k][row[k]]
            if len(ex_) < 3:
                leaf = profiles.leaf_errors("standard" if "standard" in k else ("strict2020" if "strict" in k else "six"), m, p["value"])
                ex_.append({"pair": p["pair"], "leaf": leaf[:3]})
    cols = ["pair", "schema", "version", "draft", "external", "plan_six", "six", "standard", "strict2020", "six_bundle", "rjsf", "jsoneditor",
            "cause_six_standard", "cause_six_strict2020", "cause_standard_strict2020", "cause_six_rjsf", "cause_six_jsoneditor"]
    with open(res / f"{prefix}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(rows)

    def table(a, b):
        rs = [r for r in rows if r[a] >= 0 and r[b] >= 0]
        c = Counter((r[a], r[b]) for r in rs)
        return {"n": len(rs), "both_valid": c[(1, 1)], "first_only": c[(1, 0)], "second_only": c[(0, 1)], "both_invalid": c[(0, 0)],
                "agree": (c[(1, 1)] + c[(0, 0)]) / len(rs) if rs else None,
                "first_unavailable": sum(1 for r in rows if r[a] < 0), "second_unavailable": sum(1 for r in rows if r[b] < 0)}
    out = {
        "pairs": len(rows), "drafts": dict(Counter(r["draft"] for r in rows)),
        "plan_six_matches_six": sum(1 for r in rows if r["plan_six"] == r["six"]),
        "agreement": {f"{a}|{b}": table(a, b) for a, b in (("six", "standard"), ("six", "strict2020"), ("standard", "strict2020"),
                                                         ("six", "rjsf"), ("standard", "rjsf"), ("six", "jsoneditor"), ("standard", "jsoneditor"),
                                                         ("rjsf", "jsoneditor"))},
        "unavailable": {g: dict(Counter(r[g] for r in rows if r[g] < 0)) for g in ("six", "rjsf", "jsoneditor")},
        "bundle_fidelity": {"pairs": sum(1 for r in rows if r["external"]), "differs": sum(1 for r in rows if r["external"] and r["six"] != r["six_bundle"])},
        "causes": {k: dict(sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))) for k, v in sorted(causes.items())},
        "examples": {k: dict(v) for k, v in sorted(examples.items())},
        "profiles": profiles.__doc__.strip().split("\n\n", 1)[0],
    }
    (res / f"{prefix}.json").write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n")
    print(json.dumps({k: out[k] for k in ("pairs", "agreement", "bundle_fidelity", "causes")}, indent=1)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
