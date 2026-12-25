"""Run-to-run stability of the transition replay: repeat one generator's load step and compare it with the committed traces.

Replays every load-set record of the supported transitions again (same plan, same pages, four workers) and writes
results/transitions/repeat_load_<generator>.jsonl.gz, then compares each replay's outcome with the committed one and
writes results/transition_repeat.json. Not part of scripts/reproduce.sh (it takes about 20 minutes).

Usage: check_transition_repeat.py [generator] [--analyze-only]
"""

from __future__ import annotations

import gzip
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import run_transitions as rt  # noqa: E402


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    g = args[0] if args else "rjsf"
    plan = rt.load_plan()
    models = rt.version_models(plan)
    reps = {r["replay"]: r for r in rt.replays(plan)}
    rep_path = rt.TR / f"repeat_load_{g}.jsonl.gz"
    if "--analyze-only" not in sys.argv:
        render = {r["vid"]: r for r in rt.gz_rows(rt.TR / f"render_{g}.jsonl.gz")}
        cases: dict[str, list] = defaultdict(list)
        for x in rt.replays(plan):
            if "load" in x["rec"]["modes"] and rt.supported(render, x["t"], x["rec"]["schema"])[0]:
                cases[x["vid"]].append({"rid": x["replay"], "value": x["rec"]["value"]})
        with tempfile.TemporaryDirectory(prefix="repeat-") as tmp:
            cj = Path(tmp) / "cases.json"
            cj.write_text(json.dumps({"cases": [{"case": v, "schema": models[v].reference_schema(), "records": r} for v, r in sorted(cases.items())]}))
            out = Path(tmp) / "out.jsonl"
            rt.node(["load", str(cj), g, str(out), "4"])
            rt.gz_write(rep_path, out)
    first = {r["rid"]: r for r in rt.gz_rows(rt.TR / f"traces_load_{g}.jsonl.gz")}
    second = {r["rid"]: r for r in rt.gz_rows(rep_path)}
    changes = Counter()
    examples = []
    for rid, tr in sorted(first.items()):
        a = rt.classify_row(reps[rid], tr, "load", g, models[reps[rid]["vid"]])["outcome"]
        b = rt.classify_row(reps[rid], second[rid], "load", g, models[reps[rid]["vid"]])["outcome"]
        if a != b:
            changes[(a, b)] += 1
            examples.append({"replay": rid, "first": a, "second": b, "first_error": (tr.get("error") or "")[:80], "second_error": (second[rid].get("error") or "")[:80]})
    excluded = {"runtime_failure", "timeout"}
    shift = 0.0
    for rel, d in (("own", "old"), ("cross", "backward"), ("own", "new"), ("cross", "forward")):
        rates = []
        for traces in (first, second):
            rows = [rt.classify_row(reps[rid], traces[rid], "load", g, models[reps[rid]["vid"]]) for rid in sorted(first)]
            v = [r for r in rows if r["relation"] == rel and (r["direction"] or r["side"]) == d and r["outcome"] not in excluded and r["ref_form"] == 1]
            rates.append({o: sum(r["outcome"] == o for r in v) / len(v) for o in ("exact", "altered", "rejected_valid")} if v else {})
        for o in rates[0]:
            shift = max(shift, abs(rates[0][o] - rates[1][o]))
    out = {"max_valid_rate_shift": shift,"generator": g, "replays": len(first), "outcome_changed": sum(changes.values()),
           "changed_between_generator_outcomes": sum(n for (a, b), n in changes.items() if a not in excluded and b not in excluded),
           "changes": [{"first": a, "second": b, "replays": n} for (a, b), n in sorted(changes.items())], "examples": examples}
    (rt.OUT / "transition_repeat.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "examples"}, indent=1))
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONHASHSEED", "0")
    sys.exit(main())
