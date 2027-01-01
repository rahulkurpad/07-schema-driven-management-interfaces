"""Compare the transition replay in a second browser engine with the Chromium replay on the same replays.

The second engine replays a fixed sample of transitions (k mod 4 == 1, run_transitions.py --engine <e> --sample 4).
For every replay present in both runs, the outcomes are compared; render support is compared on every version. Writes
results/engine_comparison.json. Usage: compare_engines.py [engine] (default webkit)
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
EXCLUDED = {"runtime_failure", "timeout"}


def rows(path: Path) -> list[dict]:
    with open(path) as f:
        return list(csv.DictReader(f))


def main() -> int:
    engine = sys.argv[1] if len(sys.argv) > 1 else "webkit"
    other = RES / engine
    a = {(r["generator"], r["mode"], r["replay"]): r for r in rows(RES / "raw_transitions.csv")}
    b = {(r["generator"], r["mode"], r["replay"]): r for r in rows(other / "raw_transitions.csv")}
    ra = {(r["generator"], r["version"]): r for r in rows(RES / "transition_render.csv")}
    rb = {(r["generator"], r["version"]): r for r in rows(other / "transition_render.csv")}
    meta = json.loads((other / "transition_meta.json").read_text())
    out: dict = {"engine": engine, "sample": meta.get("sample"), "browser": {}, "render": {}, "replays": {}}
    for g, steps in meta["generators"].items():
        out["browser"][g] = sorted({m.get("browser", "") for m in steps.values() if m.get("browser")})
    for g in ("rjsf", "jsoneditor"):
        keys = [k for k in ra if k[0] == g and k in rb]
        out["render"][g] = {"versions": len(keys), "chromium": sum(int(ra[k]["rendered"]) for k in keys),
                            engine: sum(int(rb[k]["rendered"]) for k in keys),
                            "differ": sorted(k[1] for k in keys if ra[k]["rendered"] != rb[k]["rendered"])[:30]}
        for mode in ("load", "typed"):
            ks = sorted(k for k in b if k[0] == g and k[1] == mode and k in a)
            ch = Counter((a[k]["outcome"], b[k]["outcome"]) for k in ks if a[k]["outcome"] != b[k]["outcome"])
            both_obs = [k for k in ks if a[k]["outcome"] not in EXCLUDED and b[k]["outcome"] not in EXCLUDED]
            same = sum(1 for k in both_obs if a[k]["outcome"] == b[k]["outcome"])
            exact_a = sum(1 for k in both_obs if a[k]["outcome"] == "exact")
            exact_b = sum(1 for k in both_obs if b[k]["outcome"] == "exact")
            out["replays"][f"{g}.{mode}"] = {
                "replays": len(ks), "only_in_" + engine: sum(1 for k in b if k[0] == g and k[1] == mode and k not in a),
                "both_observed": len(both_obs), "same_outcome": same, "agreement": same / len(both_obs) if both_obs else None,
                "exact_chromium": exact_a, f"exact_{engine}": exact_b,
                "excluded_chromium": sum(1 for k in ks if a[k]["outcome"] in EXCLUDED), f"excluded_{engine}": sum(1 for k in ks if b[k]["outcome"] in EXCLUDED),
                "changes": [{"chromium": x, engine: y, "replays": n} for (x, y), n in sorted(ch.items(), key=lambda kv: (-kv[1], kv[0]))],
                "schemas_with_change": sorted({k[2].split("/")[0] for k in both_obs if a[k]["outcome"] != b[k]["outcome"]}),
            }
    (RES / "engine_comparison.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps(out, indent=1)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
