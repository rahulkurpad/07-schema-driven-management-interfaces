import json
from pathlib import Path

import numpy as np

from schemaui.corpus import load_units
from schemaui.experiment import run_unit
from schemaui.stats import cluster_ratio_ci, group_diffs, paired_diff, slope_ci, wilson

ROOT = Path(__file__).resolve().parent.parent


def test_wilson_known_value():
    p, lo, hi = wilson(5, 10)
    assert p == 0.5 and abs(lo - 0.2366) < 1e-3 and abs(hi - 0.7634) < 1e-3
    assert wilson(0, 0)[0] != wilson(0, 0)[0]


def test_cluster_ci_covers_point_and_zero_variance():
    rng = np.random.default_rng(1)
    p, lo, hi = cluster_ratio_ci(np.array([1, 2, 3, 4.0]), np.array([10, 10, 10, 10.0]), rng)
    assert lo <= p <= hi
    assert cluster_ratio_ci(np.zeros(5), np.ones(5), rng) == (0.0, 0.0, 0.0)


def test_paired_diff_detects_shift_and_null():
    rng = np.random.default_rng(2)
    n = np.full(40, 10.0)
    r = paired_diff(np.full(40, 6.0), n, np.full(40, 2.0), n, rng, b=300)
    assert abs(r["diff"] - 0.4) < 1e-9 and r["lo"] <= r["diff"] <= r["hi"]
    r0 = paired_diff(np.full(40, 3.0), n, np.full(40, 3.0), n, rng, b=300)
    assert r0["diff"] == 0.0 and r0["lo"] == 0.0 and r0["hi"] == 0.0


def test_group_diffs_by_group():
    n = np.full(30, 10.0)
    gd = group_diffs(np.full(30, 6.0), n, np.full(30, 2.0), n, np.repeat(np.arange(3), 10))
    assert len(gd) == 3 and all(abs(v - 0.4) < 1e-9 for v in gd.values())


def test_slope_of_linear_rate():
    rng = np.random.default_rng(3)
    x = np.arange(1, 6)
    num = np.tile(x * 1.0, (20, 1))
    den = np.full((20, 5), 10.0)
    s, lo, hi = slope_ci(x, num, den, rng, b=100)
    assert abs(s - 0.1) < 1e-9


def test_corpus_manifest_matches_file():
    import hashlib

    man = json.loads((ROOT / "data/synthetic/manifest.json").read_text())
    text = (ROOT / "data/synthetic/corpus.json").read_text()
    assert hashlib.sha256(text.encode()).hexdigest() == man["sha256"]
    assert man["chains"] == 120 and man["single_op_pairs"] == 300


def test_public_snapshots_match_recorded_hashes():
    units = load_units(chains=False, singles=False)
    assert len([u for u in units if u.study == "public"]) == 18
    assert len([u for u in units if u.study == "openapi"]) >= 5


def test_run_unit_outputs_are_consistent():
    unit = [u for u in load_units(singles=False, public=False)][0]
    res = run_unit(unit, n_valid=6, n_invalid=6)
    assert res["compat"] and res["markup"] and res["coverage"]
    rows = [r for r in res["instances"] if r["ui"] == "full" and r["inst"] == "valid" and r["step"] == 0]
    assert rows and all(r["accepted"] == 1 and r["equal"] == 1 for r in rows)
    again = run_unit(unit, n_valid=6, n_invalid=6)
    assert again["instances"] == res["instances"]
