"""Run the react-jsonschema-form baseline and the Ajv validator on the chain corpus and the public SchemaStore schemas. Writes results/raw_baseline_instances.csv.gz and raw_baseline_markup.csv.

Needs Node and `npm ci` in baselines/rjsf (see README). Skipped with a message when the worker is not installed.
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.baseline import run_unit_baseline, worker_available  # noqa: E402
from schemaui.corpus import load_units  # noqa: E402


def _work(unit):
    return run_unit_baseline(unit)


def write(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    if not worker_available():
        print("baseline skipped: run `npm ci` in baselines/rjsf first")
        return 1
    units = [u for u in load_units(singles=False) if u.study in ("chain", "public")]
    with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as ex:
        results = list(ex.map(_work, units, chunksize=4))
    out = ROOT / "results"
    write(out / "raw_baseline_instances.csv.gz", [r for res in results for r in res["instances"]])
    write(out / "raw_baseline_markup.csv", [r for res in results for r in res["markup"]])
    failures = [r for res in results for r in res["failures"]]
    versions = sum(len(u.versions) for u in units)
    meta = {"units": len(units), "versions": versions, "failed_versions": len(failures),
            "failure_messages": sorted({f["error"][:120] for f in failures})[:5]}
    (out / "baseline_meta.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
