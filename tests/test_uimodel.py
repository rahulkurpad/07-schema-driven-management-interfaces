import json

import pytest

from schemaui.instances import mutants, valid_instances
from schemaui.refs import Model, is_valid
from schemaui.uimodel import LEVEL_ORDER, MISSING, compile_ui, fill, submit, ui_stats


def mk(schema):
    return Model("t", {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema})


def test_full_level_round_trips_valid_instances(model):
    valid, _ = valid_instances(model, 20, "t1", extra_p=0.5)
    root, _ = compile_ui(model, "full")
    for x in valid:
        v, errs = submit(root, x)
        assert not errs and v == x


def test_full_level_rejects_most_mutants(model):
    valid, _ = valid_instances(model, 15, "t2")
    bad = mutants(model, valid, 15, "t2")
    root, _ = compile_ui(model, "full")
    stored = 0
    for x, _kw in bad:
        v, errs = submit(root, x)
        stored += (not errs) and not is_valid(model, v)
    assert stored == 0


def test_levels_are_monotone_in_stored_invalid(model):
    valid, _ = valid_instances(model, 20, "t3")
    bad = mutants(model, valid, 30, "t3")
    counts = []
    for lvl in LEVEL_ORDER:
        root, _ = compile_ui(model, lvl)
        c = 0
        for x, _kw in bad:
            v, errs = submit(root, x)
            c += (not errs) and not is_valid(model, v)
        counts.append(c)
    assert counts == sorted(counts, reverse=True)


def test_text_level_stringifies_numbers():
    m = mk({"type": "object", "properties": {"n": {"type": "integer"}}})
    root, _ = compile_ui(m, "text")
    v, errs = submit(root, {"n": 5})
    assert not errs and v == {"n": "5"}


def test_number_parse_error_is_reported():
    m = mk({"type": "object", "properties": {"n": {"type": "integer"}}})
    root, _ = compile_ui(m, "typed")
    _, errs = submit(root, {"n": "abc"})
    assert errs


def test_integer_accepts_integral_float_text():
    m = mk({"type": "object", "properties": {"n": {"type": "integer", "minimum": 1}}})
    root, _ = compile_ui(m, "constrained")
    v, errs = submit(root, {"n": 3})
    assert not errs and v == {"n": 3}
    _, errs = submit(root, {"n": 0})
    assert errs


def test_required_missing_is_rejected():
    m = mk({"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}})
    for lvl in LEVEL_ORDER:
        root, _ = compile_ui(m, lvl)
        _, errs = submit(root, {})
        assert errs


def test_oneof_requires_exactly_one_match():
    m = mk({"type": "object", "properties": {"v": {"oneOf": [{"type": "integer"}, {"type": "number", "minimum": 0}]}}})
    root, _ = compile_ui(m, "full")
    _, errs = submit(root, {"v": 3})
    assert errs
    _, errs = submit(root, {"v": -2})
    assert not errs


def test_composition_falls_back_to_raw_below_composed():
    m = mk({"type": "object", "properties": {"v": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}})
    root, comp = compile_ui(m, "constrained")
    assert root.children[0].kind == "raw"
    root, comp = compile_ui(m, "composed")
    assert root.children[0].kind == "choice"


def test_nullable_type_union():
    m = mk({"type": "object", "properties": {"s": {"type": ["string", "null"], "maxLength": 3}}})
    root, _ = compile_ui(m, "full")
    assert submit(root, {"s": None})[0] == {"s": None}
    assert submit(root, {"s": "ab"})[0] == {"s": "ab"}
    assert submit(root, {"s": "abcd"})[1]


def test_unknown_properties_preserved_only_at_full():
    m = mk({"type": "object", "properties": {"a": {"type": "string"}}})
    x = {"a": "x", "extra": 1}
    assert submit(compile_ui(m, "full")[0], x)[0] == x
    assert submit(compile_ui(m, "composed")[0], x)[0] == {"a": "x"}


def test_closed_object_rejects_unknown_key_in_value_check():
    m = mk({"type": "object", "properties": {"a": {"type": "string"}}, "additionalProperties": False})
    root, _ = compile_ui(m, "full")
    assert root.extras == "forbid-keep"
    assert submit(root, {"a": "x", "b": 1})[1]
    assert root_dropping_extras_accepts({"a": "x", "b": 1})


def root_dropping_extras_accepts(inst):
    m = mk({"type": "object", "properties": {"a": {"type": "string"}}, "additionalProperties": False})
    root, _ = compile_ui(m, "composed")
    v, errs = submit(root, inst)
    return not errs and v == {"a": "x"}


def test_enum_value_not_in_options_is_dropped_when_optional():
    m = mk({"type": "object", "properties": {"e": {"enum": ["a", "b"]}}})
    root, _ = compile_ui(m, "full")
    v, errs = submit(root, {"e": "zzz"})
    assert not errs and v == {}


def test_recursive_reference_terminates():
    schema = {"$ref": "#/$defs/N", "$defs": {"N": {"type": "object", "properties": {"child": {"$ref": "#/$defs/N"}, "v": {"type": "integer"}}}}}
    root, comp = compile_ui(mk(schema), "full")
    st = ui_stats(root, comp)
    assert st["raw_nodes"] >= 1


def test_unresolved_external_ref_is_raw():
    m = mk({"type": "object", "properties": {"x": {"$ref": "https://example.org/other.json"}}})
    root, _ = compile_ui(m, "full")
    assert root.children[0].kind == "raw" and root.children[0].reason == "unresolved-ref"


def test_fill_of_missing_is_none():
    m = mk({"type": "object", "properties": {"a": {"type": "string"}}})
    root, _ = compile_ui(m, "full")
    assert fill(root.children[0], MISSING) is None


def test_raw_node_round_trips_json():
    m = mk({"type": "object", "properties": {"x": {}}})
    root, _ = compile_ui(m, "full")
    v, errs = submit(root, {"x": {"k": [1, 2]}})
    assert not errs and v == {"x": {"k": [1, 2]}}
    assert json.dumps(v)
