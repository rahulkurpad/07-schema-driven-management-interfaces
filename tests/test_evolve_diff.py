import json

from schemaui.diff import classify, ui_edit_count
from schemaui.evolve import OPS, apply_op, build_chain
from schemaui.instances import valid_instances
from schemaui.models import DOMAINS
from schemaui.refs import is_valid
from schemaui.uimodel import compile_ui


def test_every_operator_applies_somewhere():
    for op in OPS:
        assert any(apply_op(f(), op, f"{n}:{i}") is not None for n, f in DOMAINS.items() for i in range(3)), op


def test_chain_is_deterministic():
    a = build_chain(DOMAINS["job_template"](), 3, 6)
    b = build_chain(DOMAINS["job_template"](), 3, 6)
    assert [v["op"] for v in a] == [v["op"] for v in b]
    assert [json.dumps(v["model"].doc, sort_keys=True) for v in a] == [json.dumps(v["model"].doc, sort_keys=True) for v in b]


def test_add_required_property_is_backward_breaking_and_observed():
    base = DOMAINS["inventory_item"]()
    new = apply_op(base, "add_required_property", "x:1")
    pred = classify(base, new)
    assert pred["backward_breaking"] and not pred["forward_breaking"]
    old_inst, _ = valid_instances(base, 20, "c")
    assert not all(is_valid(new, x) for x in old_inst)


def test_optional_property_is_backward_compatible():
    base = DOMAINS["user_profile"]()
    new = apply_op(base, "add_optional_property", "x:1")
    assert not classify(base, new)["backward_breaking"]
    old_inst, _ = valid_instances(base, 20, "c")
    assert all(is_valid(new, x) for x in old_inst)


def test_extract_ref_is_a_refactor_with_no_schema_or_control_change():
    base = DOMAINS["geo_layer"]()
    new = apply_op(base, "extract_ref", "x:1")
    assert new is not None
    c = classify(base, new)
    assert c["n_changes"] == 0
    assert ui_edit_count(compile_ui(base, "full")[0], compile_ui(new, "full")[0]) == 0


def test_annotation_change_counts_as_annotation_only():
    base = DOMAINS["geo_layer"]()
    new = apply_op(base, "edit_annotation", "x:1")
    c = classify(base, new)
    assert c["n_changes"] == 0 and c["n_annotation_changes"] >= 1


def test_oneof_pairwise_diff_localises_change():
    base = DOMAINS["job_template"]()
    new = base.copy()
    new.doc["properties"]["schedule"]["oneOf"][0]["properties"]["everyMinutes"]["maximum"] = 10
    c = classify(base, new)
    assert c["backward_breaking"] and not c["forward_breaking"]
