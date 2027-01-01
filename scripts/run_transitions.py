"""Transition browser replay over the pinned SchemaStore histories, and its analysis.

Reads the frozen plan (data/transitions/plan.json.gz, checked against data/transitions/manifest.json), then for each
generator (react-jsonschema-form and JSON Editor):

1. render: mounts every schema version in an empty form. A transition is supported for a generator when both of its
   versions render without a page error; its records are replayed only then. This rule is fixed in advance. Every
   page receives the version with its pinned external documents bundled in (schemaui.external.bundle); nothing is
   fetched. probe: a version whose mount ran out of the 15 s budget is mounted once more with 120 s, which separates a
   harness limitation (the budget) from a generator one (no mount at all); the probe never makes a transition supported.
2. load: opens every load-set record in the form of its own version and of the other version of its transition, as the
   form's initial data, and clicks Submit (a trusted click).
3. typed: enters every typed-set record into the same two forms through input events with the frozen adapters
   (baselines/browser/replay.mjs, unchanged).

Every replay is classified by the reference validator under the version of the form it was entered into. Writes
results/transitions/{render,traces_load,traces_typed}_<generator>.jsonl.gz, results/raw_transitions.csv and the
summaries and statistics described in docs/PROTOCOL.md (results/transition_*.csv, results/transition_stats.json,
results/transition_meta.json).

Usage: run_transitions.py [--analyze-only] [--concurrency N] [--generators rjsf,jsoneditor] [--steps render,probe,load,typed] [--no-analysis]
                          [--corpus schemastore|compose] [--engine chromium|webkit|firefox] [--sample N]
(--analyze-only reuses committed traces; the other options split a long run into parallel parts)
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
from importlib import metadata
from pathlib import Path

import numpy as np
import referencing.exceptions

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.browser import classify, value_diff  # noqa: E402
from schemaui.corpus import history_rows  # noqa: E402
from schemaui.external import bundle  # noqa: E402
from schemaui.formatoracle import strict_validator  # noqa: E402
from schemaui.refs import Model, validator_for_model  # noqa: E402
from schemaui.schema_util import jeq  # noqa: E402

GENERATORS = ("rjsf", "jsoneditor")
MODES = ("load", "typed")
BROWSER = ROOT / "baselines" / "browser"
DATA = ROOT / "data" / "transitions"
OUT = ROOT / "results"
TR = OUT / "transitions"
RES = OUT
CORPUS = "schemastore"
ENGINE = "chromium"
SAMPLE = 1


def configure(corpus: str = "schemastore", engine: str = "chromium", sample: int = 1) -> None:
    """Select the corpus (schemastore: data/transitions/, results/; compose: data/transitions/compose/, results/compose/),
    the browser engine (chromium writes the committed traces; another engine writes results/<engine>/ and its traces
    under results/transitions/<engine>/) and a transition sample (k mod sample == 1, fixed in advance; 1 keeps all)."""
    global DATA, RES, TR, CORPUS, ENGINE, SAMPLE
    CORPUS, ENGINE, SAMPLE = corpus, engine, sample
    DATA = ROOT / "data" / "transitions" if corpus == "schemastore" else ROOT / "data" / "transitions" / corpus
    sub = [x for x in (corpus if corpus != "schemastore" else "", engine if engine != "chromium" else "") if x]
    RES = OUT.joinpath(*sub) if sub else OUT
    TR = OUT.joinpath("transitions", *sub)
    RES.mkdir(parents=True, exist_ok=True)


def kept(t: dict) -> bool:
    return SAMPLE == 1 or t["k"] % SAMPLE == 1
ENTERED = {"ok", "approx", "widget_changed"}
SEED = 20261225
BOOT = 2000
OUTCOMES = ["exact", "altered", "rejected_valid", "rejected_invalid", "altered_to_valid", "stored_invalid", "not_entered",
            "runtime_failure", "timeout"]


def load_plan() -> dict:
    raw = gzip.decompress((DATA / "plan.json.gz").read_bytes())
    manifest = json.loads((DATA / "manifest.json").read_text())
    if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
        raise SystemExit("data/transitions/plan.json.gz differs from its manifest")
    return json.loads(raw)


def version_models(plan: dict) -> dict[str, Model]:
    prov = {e["file"][:-5]: e for e in json.loads((ROOT / "data/public/provenance.json").read_text())[CORPUS]}
    out: dict[str, Model] = {}
    for s in plan["schemas"]:
        by_sha = {r["sha256"]: r for r in history_rows(ROOT, prov[s["schema"]])}
        for v in s["versions"]:
            out[f"{s['schema']}@{v['index']}"] = Model(s["schema"], json.loads(by_sha[v["sha256"]]["text"]), "#", f"{s['schema']}@{v['commit']}")
    return out


def mount_schema(model: Model) -> dict:
    """The schema a generator page receives: the version with its pinned external documents bundled in (harness
    adapter, schemaui.external.bundle); a version without external references is passed unchanged."""
    return bundle(model.reference_schema(), model.ext, model.name)


PROBE_MS = 120000


def node(args: list[str], extra_env: dict | None = None) -> dict:
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(BROWSER / ".browsers"), BROWSER_ENGINE=ENGINE, **(extra_env or {}))
    proc = subprocess.run(["node", "transition.mjs", *args], cwd=BROWSER, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"transition.mjs {args[0]} failed:\n{proc.stderr[-3000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def gz_write(path: Path, src: Path) -> None:
    with open(src, "rb") as f, gzip.GzipFile(path, "wb", mtime=0) as g:
        g.write(f.read())


def gz_rows(path: Path) -> list[dict]:
    with gzip.open(path, "rt") as f:
        return [json.loads(line) for line in f if line.strip()]


def replays(plan: dict) -> list[dict]:
    """Every (record, form) pair of the plan: each record into its own version's form and into the other version's."""
    out = []
    for s in plan["schemas"]:
        trs = {t["tid"]: t for t in s["transitions"]}
        for r in s["records"]:
            t = trs[r["transition"]]
            if not kept(t):
                continue
            for form in ("old", "new"):
                out.append({"rec": r, "t": t, "form": form, "vid": f"{s['schema']}@{t[form]}",
                            "replay": f"{r['rid']}@{form}", "relation": "own" if form == r["side"] else "cross"})
    return out


def supported(render: dict[str, dict], t: dict, schema: str) -> tuple[bool, str]:
    a, b = render[f"{schema}@{t['old']}"], render[f"{schema}@{t['new']}"]
    if a["rendered"] and b["rendered"]:
        return True, ""
    return False, "both" if not (a["rendered"] or b["rendered"]) else ("old" if not a["rendered"] else "new")


def run_browser(plan: dict, models: dict[str, Model], concurrency: int, generators: tuple[str, ...], steps: tuple[str, ...]) -> None:
    """Run the selected steps (render, load, typed) for the selected generators; each step writes its traces and meta file."""
    TR.mkdir(parents=True, exist_ok=True)
    reps = replays(plan)
    with tempfile.TemporaryDirectory(prefix="transitions-") as tmp:
        tmpd = Path(tmp)
        (tmpd / "versions.json").write_text(json.dumps({"versions": [{"vid": vid, "schema": mount_schema(m)} for vid, m in sorted(models.items())]}))
        for g in generators:
            if "render" in steps:
                m = node(["render", str(tmpd / "versions.json"), g, str(tmpd / f"render_{g}.jsonl"), str(concurrency)])
                gz_write(TR / f"render_{g}.jsonl.gz", tmpd / f"render_{g}.jsonl")
                (TR / f"meta_render_{g}.json").write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")
            render = {r["vid"]: r for r in gz_rows(TR / f"render_{g}.jsonl.gz")}
            if "probe" in steps:
                # Versions whose mount ran out of the 15 s budget are mounted once more, alone, with an eight times larger
                # budget. One that mounts then is a harness limitation (time budget); one that does not is the generator's.
                slow = [{"vid": vid, "schema": mount_schema(models[vid])} for vid, r in sorted(render.items()) if (r["error"] or "").startswith("timeout")]
                (tmpd / f"probe_{g}.json").write_text(json.dumps({"versions": slow}))
                m = node(["render", str(tmpd / f"probe_{g}.json"), g, str(tmpd / f"probe_{g}.jsonl"), "4"], {"MOUNT_TIMEOUT_MS": str(PROBE_MS)}) if slow else {}
                if not slow:
                    (tmpd / f"probe_{g}.jsonl").write_text("")
                gz_write(TR / f"render_probe_{g}.jsonl.gz", tmpd / f"probe_{g}.jsonl")
                (TR / f"meta_probe_{g}.json").write_text(json.dumps({**m, "mount_timeout_ms": PROBE_MS, "versions": len(slow)}, indent=1, sort_keys=True) + "\n")
            for mode in MODES:
                if mode not in steps:
                    continue
                cases: dict[str, list] = defaultdict(list)
                for x in reps:
                    if mode not in x["rec"]["modes"] or not supported(render, x["t"], x["rec"]["schema"])[0]:
                        continue
                    rec = {"rid": x["replay"], "value": x["rec"]["value"]}
                    if mode == "typed":
                        rec["plan"] = x["rec"]["plan_old" if x["form"] == "old" else "plan_new"]
                    cases[x["vid"]].append(rec)
                cj = tmpd / f"cases_{mode}_{g}.json"
                cj.write_text(json.dumps({"cases": [{"case": vid, "schema": mount_schema(models[vid]), "records": recs}
                                                    for vid, recs in sorted(cases.items())]}))
                m = node([mode, str(cj), g, str(tmpd / f"{mode}_{g}.jsonl"), str(concurrency)])
                m["replays"] = sum(len(v) for v in cases.values())
                gz_write(TR / f"traces_{mode}_{g}.jsonl.gz", tmpd / f"{mode}_{g}.jsonl")
                (TR / f"meta_{mode}_{g}.json").write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")


def write_meta() -> dict:
    meta: dict = {"corpus": CORPUS, "engine": ENGINE, "sample": SAMPLE, "generators": {g: {p.stem.split("_")[1]: json.loads(p.read_text()) for p in sorted(TR.glob(f"meta_*_{g}.json"))} for g in GENERATORS}}
    meta["python"] = {p: metadata.version(p) for p in ("jsonschema", "rfc3339-validator", "rfc3986-validator", "fqdn", "idna",
                                                       "isoduration", "jsonpointer", "uri-template", "rfc3987-syntax", "webcolors")}
    meta["plan_sha256"] = json.loads((DATA / "manifest.json").read_text())["sha256"]
    meta["trace_sha256"] = {p.name: hashlib.sha256(gzip.decompress(p.read_bytes())).hexdigest() for p in sorted(TR.glob("*.jsonl.gz"))}
    (RES / "transition_meta.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")
    return meta


def js_norm(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: js_norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [js_norm(x) for x in v]
    return v


def ref_ok(model: Model, value) -> int:
    try:
        return int(validator_for_model(model).is_valid(value))
    except referencing.exceptions.Unresolvable:
        return -1


def strict_ok(model: Model, value) -> int:
    try:
        return int(strict_validator(model).is_valid(value))
    except referencing.exceptions.Unresolvable:
        return -1


def cause_of(outcome: str, err: str, tr: dict, raw: dict, form_errors: list[str], diff: dict, steps: list[dict]) -> str:
    """Mechanism label for a replay that is not exact or a correct rejection; fixed rules, first match wins."""
    if outcome in ("exact", "rejected_invalid"):
        return ""
    if outcome == "timeout":
        return "harness time budget"
    if outcome == "runtime_failure":
        if tr.get("page_errors") or tr.get("pw_errors"):
            return "page error"
        if "locator.click" in err:
            return "Submit not clickable within 3 s (form not mounted or page busy)"
        return "no submit result"
    if outcome == "not_entered":
        bad = [s for s in steps if s["status"] not in ENTERED]
        if any("read-only" in str(s.get("detail", "")) for s in bad):
            return "read-only generated value"
        if any(s["op"] == "key" for s in bad):
            return "property name cannot be added"
        return "no control for a value"
    if outcome == "rejected_valid":
        if raw.get("compileError") or form_errors == ["None"]:
            return "validator cannot compile the schema"
        if "native:valueMissing" in "+".join(form_errors):
            return "browser required check on an omitted optional object"
        if any(e.startswith("native:") for e in form_errors):
            return "browser constraint check"
        if diff["added"]:
            return "values added for absent fields"
        if any(e.startswith("format") or e == "pattern" for e in form_errors):
            return "validator dialect (format or pattern)"
        return "generator validator: " + "+".join(form_errors)[:40]
    if diff["added"] and not diff["lost"] and not diff["changed"]:
        return "values added for absent fields"
    if diff["lost"] and not diff["changed"]:
        return "values dropped"
    if diff["changed"]:
        return "values changed"
    return "stored as entered" if outcome == "stored_invalid" else "other"


def limitation(r: dict, probe: dict | None, model: Model) -> str:
    """Who a failed mount is attributed to, by fixed rules: the schema (a reference to a file absent at the commit),
    the harness (a mount that finished within the probe's larger budget, or a page that stopped responding) or the
    generator (any other page error, or a mount that did not finish within the probe's budget either)."""
    if r["rendered"]:
        return ""
    err = ((r["page_errors"] or [r["error"] or ""])[0] or "")
    from schemaui.external import missing
    if missing(model.ext) and any(u.rsplit("/", 1)[-1] in err for u in missing(model.ext)):
        return "schema: reference to a file absent at the commit"
    if err.startswith("timeout"):
        if probe and probe.get("rendered"):
            return "harness: mount time budget"
        return f"generator: mount did not finish in {PROBE_MS // 1000} s"
    if err.startswith("page did not respond"):
        return "harness: page did not respond"
    if "external ref" in err or "Could not find a definition" in err:
        return "harness: external document not provided"
    return "generator: page error"


def classify_row(x: dict, tr: dict, mode: str, g: str, model: Model) -> dict:
    rec, t = x["rec"], x["t"]
    ref_f = rec["ref_old"] if x["form"] == "old" else rec["ref_new"]
    strict_f = int(not (rec["strict_errors_old"] if x["form"] == "old" else rec["strict_errors_new"]))
    standard_f = int(not (rec["standard_errors_old"] if x["form"] == "old" else rec["standard_errors_new"]))
    sub = tr.get("submit") or {}
    steps = tr.get("steps") or []
    err = tr.get("error") or ""
    if mode == "typed":
        plan = rec["plan_old" if x["form"] == "old" else "plan_new"] or []
        entered = len(steps) == len(plan) and all(s["status"] in ENTERED for s in steps)
    else:
        entered = True
    accepted = bool(sub.get("accepted"))
    stored = sub.get("data") if sub else None
    equal = accepted and jeq(js_norm(stored), js_norm(rec["value"]))
    ref_stored = ref_ok(model, js_norm(stored)) if accepted and stored is not None else -1
    if err.startswith("timeout:"):
        outcome = "timeout"
    elif err or tr.get("page_errors") or tr.get("pw_errors") or not sub:
        outcome = "runtime_failure"
    else:
        outcome = classify(ref_f, entered, accepted, equal, ref_stored)
    diff = value_diff(js_norm(rec["value"]), js_norm(stored)) if accepted and stored is not None else {"lost": [], "changed": [], "added": []}
    raw = tr.get("raw") or {}
    gen_ok = -1 if raw.get("errors") is None else int(not raw["errors"])
    statuses = Counter(s["status"] for s in steps)
    form_errors = sorted({str(e.get("keyword")) for e in sub.get("errors") or []})
    cause = cause_of(outcome, err, tr, raw, form_errors, diff, steps)
    return {
        "replay": x["replay"], "generator": g, "mode": mode, "schema": rec["schema"], "transition": t["tid"], "k": t["k"],
        "change_class": t["change_class"], "side": rec["side"], "validity": rec["validity"], "form": x["form"], "relation": x["relation"],
        "direction": "" if x["relation"] == "own" else ("backward" if rec["side"] == "old" else "forward"),
        "ref_form": ref_f, "strict_form": strict_f, "standard_form": standard_f, "gen_validator_ok": gen_ok, "outcome": outcome,
        "accepted": int(accepted), "equal": int(equal), "ref_stored": ref_stored,
        "lost": len(diff["lost"]), "changed": len(diff["changed"]), "added": len(diff["added"]),
        "silent_loss": int(outcome in ("altered", "altered_to_valid", "stored_invalid") and len(diff["lost"]) + len(diff["changed"]) > 0),
        "steps": len(steps), "steps_not_entered": sum(v for k, v in statuses.items() if k not in ENTERED),
        "select_steps": sum(1 for s in steps if s.get("via") == "selectOption"),
        "trusted_events": tr.get("trusted_events", 0), "untrusted_events": tr.get("untrusted_events", 0),
        "page_errors": len(tr.get("page_errors") or []) + len(tr.get("pw_errors") or []), "console_errors": tr.get("console_errors", 0),
        "error": (err or ((tr.get("pw_errors") or tr.get("page_errors") or [""])[0]))[:120],
        "form_errors": "+".join(form_errors)[:200], "gen_compile_error": int(bool(raw.get("compileError"))), "cause": cause,
    }


def write(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def boot_ratio(rows: list[dict], num, den, rng: np.random.Generator) -> tuple[float, float, float]:
    """Ratio of sums with a 95% percentile bootstrap interval that resamples whole schema histories."""
    by: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        if den(r):
            by[r["schema"]][0] += num(r)
            by[r["schema"]][1] += 1
    keys = sorted(by)
    if not keys:
        return float("nan"), float("nan"), float("nan")
    a = np.array([by[k] for k in keys])
    point = a[:, 0].sum() / a[:, 1].sum()
    est = []
    for _ in range(BOOT):
        s = a[rng.integers(0, len(keys), len(keys))].sum(axis=0)
        est.append(s[0] / s[1] if s[1] else np.nan)
    lo, hi = np.nanpercentile(est, [2.5, 97.5])
    return float(point), float(lo), float(hi)


def boot_diff(pairs: list[dict], rng: np.random.Generator) -> tuple[float, float, float]:
    """Backward minus forward migration-failure rate, both ratios of sums, resampling schema histories."""
    keys = sorted({p["schema"] for p in pairs})
    if not keys:
        return float("nan"), float("nan"), float("nan")
    agg = {k: np.zeros(4) for k in keys}
    for p in pairs:
        i = 0 if p["direction"] == "backward" else 2
        agg[p["schema"]][i] += p["fail"]
        agg[p["schema"]][i + 1] += 1
    a = np.array([agg[k] for k in keys])

    def d(s):
        return (s[0] / s[1] if s[1] else np.nan) - (s[2] / s[3] if s[3] else np.nan)
    point = d(a.sum(axis=0))
    est = [d(a[rng.integers(0, len(keys), len(keys))].sum(axis=0)) for _ in range(BOOT)]
    lo, hi = np.nanpercentile(est, [2.5, 97.5])
    return float(point), float(lo), float(hi)


def analyse(plan: dict, models: dict[str, Model], meta: dict) -> dict:
    rng = np.random.default_rng(SEED)
    reps = replays(plan)
    trs = [t for s in plan["schemas"] for t in s["transitions"] if kept(t)]
    rows: list[dict] = []
    render_rows: list[dict] = []
    transition_rows: list[dict] = []
    for g in GENERATORS:
        if not (TR / f"render_{g}.jsonl.gz").exists():
            print(f"missing render_{g}.jsonl.gz", file=sys.stderr)
            continue
        render = {r["vid"]: r for r in gz_rows(TR / f"render_{g}.jsonl.gz")}
        probe = {r["vid"]: r for r in gz_rows(TR / f"render_probe_{g}.jsonl.gz")} if (TR / f"render_probe_{g}.jsonl.gz").exists() else {}
        for vid, r in sorted(render.items()):
            render_rows.append({"generator": g, "version": vid, "rendered": int(r["rendered"]), "controls": r["controls"],
                                "unsupported_fields": r.get("unsupported_fields", 0), "error": ((r["page_errors"] or [r["error"] or ""])[0] or "")[:120],
                                "limitation": limitation(r, probe.get(vid), models[vid]), "probe_rendered": int(bool(probe.get(vid, {}).get("rendered")))})
        for s in plan["schemas"]:
            for t in s["transitions"]:
                if not kept(t):
                    continue
                ok, why = supported(render, t, s["schema"])
                lim = sorted({x["limitation"] for x in render_rows if x["generator"] == g and x["version"] in (f"{s['schema']}@{t['old']}", f"{s['schema']}@{t['new']}") and x["limitation"]})
                transition_rows.append({"generator": g, "transition": t["tid"], "schema": s["schema"], "change_class": t["change_class"],
                                        "supported": int(ok), "unsupported_side": why, "limitation": "; ".join(lim),
                                        "load_records": t["selected_load"], "typed_records": t["selected_typed"]})
        for mode in MODES:
            path = TR / f"traces_{mode}_{g}.jsonl.gz"
            if not path.exists():
                print(f"missing {path.name}; its replays are not analysed", file=sys.stderr)
                continue
            traces = {r["rid"]: r for r in gz_rows(path)}
            for x in reps:
                if mode not in x["rec"]["modes"] or x["replay"] not in traces:
                    continue
                rows.append(classify_row(x, traces[x["replay"]], mode, g, models[x["vid"]]))
    write(RES / "raw_transitions.csv", rows)
    write(RES / "transition_render.csv", render_rows)
    write(RES / "transition_support.csv", transition_rows)

    # Outcome counts per generator, mode, relation, direction and validity class.
    cells: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        cells[(r["generator"], r["mode"], r["relation"], r["direction"] or r["side"], r["validity"])].append(r)
    summary = []
    for key, rs in sorted(cells.items()):
        c = Counter(r["outcome"] for r in rs)
        summary.append({"generator": key[0], "mode": key[1], "relation": key[2], "direction": key[3], "validity": key[4], "replays": len(rs),
                        **{o: c[o] for o in OUTCOMES}, "silent_loss": sum(r["silent_loss"] for r in rs),
                        "schemas": len({r["schema"] for r in rs}), "transitions": len({r["transition"] for r in rs})})
    write(RES / "transition_summary.csv", summary)

    # Paired migration effect: the same record in its own version's form and in the other version's form.
    by_rec: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        by_rec[(r["generator"], r["mode"], r["replay"].rsplit("@", 1)[0])][r["relation"]] = r
    pairs = []
    for (g, mode, rid), d in sorted(by_rec.items()):
        if "own" not in d or "cross" not in d:
            continue
        o, c = d["own"], d["cross"]
        observed = o["outcome"] not in ("runtime_failure", "timeout") and c["outcome"] not in ("runtime_failure", "timeout")
        pairs.append({"generator": g, "mode": mode, "record": rid, "schema": o["schema"], "transition": o["transition"],
                      "change_class": o["change_class"], "validity": o["validity"], "direction": c["direction"],
                      "own": o["outcome"], "cross": c["outcome"], "observed": int(observed),
                      "fail": int(observed and o["outcome"] == "exact" and c["outcome"] != "exact"),
                      "fix": int(observed and o["outcome"] != "exact" and c["outcome"] == "exact"),
                      "own_exact": int(o["outcome"] == "exact"), "cross_exact": int(c["outcome"] == "exact"),
                      "cross_silent_loss": c["silent_loss"], "cross_stored_invalid": int(c["outcome"] == "stored_invalid"),
                      "cross_altered_to_valid": int(c["outcome"] == "altered_to_valid"), "cross_rejected": int(c["outcome"] in ("rejected_valid", "rejected_invalid"))})
    write(RES / "transition_pairs.csv", pairs)

    stats: dict = {"seed": SEED, "bootstrap": BOOT, "cluster": "schema history (SchemaStore file)", "estimates": {}}
    est = stats["estimates"]
    for g in GENERATORS:
        for mode in MODES:
            key = f"{g}.{mode}"
            rs = [r for r in rows if r["generator"] == g and r["mode"] == mode]
            ps = [p for p in pairs if p["generator"] == g and p["mode"] == mode]
            e: dict = {}
            for rel, dirn in (("own", "old"), ("own", "new"), ("cross", "backward"), ("cross", "forward")):
                sub = [r for r in rs if r["relation"] == rel and (r["direction"] or r["side"]) == dirn]
                obs = [r for r in sub if r["outcome"] not in ("runtime_failure", "timeout")]
                valid = [r for r in obs if r["ref_form"] == 1]
                invalid = [r for r in obs if r["ref_form"] == 0]
                tag = f"{rel}_{dirn}"
                e[tag] = {"replays": len(sub), "observed": len(obs), "valid": len(valid), "invalid": len(invalid),
                          "runtime_failure": sum(r["outcome"] == "runtime_failure" for r in sub), "timeout": sum(r["outcome"] == "timeout" for r in sub),
                          "exact": boot_ratio(valid, lambda r: r["outcome"] == "exact", lambda r: True, rng),
                          "valid_compiled": sum(1 for r in valid if not r["gen_compile_error"]),
                          "exact_compiled": boot_ratio([r for r in valid if not r["gen_compile_error"]], lambda r: r["outcome"] == "exact", lambda r: True, rng),
                          "silent_loss": boot_ratio(valid, lambda r: r["silent_loss"], lambda r: True, rng),
                          "altered": boot_ratio(valid, lambda r: r["outcome"] == "altered", lambda r: True, rng),
                          "rejected_valid": boot_ratio(valid, lambda r: r["outcome"] == "rejected_valid", lambda r: True, rng),
                          "not_entered": boot_ratio(valid, lambda r: r["outcome"] == "not_entered", lambda r: True, rng),
                          "stored_invalid": boot_ratio(invalid, lambda r: r["outcome"] == "stored_invalid", lambda r: True, rng),
                          "altered_to_valid": boot_ratio(invalid, lambda r: r["outcome"] == "altered_to_valid", lambda r: True, rng),
                          "rejected_invalid": boot_ratio(invalid, lambda r: r["outcome"] == "rejected_invalid", lambda r: True, rng),
                          "invalid_silent_loss": boot_ratio(invalid, lambda r: r["silent_loss"], lambda r: True, rng)}
            both = [p for p in ps if p["validity"] == "both" and p["observed"]]
            for dirn in ("backward", "forward"):
                bp = [p for p in both if p["direction"] == dirn]
                e[f"migration_fail_{dirn}"] = {"pairs": len(bp), "fail": sum(p["fail"] for p in bp), "fix": sum(p["fix"] for p in bp),
                                               "rate": boot_ratio(bp, lambda p: p["fail"], lambda p: True, rng),
                                               "schemas_with_fail": len({p["schema"] for p in bp if p["fail"]})}
                bpc = [p for p in bp if p["change_class"] == "no_change"]
                e[f"migration_fail_{dirn}_no_change"] = {"pairs": len(bpc), "fail": sum(p["fail"] for p in bpc), "fix": sum(p["fix"] for p in bpc)}
            e["asymmetry_backward_minus_forward"] = boot_diff(both, rng)
            e["transitions_with_migration_fail"] = len({p["transition"] for p in both if p["fail"]})
            e["transitions_observed"] = len({p["transition"] for p in both})
            e["trusted_events"] = sum(r["trusted_events"] for r in rs)
            e["untrusted_events"] = sum(r["untrusted_events"] for r in rs)
            e["select_steps"] = sum(r["select_steps"] for r in rs)
            e["page_errors"] = sum(1 for r in rs if r["page_errors"])
            e["compile_error_replays"] = sum(1 for r in rs if r["gen_compile_error"])
            e["compile_error_schemas"] = sorted({r["schema"] for r in rs if r["gen_compile_error"]})
            e["console_error_replays"] = sum(1 for r in rs if r["console_errors"])
            est[key] = e

    # Validator agreement on every (record, form version) of the load set: reference, strict format oracle, generator.
    vrows = []
    for g in GENERATORS:
        rs = [r for r in rows if r["generator"] == g and r["mode"] == "load" and r["gen_validator_ok"] >= 0 and r["ref_form"] >= 0]
        for a, b in (("ref_form", "standard_form"), ("ref_form", "strict_form"), ("ref_form", "gen_validator_ok"), ("standard_form", "gen_validator_ok")):
            c = Counter((r[a], r[b]) for r in rs)
            vrows.append({"generator": g, "first": a, "second": b, "n": len(rs), "both_valid": c[(1, 1)], "first_only": c[(1, 0)],
                          "second_only": c[(0, 1)], "both_invalid": c[(0, 0)], "agree": (c[(1, 1)] + c[(0, 0)]) / len(rs) if rs else float("nan")})
    write(RES / "transition_validators.csv", vrows)
    kept_t = {t["tid"] for t in trs}
    plan_recs = [r for s in plan["schemas"] for r in s["records"] if r["transition"] in kept_t]
    pv = Counter()
    for r in plan_recs:
        for f in ("old", "new"):
            ref = r[f"ref_{f}"]
            st = int(not r[f"strict_errors_{f}"])
            pv[(ref, st)] += 1
    strict_kw = Counter(e for r in plan_recs for f in ("old", "new") if r[f"ref_{f}"] == 1 and r[f"strict_errors_{f}"] for e in r[f"strict_errors_{f}"])
    stats["plan_validators"] = {"pairs": sum(pv.values()), "both_valid": pv[(1, 1)], "ref_only": pv[(1, 0)], "strict_only": pv[(0, 1)],
                                "both_invalid": pv[(0, 0)], "strict_keywords_on_ref_valid": dict(sorted(strict_kw.items()))}
    ps = Counter((r[f"ref_{f}"], int(not r[f"standard_errors_{f}"])) for r in plan_recs for f in ("old", "new"))
    std_kw = Counter(e for r in plan_recs for f in ("old", "new") if r[f"ref_{f}"] == 1 and r[f"standard_errors_{f}"] for e in r[f"standard_errors_{f}"])
    stats["plan_standard"] = {"pairs": sum(ps.values()), "both_valid": ps[(1, 1)], "ref_only": ps[(1, 0)], "standard_only": ps[(0, 1)],
                              "both_invalid": ps[(0, 0)], "standard_keywords_on_ref_valid": dict(sorted(std_kw.items()))}
    stats["transitions"] = {
        "total": len(trs), "schemas": len(plan["schemas"]), "versions": sum(len(s["versions"]) for s in plan["schemas"]),
        "without_records": sum(1 for t in trs if t["selected_load"] == 0),
        "change_class": dict(Counter(t["change_class"] for t in trs)),
        "supported": {g: sum(1 for t in transition_rows if t["generator"] == g and t["supported"]) for g in GENERATORS},
        "supported_with_records": {g: sum(1 for t in transition_rows if t["generator"] == g and t["supported"] and t["load_records"]) for g in GENERATORS},
        "unsupported_by_side": {g: dict(Counter(t["unsupported_side"] for t in transition_rows if t["generator"] == g and not t["supported"])) for g in GENERATORS},
        "unsupported_schemas": {g: sorted({t["schema"] for t in transition_rows if t["generator"] == g and not t["supported"]}) for g in GENERATORS},
        "versions_rendered": {g: sum(r["rendered"] for r in render_rows if r["generator"] == g) for g in GENERATORS},
        "render_errors": {g: dict(Counter(r["error"][:60] for r in render_rows if r["generator"] == g and not r["rendered"])) for g in GENERATORS},
        "render_limitations": {g: dict(Counter(r["limitation"] for r in render_rows if r["generator"] == g and not r["rendered"])) for g in GENERATORS},
        "unsupported_transitions_by_limitation": {g: dict(Counter(t["limitation"] for t in transition_rows if t["generator"] == g and not t["supported"])) for g in GENERATORS},
    }
    stats["records"] = {m: {cls: sum(1 for r in plan_recs if m in r["modes"] and r["validity"] == cls) for cls in ("both", "stale", "new_only")} for m in MODES}
    stats["replays"] = {f"{g}.{m}": sum(1 for r in rows if r["generator"] == g and r["mode"] == m) for g in GENERATORS for m in MODES}
    stats["plan_steps_typed"] = sum(len(r["plan_old"] or []) + len(r["plan_new"] or []) for r in plan_recs if "typed" in r["modes"])
    causes = Counter((r["generator"], r["mode"], r["direction"], r["validity"], r["outcome"], r["form_errors"][:60]) for r in rows
                     if r["relation"] == "cross" and r["outcome"] not in ("exact", "rejected_invalid"))
    write(RES / "transition_causes.csv", [{"generator": k[0], "mode": k[1], "direction": k[2], "validity": k[3], "outcome": k[4],
                                           "form_errors": k[5], "replays": n} for k, n in sorted(causes.items(), key=lambda kv: (-kv[1], kv[0]))[:400]])
    (RES / "transition_stats.json").write_text(json.dumps(stats, indent=1, sort_keys=True) + "\n")
    return stats


def arg(name: str, default: str) -> str:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> int:
    configure(arg("--corpus", "schemastore"), arg("--engine", "chromium"), int(arg("--sample", "1")))
    concurrency = int(arg("--concurrency", "8"))
    generators = tuple(arg("--generators", ",".join(GENERATORS)).split(","))
    steps = tuple(arg("--steps", "render,probe,load,typed").split(","))
    plan = load_plan()
    models = version_models(plan)
    if "--analyze-only" not in sys.argv:
        if not (BROWSER / "node_modules").is_dir() or not (BROWSER / ".browsers").is_dir() or not (BROWSER / "dist").is_dir():
            print("transition replay skipped: run `npm ci`, `npx playwright install chromium-headless-shell` and `npm run build` in baselines/browser")
            return 1
        run_browser(plan, models, concurrency, generators, steps)
        if "--no-analysis" in sys.argv:
            return 0
    meta = write_meta()
    stats = analyse(plan, models, meta)
    print(json.dumps(stats["transitions"], indent=1))
    for k, e in stats["estimates"].items():
        print(k, {t: (e[t]["pairs"], e[t]["fail"]) for t in ("migration_fail_backward", "migration_fail_forward")}, e["asymmetry_backward_minus_forward"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
