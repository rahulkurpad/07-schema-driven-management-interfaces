"""Browser interaction replay for react-jsonschema-form and JSON Editor, and its analysis.

Runs baselines/browser/replay.mjs for each generator in a local headless Chromium (pages load from file://, every
other request is aborted), then classifies every replay against the reference validator.

Also mounts the last pinned snapshot of every SchemaStore file in an empty form (render probe).

Writes results/browser/traces_<generator>.jsonl.gz (every action of every replay), results/browser/render_<generator>.jsonl,
results/browser_public_render.csv, results/raw_browser.csv,
results/summary_browser.csv, results/summary_browser_feature.csv, results/browser_validators.csv and
results/browser_meta.json.

Usage: run_browser.py [--analyze-only]   (--analyze-only reuses committed traces)
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.corpus import public_units  # noqa: E402
from schemaui.browser import classify, dumps, reference_errors, reference_valid, value_diff  # noqa: E402
from schemaui.refs import Model  # noqa: E402
from schemaui.schema_util import jeq  # noqa: E402

GENERATORS = ("rjsf", "jsoneditor")
BROWSER = ROOT / "baselines" / "browser"
OUT = ROOT / "results"
TRACES = OUT / "browser"
ENTERED = {"ok", "approx", "widget_changed"}
OUTCOMES = ["exact", "altered", "rejected_valid", "rejected_invalid", "altered_to_valid", "stored_invalid", "not_entered", "runtime_failure"]


def replay(generator: str) -> dict:
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(BROWSER / ".browsers"))
    tmp = TRACES / f"traces_{generator}.jsonl"
    proc = subprocess.run(["node", "replay.mjs", str(ROOT / "data/browser/cases.json"), generator, str(tmp), "4"],
                          cwd=BROWSER, env=env, capture_output=True, text=True, check=True)
    meta = json.loads(proc.stdout.strip().splitlines()[-1])
    with open(tmp, "rb") as src, gzip.GzipFile(TRACES / f"traces_{generator}.jsonl.gz", "wb", mtime=0) as dst:
        dst.write(src.read())
    tmp.unlink()
    return meta


def render_public(generator: str) -> None:
    """Mount the last pinned snapshot of every SchemaStore file in an empty form (results/browser/render_<g>.jsonl)."""
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(BROWSER / ".browsers"))
    src = TRACES / "public_schemas.tmp.json"
    src.write_text(json.dumps({"schemas": [{"name": u.name, "schema": u.versions[-1].reference_schema()} for u in public_units(ROOT)]}))
    out = TRACES / f"render_{generator}.jsonl"
    subprocess.run(["node", "replay.mjs", "--render", str(src), generator, str(out)], cwd=BROWSER, env=env, capture_output=True, text=True, check=True)
    src.unlink()


def render_rows() -> list[dict]:
    rows = []
    for g in GENERATORS:
        for line in (TRACES / f"render_{g}.jsonl").read_text().splitlines():
            r = json.loads(line)
            rows.append({"generator": g, "schema": r["name"], "rendered": int(r["rendered"]), "controls": r["controls"],
                         "page_errors": len(r["page_errors"]), "console_errors": r["console_errors"],
                         "unsupported_fields": r.get("unsupported_fields", 0), "timeout": int(bool(r["error"] and "timeout" in r["error"].lower())),
                         "blocked_requests": len(r.get("blocked_requests") or []),
                         "error": (r["page_errors"][0] if r["page_errors"] else (r["error"] or ""))[:120],
                         "unsupported": "; ".join(r.get("unsupported_text") or [])[:120]})
    return rows


def load_traces(generator: str) -> dict[str, dict]:
    with gzip.open(TRACES / f"traces_{generator}.jsonl.gz", "rt") as f:
        return {r["rid"]: r for r in (json.loads(line) for line in f if line.strip())}


def js_norm(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: js_norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [js_norm(x) for x in v]
    return v


def error_keywords(errors: list[dict], rec: dict) -> str:
    """Error keywords; format errors carry the format name (Ajv params, or the planned step for JSON Editor's path)."""
    formats = {".".join(["root", *map(str, s["path"])]): s.get("format") for s in rec["plan"] if s["op"] == "set"}
    out = set()
    for e in errors:
        kw = str(e.get("keyword"))
        if kw == "format":
            fmt = (e.get("params") or {}).get("format") or formats.get(str(e.get("path")))
            kw = f"format:{fmt}" if fmt else kw
        out.add(kw)
    return "+".join(sorted(out))


def _at(value, path: str):
    for p in [x for x in path.strip("/").split("/") if x]:
        value = value[int(p)] if isinstance(value, list) else value.get(p)
    return value


def cause_of(rec: dict, tr: dict, outcome: str, diff: dict, form_errors: str) -> str:
    """First matching mechanism for a valid record that was not handled exactly (checked in this order)."""
    if outcome in ("exact", "rejected_invalid") or rec["kind"] != "valid":
        return ""
    steps = tr.get("steps") or []
    bad = [s for s in steps if s["status"] not in ENTERED]
    if any("read-only" in str(s.get("detail", "")) for s in bad):
        return "read-only generated value (uuid)"
    if any(s["op"] == "key" for s in bad):
        return "property name cannot be added"
    if bad:
        return "no control for a value"
    value = rec["value"]
    if any("native:valueMissing" in e for e in form_errors.split("+")):
        return "browser required check on an optional object"
    if "native:badInput" in form_errors or any(s["status"] == "widget_changed" for s in steps):
        return "date or time widget changes the value"
    added = set(diff["added"])
    err_paths = set()
    for e in (tr.get("submit") or {}).get("errors") or []:
        p = str(e.get("path") or "")
        if p.startswith("root.") or p.startswith("."):
            err_paths.add("/" + "/".join(x for x in p.removeprefix("root").split(".") if x))
    if outcome == "rejected_valid" and err_paths & added:
        return "values added for untouched fields"
    if outcome == "rejected_valid" and any(k.startswith("format") or k == "pattern" for k in form_errors.split("+")):
        return "validator dialect (format or pattern)"
    if diff["added"]:
        return "values added for untouched fields"
    lost = [_at(value, p) for p in diff["lost"]]
    if lost and all(v is False for v in lost):
        return "untouched checkbox stores no false"
    if lost and all(v is None or v is False for v in lost):
        return "null or false not stored"
    if diff["changed"] and all(isinstance(_at(value, p.rsplit("/", 1)[0]), list) for p in diff["changed"]):
        return "multi-select reorders array"
    return "other"


def row_for(case: dict, rec: dict, tr: dict, generator: str) -> dict:
    model = Model(case["model"]["name"], case["model"]["doc"], case["model"]["entry"])
    steps = tr.get("steps") or []
    statuses = Counter(s["status"] for s in steps)
    sub = tr.get("submit") or {}
    runtime = bool(tr.get("error")) or bool(tr.get("page_errors")) or not sub
    entered = all(s["status"] in ENTERED for s in steps) and len(steps) == len(rec["plan"])
    stored = sub.get("data")
    accepted = bool(sub.get("accepted"))
    equal = accepted and jeq(js_norm(stored), js_norm(rec["value"]))
    ref_stored = reference_valid(model, stored) if accepted and stored is not None else -1
    outcome = "runtime_failure" if runtime else classify(rec["ref_ok"], entered, accepted, equal, ref_stored)
    diff = value_diff(js_norm(rec["value"]), js_norm(stored)) if stored is not None else {"lost": [], "changed": [], "added": []}
    raw = tr.get("raw") or {}
    raw_errors = raw.get("errors")
    validator_ok = -1 if raw_errors is None else int(not raw_errors)
    return {
        "rid": rec["rid"], "case": case["case"], "feature": case["feature"], "source": case["source"], "generator": generator,
        "kind": rec["kind"], "ref_ok": rec["ref_ok"], "ref_errors": "+".join(rec["ref_errors"]),
        "entered": int(entered), "accepted": int(accepted), "native_blocked": int(bool(sub.get("native_blocked"))),
        "equal": int(equal), "ref_stored": ref_stored, "outcome": outcome,
        "lost": len(diff["lost"]), "changed": len(diff["changed"]), "added": len(diff["added"]),
        "silent_loss": int(accepted and (len(diff["lost"]) + len(diff["changed"])) > 0),
        "validator_ok": validator_ok, "validator_errors": error_keywords(raw_errors or [], rec),
        "validator_compile_error": int(bool(raw.get("compileError"))),
        "form_errors": "+".join(sorted({str(e.get("keyword")) for e in sub.get("errors") or []})),
        "steps": len(steps), "steps_ok": statuses["ok"], "steps_approx": statuses["approx"], "steps_widget_changed": statuses["widget_changed"],
        "steps_unenterable": statuses["unenterable"], "steps_no_control": statuses["no_control"], "steps_error": statuses["error"],
        "select_steps": sum(1 for s in steps if s.get("via") == "selectOption"), "edit_json_steps": sum(1 for s in steps if s.get("via") == "edit_json"),
        "trusted_events": tr.get("trusted_events", 0), "untrusted_events": tr.get("untrusted_events", 0),
        "page_errors": len(tr.get("page_errors") or []), "console_errors": tr.get("console_errors", 0),
        "unsupported_text": int(bool(tr.get("unsupported_text"))), "error": (tr.get("error") or "")[:120],
        "cause": cause_of(rec, tr, outcome, diff, "+".join(sorted({str(e.get("keyword")) for e in sub.get("errors") or []}))),
        "stored": dumps(stored)[:400] if stored is not None else "",
    }


def write(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def summarise(rows: list[dict], keys: tuple[str, ...]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    out = []
    for g, rs in sorted(groups.items()):
        c = Counter(r["outcome"] for r in rs)
        out.append({**dict(zip(keys, g)), "records": len(rs), **{o: c[o] for o in OUTCOMES},
                    "silent_loss": sum(r["silent_loss"] for r in rs), "native_blocked": sum(r["native_blocked"] for r in rs),
                    "steps": sum(r["steps"] for r in rs), "select_steps": sum(r["select_steps"] for r in rs),
                    "trusted_events": sum(r["trusted_events"] for r in rs)})
    return out


def validator_rows(rows: list[dict]) -> list[dict]:
    """Reference verdict against each generator's own validator on the raw record, with the keywords that differ."""
    out = []
    for g in GENERATORS:
        rs = [r for r in rows if r["generator"] == g and r["validator_ok"] >= 0]
        dis = Counter()
        for r in rs:
            if r["ref_ok"] != r["validator_ok"]:
                kw = r["validator_errors"] if r["ref_ok"] else r["ref_errors"]
                dis[(r["ref_ok"], kw or "none")] += 1
        for (ref_ok, kw), n in sorted(dis.items()):
            out.append({"generator": g, "ref_ok": ref_ok, "validator_ok": 1 - ref_ok, "keywords": kw, "records": n})
        out.append({"generator": g, "ref_ok": "all", "validator_ok": "agree", "keywords": "",
                    "records": sum(1 for r in rs if r["ref_ok"] == r["validator_ok"])})
    return out


def main() -> int:
    analyze_only = "--analyze-only" in sys.argv
    TRACES.mkdir(parents=True, exist_ok=True)
    meta_path = OUT / "browser_meta.json"
    cases = json.loads((ROOT / "data/browser/cases.json").read_text())["cases"]
    manifest = json.loads((ROOT / "data/browser/manifest.json").read_text())
    if hashlib.sha256((ROOT / "data/browser/cases.json").read_bytes()).hexdigest() != manifest["sha256"]:
        raise SystemExit("data/browser/cases.json differs from its manifest")
    if analyze_only:
        meta = json.loads(meta_path.read_text())
    else:
        if not (BROWSER / "node_modules").is_dir() or not (BROWSER / ".browsers").is_dir() or not (BROWSER / "dist").is_dir():
            print("browser replay skipped: run `npm ci`, `npx playwright install chromium-headless-shell` and `npm run build` in baselines/browser")
            return 1
        meta = {"generators": {g: replay(g) for g in GENERATORS}}
        for g in GENERATORS:
            render_public(g)
    rows = []
    for g in GENERATORS:
        traces = load_traces(g)
        for c in cases:
            for rec in c["records"]:
                rows.append(row_for(c, rec, traces.get(rec["rid"], {"rid": rec["rid"]}), g))
    write(OUT / "raw_browser.csv", rows)
    write(OUT / "summary_browser.csv", summarise(rows, ("generator", "kind")))
    write(OUT / "summary_browser_feature.csv", summarise(rows, ("generator", "feature", "kind")))
    write(OUT / "browser_validators.csv", validator_rows(rows))
    causes = Counter((r["generator"], r["outcome"], r["cause"]) for r in rows if r["cause"])
    write(OUT / "summary_browser_causes.csv", [{"generator": g, "outcome": o, "cause": c, "records": n} for (g, o, c), n in sorted(causes.items())])
    rrows = render_rows()
    write(OUT / "browser_public_render.csv", rrows)
    meta.update({
        "cases": len(cases), "records": sum(len(c["records"]) for c in cases), "replays": len(rows),
        "schemas": {"probe": sum(1 for c in cases if c["source"] == "probe"), "base_model": sum(1 for c in cases if c["source"] == "corpus")},
        "plan_steps": sum(len(rec["plan"]) for c in cases for rec in c["records"]),
        "cases_sha256": manifest["sha256"],
        "public_render": {g: {"schemas": sum(1 for r in rrows if r["generator"] == g),
                              "rendered": sum(r["rendered"] for r in rrows if r["generator"] == g),
                              "with_runtime_error": sum(1 for r in rrows if r["generator"] == g and (r["page_errors"] or r["timeout"] or r["error"])),
                              "with_console_errors": sum(1 for r in rrows if r["generator"] == g and r["console_errors"])} for g in GENERATORS},
        "trace_sha256": {g: hashlib.sha256((TRACES / f"traces_{g}.jsonl.gz").read_bytes()).hexdigest() for g in GENERATORS},
    })
    meta_path.write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")
    for r in summarise(rows, ("generator", "kind")):
        print(json.dumps(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
