"""Transition replay: frozen plan integrity, strict format oracle, and the replay classification."""

import gzip
import hashlib
import json
import sys
from pathlib import Path

from schemaui.formatoracle import STRICT_FORMATS, strict_errors
from schemaui.refs import Model, is_valid

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import run_transitions as rt  # noqa: E402

S = "https://json-schema.org/draft/2020-12/schema"


def test_plan_matches_manifest_and_labels_are_outcome_free():
    raw = gzip.decompress((ROOT / "data/transitions/plan.json.gz").read_bytes())
    manifest = json.loads((ROOT / "data/transitions/manifest.json").read_text())
    assert hashlib.sha256(raw).hexdigest() == manifest["sha256"]
    plan = json.loads(raw)
    assert sum(len(s["transitions"]) for s in plan["schemas"]) == manifest["transitions"] == 480
    for s in plan["schemas"]:
        for r in s["records"]:
            own = r["ref_old"] if r["side"] == "old" else r["ref_new"]
            other = r["ref_new"] if r["side"] == "old" else r["ref_old"]
            assert own == 1
            assert r["validity"] == ("both" if other == 1 else ("stale" if r["side"] == "old" else "new_only"))
            assert set(r) & {"outcome", "accepted", "stored"} == set()


def test_strict_oracle_asserts_formats_the_reference_ignores():
    m = Model("t", {"$schema": S, "type": "object", "properties": {"h": {"type": "string", "format": "ipv6"},
                                                                     "t": {"type": "string", "format": "time"}}}, "#")
    bad = {"h": "2001:db8::zz", "t": "25:00:00Z"}
    assert is_valid(m, bad)
    assert strict_errors(m, bad) == ["format:ipv6", "format:time"]
    assert strict_errors(m, {"h": "2001:db8::1", "t": "10:00:00Z"}) == []
    assert "uri-template" in STRICT_FORMATS


def _x(side, form, validity="both"):
    rec = {"schema": "s", "side": side, "validity": validity, "value": {"a": 1, "b": False}, "ref_old": 1,
           "ref_new": 1 if validity == "both" else 0, "strict_errors_old": [], "strict_errors_new": [], "standard_errors_old": [], "standard_errors_new": [], "plan_old": [], "plan_new": []}
    t = {"tid": "s/1", "k": 1, "change_class": "additive", "old": 0, "new": 1}
    return {"rec": rec, "t": t, "form": form, "vid": f"s@{0 if form == 'old' else 1}", "replay": f"s/1/{side}/0@{form}",
            "relation": "own" if form == side else "cross"}


M = Model("s", {"$schema": S, "type": "object", "properties": {"a": {"type": "integer", "maximum": 5}, "b": {"type": "boolean"}}}, "#")


def test_classify_load_replays():
    ok = rt.classify_row(_x("old", "new"), {"submit": {"accepted": True, "data": {"a": 1, "b": False}}}, "load", "rjsf", M)
    assert (ok["outcome"], ok["direction"], ok["silent_loss"]) == ("exact", "backward", 0)
    lost = rt.classify_row(_x("old", "new"), {"submit": {"accepted": True, "data": {"a": 1}}}, "load", "rjsf", M)
    assert (lost["outcome"], lost["silent_loss"], lost["cause"]) == ("altered", 1, "values dropped")
    req = rt.classify_row(_x("new", "old"), {"submit": {"accepted": False, "errors": [{"keyword": "native:valueMissing"}]}}, "load", "rjsf", M)
    assert (req["outcome"], req["direction"], req["cause"]) == ("rejected_valid", "forward", "browser required check on an omitted optional object")
    comp = rt.classify_row(_x("old", "old"), {"submit": {"accepted": False, "errors": [{}]}, "raw": {"compileError": "no schema"}}, "load", "rjsf", M)
    assert comp["cause"] == "validator cannot compile the schema"
    stale = _x("old", "new", "stale")
    stale["rec"]["value"] = {"a": 9}
    stored = rt.classify_row(stale, {"submit": {"accepted": True, "data": {"a": 9}}}, "load", "jsoneditor", M)
    assert stored["outcome"] == "stored_invalid"
    fixed = rt.classify_row(stale, {"submit": {"accepted": True, "data": {"a": 5}}}, "load", "jsoneditor", M)
    assert (fixed["outcome"], fixed["silent_loss"]) == ("altered_to_valid", 1)
    crash = rt.classify_row(_x("old", "old"), {"error": "locator.click: Timeout 3000ms exceeded."}, "load", "rjsf", M)
    assert (crash["outcome"], crash["cause"]) == ("runtime_failure", "Submit not clickable within 3 s (form not mounted or page busy)")
    late = rt.classify_row(_x("old", "old"), {"error": "timeout: s/1/old/0@old"}, "typed", "rjsf", M)
    assert late["outcome"] == "timeout"


def test_typed_record_with_unfinished_plan_is_not_entered():
    x = _x("old", "old")
    x["rec"]["plan_old"] = [{"op": "set"}, {"op": "set"}]
    tr = {"steps": [{"op": "set", "status": "ok"}, {"op": "set", "status": "no_control"}], "submit": {"accepted": True, "data": {"a": 1}}}
    assert rt.classify_row(x, tr, "typed", "rjsf", M)["outcome"] == "not_entered"


def test_cluster_bootstrap_brackets_the_point_estimate():
    import numpy as np
    rows = [{"schema": f"s{i % 4}", "v": int(i % 3 == 0)} for i in range(40)]
    p, lo, hi = rt.boot_ratio(rows, lambda r: r["v"], lambda r: True, np.random.default_rng(1))
    assert lo <= p <= hi
    assert abs(p - sum(r["v"] for r in rows) / 40) < 1e-12
