import pytest

from schemaui.instances import mutants, valid_instances
from schemaui.refs import Model, Unresolvable, is_valid, resolve_pointer
from schemaui.schema_util import Unmergeable, flatten_allof, merge_schemas


def test_sampled_instances_are_valid_and_deterministic(model):
    a, _ = valid_instances(model, 10, "s")
    b, _ = valid_instances(model, 10, "s")
    assert a == b and all(is_valid(model, x) for x in a)


def test_mutants_are_invalid_and_single_fault_keyword_reported(model):
    valid, _ = valid_instances(model, 10, "s")
    for x, kw in mutants(model, valid, 10, "s"):
        assert not is_valid(model, x) and kw


def test_pointer_resolution():
    doc = {"a": {"b/c": [10, 20]}}
    assert resolve_pointer(doc, "#/a/b~1c/1") == 20
    with pytest.raises(Unresolvable):
        resolve_pointer(doc, "#/a/zzz")
    with pytest.raises(Unresolvable):
        resolve_pointer(doc, "https://example.org/x")


def test_openapi_entry_validates():
    doc = {"openapi": "3.1.0", "components": {"schemas": {"A": {"type": "object", "required": ["x"], "properties": {"x": {"type": "integer"}}}}}}
    m = Model("a", doc, "#/components/schemas/A")
    assert is_valid(m, {"x": 1}) and not is_valid(m, {"x": "1"}) and not is_valid(m, {})


def test_allof_merge_takes_tighter_bounds():
    doc = {}
    out = merge_schemas(doc, {"minimum": 1, "maximum": 10}, {"minimum": 3, "maximum": 20})
    assert out["minimum"] == 3 and out["maximum"] == 10
    with pytest.raises(Unmergeable):
        merge_schemas(doc, {"type": "string"}, {"type": "integer"})
    assert flatten_allof(doc, {"allOf": [{"required": ["a"]}, {"required": ["b"]}]})["required"] == ["a", "b"]


def test_regexgen_matches_patterns():
    import random
    import re

    from schemaui.regexgen import generate

    r = random.Random(1)
    for pat in [r"^[_a-zA-Z][a-zA-Z0-9_-]*$", r"^\d{3}-[A-Z]{2}$", r"^(foo|bar)-\d+$", r"^[^/]+\.json$", r"^x-"]:
        for _ in range(10):
            s = generate(pat, r, 1, 60)
            assert s is not None and re.search(pat, s), pat
    assert generate(r"^(?=a)b$", r) is None


def test_sampler_satisfies_min_properties_and_pattern_properties():
    from schemaui.instances import valid_instances
    from schemaui.refs import Model

    doc = {"type": "object", "properties": {"jobs": {"type": "object", "minProperties": 1, "patternProperties": {"^[a-z][a-z0-9_]*$": {"type": "integer"}}, "additionalProperties": False}}, "required": ["jobs"]}
    out, st = valid_instances(Model("t", doc), 10, "t")
    assert st.kept == 10 and all(len(x["jobs"]) >= 1 for x in out)


def test_sampler_keeps_oneof_exclusive():
    from schemaui.instances import valid_instances
    from schemaui.refs import Model

    doc = {"oneOf": [{"type": "object", "additionalProperties": False, "properties": {"a": {"type": "string"}}},
                      {"type": "object", "additionalProperties": False, "properties": {"b": {"type": "string"}}}]}
    out, st = valid_instances(Model("t", doc), 10, "t")
    assert st.kept == 10
