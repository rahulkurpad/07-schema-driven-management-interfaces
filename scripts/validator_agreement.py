"""Agreement between the two validators on every evaluated instance.

The Python `jsonschema` reference validator (column ref_ok) is the oracle of the study. The same instances are also
validated by Ajv (column ajv_ok, from raw_baseline_instances.csv.gz), the validator inside react-jsonschema-form.
Writes results/validator_agreement.csv (by study and instance kind) and results/validator_agreement.json (totals and
the keywords behind the disagreements). Run after run_baseline.py.
"""

from __future__ import annotations

import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.stats import wilson  # noqa: E402

RES = ROOT / "results"


def main() -> None:
    path = RES / "raw_baseline_instances.csv.gz"
    if not path.exists():
        print("no baseline rows; skipped")
        return
    # one row per instance: the baseline file holds a single ui (rjsf), so every instance appears once
    cells: dict[tuple, Counter] = defaultdict(Counter)
    causes: dict[str, Counter] = defaultdict(Counter)
    drafts: Counter = Counter()
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            kind = "migrated" if r["inst"] == "migrated" else r["inst"]
            key = (r["study"], kind)
            ref, ajv = int(r["ref_ok"]), int(r["ajv_ok"])
            cells[key][(ref, ajv)] += 1
            drafts[(r["study"], r["draft"])] += 1
            if ref != ajv:
                direction = "ref_valid_ajv_invalid" if ref == 1 else "ref_invalid_ajv_valid"
                causes[direction][(r["study"], r["ajv_kw"] if ref == 1 else r["kw"] or "none")] += 1
    rows = []
    for (study, kind), c in sorted(cells.items()):
        n = sum(c.values())
        agree = c[(1, 1)] + c[(0, 0)]
        p, lo, hi = wilson(agree, n)
        rows.append({"study": study, "inst": kind, "n": n, "both_valid": c[(1, 1)], "both_invalid": c[(0, 0)],
                     "ref_valid_ajv_invalid": c[(1, 0)], "ref_invalid_ajv_valid": c[(0, 1)], "agreement": p, "lo": lo, "hi": hi})
    with open(RES / "validator_agreement.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    out = {}
    for study in sorted({r["study"] for r in rows}):
        sel = [r for r in rows if r["study"] == study]
        n = sum(r["n"] for r in sel)
        d1 = sum(r["ref_valid_ajv_invalid"] for r in sel)
        d2 = sum(r["ref_invalid_ajv_valid"] for r in sel)
        p, lo, hi = wilson(n - d1 - d2, n)
        out[study] = {"n": n, "disagree_ref_valid_ajv_invalid": d1, "disagree_ref_invalid_ajv_valid": d2, "agreement": p, "lo": lo, "hi": hi}
    out["causes"] = {d: [{"study": s, "keyword": k, "n": n} for (s, k), n in c.most_common(8)] for d, c in causes.items()}
    out["drafts"] = {f"{s}:{d}": n for (s, d), n in sorted(drafts.items())}
    (RES / "validator_agreement.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k in ("chain", "public")}, indent=1))


if __name__ == "__main__":
    main()
