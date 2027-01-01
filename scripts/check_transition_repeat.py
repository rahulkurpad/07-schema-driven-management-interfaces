"""Run-to-run stability of the transition replay: repeat the load step and compare it with the committed traces.

For each generator, replays every load-set record of the supported transitions again (same plan, same pages, the same
bundled schemas, four workers) and writes results/transitions/repeat_load_<generator>.jsonl.gz, then compares each
replay's outcome with the committed one. Writes results/transition_repeat.json: per generator the outcome changes,
the timeouts and click timeouts in each run, and the largest shift of an exact, altered or rejected-valid rate of valid
records. Not part of scripts/reproduce.sh (about 20 minutes per generator on an idle machine).

Usage: check_transition_repeat.py [generator ...] [--analyze-only]   (default: both generators)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import run_transitions as rt  # noqa: E402

EXCLUDED = {"runtime_failure", "timeout"}


def repeat(g: str, plan: dict, models: dict, reps: dict, analyze_only: bool) -> dict:
    rep_path = rt.TR / f"repeat_load_{g}.jsonl.gz"
    if not analyze_only:
        render = {r["vid"]: r for r in rt.gz_rows(rt.TR / f"render_{g}.jsonl.gz")}
        cases: dict[str, list] = defaultdict(list)
        for x in rt.replays(plan):
            if "load" in x["rec"]["modes"] and rt.supported(render, x["t"], x["rec"]["schema"])[0]:
                cases[x["vid"]].append({"rid": x["replay"], "value": x["rec"]["value"]})
        with tempfile.TemporaryDirectory(prefix="repeat-") as tmp:
            cj = Path(tmp) / "cases.json"
            cj.write_text(json.dumps({"cases": [{"case": v, "schema": rt.mount_schema(models[v]), "records": r} for v, r in sorted(cases.items())]}))
            out = Path(tmp) / "out.jsonl"
            rt.node(["load", str(cj), g, str(out), "4"])
            rt.gz_write(rep_path, out)
    first = {r["rid"]: r for r in rt.gz_rows(rt.TR / f"traces_load_{g}.jsonl.gz")}
    second = {r["rid"]: r for r in rt.gz_rows(rep_path)}
    common = sorted(set(first) & set(second))
    rows = {}
    for name, traces in (("first", first), ("second", second)):
        rows[name] = {rid: rt.classify_row(reps[rid], traces[rid], "load", g, models[reps[rid]["vid"]]) for rid in common}
    changes = Counter()
    examples = []
    for rid in common:
        a, b = rows["first"][rid]["outcome"], rows["second"][rid]["outcome"]
        if a != b:
            changes[(a, b)] += 1
            if len(examples) < 40:
                examples.append({"replay": rid, "first": a, "second": b, "first_error": (first[rid].get("error") or "")[:80],
                                 "second_error": (second[rid].get("error") or "")[:80]})
    shift = 0.0
    for rel, d in (("own", "old"), ("cross", "backward"), ("own", "new"), ("cross", "forward")):
        rates = []
        for name in ("first", "second"):
            v = [r for r in rows[name].values() if r["relation"] == rel and (r["direction"] or r["side"]) == d and r["outcome"] not in EXCLUDED and r["ref_form"] == 1]
            rates.append({o: sum(r["outcome"] == o for r in v) / len(v) for o in ("exact", "altered", "rejected_valid")} if v else {})
        for o in rates[0]:
            shift = max(shift, abs(rates[0][o] - rates[1].get(o, 0.0)))

    def budget(name):
        rs = rows[name].values()
        return {"timeout": sum(r["outcome"] == "timeout" for r in rs), "runtime_failure": sum(r["outcome"] == "runtime_failure" for r in rs),
                "click_timeout": sum(1 for r in rs if r["cause"].startswith("Submit not clickable"))}
    return {"max_valid_rate_shift": shift, "generator": g, "replays": len(common), "outcome_changed": sum(changes.values()),
            "changed_between_generator_outcomes": sum(n for (a, b), n in changes.items() if a not in EXCLUDED and b not in EXCLUDED),
            "budget_first": budget("first"), "budget_second": budget("second"),
            "changes": [{"first": a, "second": b, "replays": n} for (a, b), n in sorted(changes.items())], "examples": examples}


def main() -> int:
    gens = [a for a in sys.argv[1:] if not a.startswith("--")] or list(rt.GENERATORS)
    plan = rt.load_plan()
    models = rt.version_models(plan)
    reps = {r["replay"]: r for r in rt.replays(plan)}
    path = rt.OUT / "transition_repeat.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    out = out if "generators" in out else {"generators": {}}
    for g in gens:
        out["generators"][g] = repeat(g, plan, models, reps, "--analyze-only" in sys.argv)
    path.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({g: {k: v for k, v in r.items() if k != "examples"} for g, r in out["generators"].items()}, indent=1))
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONHASHSEED", "0")
    sys.exit(main())
