"""Trace every instance on which the Python reference validator and Ajv disagree on the public schemas.

Instances are regenerated with the seeds of the main run. For each disagreement the first Ajv error is recorded
(keyword, format name, schema path) next to the reference verdict and the violated keyword of the mutant. Writes
results/validator_disagreements.json: counts by cause and a few examples per cause. Run after run_baseline.py.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.baseline import _call, schema_for, worker_available  # noqa: E402
from schemaui.corpus import load_units  # noqa: E402
from schemaui.experiment import N_INVALID, N_VALID, ref_valid  # noqa: E402
from schemaui.instances import mutants, valid_instances  # noqa: E402


def main() -> None:
    if not worker_available():
        print("skipped: baseline worker not installed")
        return
    counts: Counter = Counter()
    examples: dict[str, list] = {}
    total = 0
    for u in load_units(chains=False, singles=False):
        if u.study != "public":
            continue
        for k, m in enumerate(u.versions):
            seed = f"{u.study}:{u.name}:v{k}"
            valid, _ = valid_instances(m, N_VALID, seed)
            flat = [("valid", x, "") for x in valid] + [("invalid", x, kw) for x, kw in mutants(m, valid, N_INVALID, seed)]
            reply = _call({"id": k, "schema": schema_for(m), "instances": [x[1] for x in flat], "render": None})
            if "error" in reply:
                continue
            for (kind, inst, kw), res in zip(flat, reply["results"]):
                ref = ref_valid(m, inst)
                if ref < 0:
                    continue
                total += 1
                ajv = int(res["raw_errors"] == 0)
                if ref == ajv:
                    continue
                first = res.get("raw_first") or {}
                cause = f"ref_valid, ajv {res['raw_kw']}" if ref == 1 else f"ref_invalid ({kw}), ajv valid"
                key = f"{u.name}: {cause}"
                counts[key] += 1
                if len(examples.setdefault(key, [])) < 2:
                    examples[key].append({"version": k, "schema_path": first.get("schemaPath", ""), "instance_path": first.get("path", "")})
    out = {"instances_compared": total, "disagreements": sum(counts.values()),
           "by_cause": [{"cause": c, "n": n, "examples": examples[c]} for c, n in counts.most_common()]}
    (ROOT / "results" / "validator_disagreements.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps(out["by_cause"][:12], indent=1)[:3000])


if __name__ == "__main__":
    main()
