"""Run every experiment unit and write raw results to results/."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.corpus import load_units  # noqa: E402
from schemaui.experiment import run_unit  # noqa: E402

TABLES = ["instances", "markup", "coverage", "generation", "compat", "exercise"]


def _work(unit):
    t0 = time.perf_counter()
    res = run_unit(unit)
    res["_secs"] = time.perf_counter() - t0
    return unit.study, unit.name, res


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    cols = list(rows[0])
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--limit", type=int, default=0, help="keep every n-th unit of each study (quick runs)")
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    units = load_units()
    if a.limit:
        keep, seen = [], {}
        for u in units:
            seen[u.study] = seen.get(u.study, 0) + 1
            if seen[u.study] % a.limit == 1 or a.limit == 1:
                keep.append(u)
        units = keep
    t0 = time.perf_counter()
    with ProcessPoolExecutor(a.workers) as ex:
        results = list(ex.map(_work, units, chunksize=2))
    results.sort(key=lambda r: (r[0], r[1]))
    tables: dict[str, list[dict]] = {t: [] for t in TABLES}
    for _, _, res in results:
        for t in TABLES:
            tables[t] += res[t]
    write_csv(out / "raw_instances.csv.gz", tables["instances"])
    for t in TABLES[1:]:
        write_csv(out / f"raw_{t}.csv", tables[t])
    meta = {
        "units": {s: sum(1 for r in results if r[0] == s) for s in sorted({r[0] for r in results})},
        "rows": {t: len(tables[t]) for t in TABLES},
        "python": platform.python_version(),
        "limit": a.limit,
    }
    (out / "run_meta.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")
    timing = {"wall_seconds": round(time.perf_counter() - t0, 1), "workers": a.workers}
    (out / "timing.local.json").write_text(json.dumps(timing, indent=1, sort_keys=True) + "\n")
    print(json.dumps(meta), json.dumps(timing))


if __name__ == "__main__":
    main()
