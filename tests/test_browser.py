from schemaui.browser import build_plan, choose_branch, classify, value_diff
from schemaui.refs import Model

S = "https://json-schema.org/draft/2020-12/schema"


def model(schema):
    return Model("t", {"$schema": S, **schema}, "#")


def test_plan_walks_branches_arrays_keys_and_conditionals():
    m = model({
        "type": "object",
        "properties": {
            "n": {"oneOf": [{"type": "integer"}, {"type": "string", "enum": ["auto"]}]},
            "tags": {"type": "array", "items": {"type": "string"}},
            "labels": {"type": "object", "patternProperties": {"^x-": {"type": "string"}}, "additionalProperties": False},
            "c": {"type": "string"},
        },
        "if": {"properties": {"c": {"const": "US"}}},
        "then": {"properties": {"zip": {"type": "string"}}},
    })
    v = {"n": "auto", "tags": ["a", "b"], "labels": {"x-a": "1"}, "c": "US", "zip": "98101"}
    ops = [(s["op"], tuple(s["path"])) for s in build_plan(m, v)]
    assert ("branch", ("n",)) in ops
    assert ("items", ("tags",)) in ops and ("set", ("tags", 1)) in ops
    assert ("key", ("labels",)) in ops and ("set", ("labels", "x-a")) in ops
    assert ("set", ("zip",)) in ops
    branch = next(s for s in build_plan(m, v) if s["op"] == "branch")
    assert branch["index"] == 1
    key = next(s for s in build_plan(m, v) if s["op"] == "key")
    assert key["via"] == "pattern" and key["subtree"] == {"x-a": "1"}


def test_choose_branch_prefers_satisfied_branch():
    m = model({})
    branches = [{"type": "object", "required": ["a"]}, {"type": "object", "required": ["b"]}]
    assert choose_branch(m, branches, {}, {"b": 1}) == 1
    assert choose_branch(m, branches, {}, {}) == 0


def test_classify_covers_taxonomy():
    assert classify(1, True, True, True, 1) == "exact"
    assert classify(1, True, True, False, 1) == "altered"
    assert classify(1, True, False, False, -1) == "rejected_valid"
    assert classify(0, True, False, False, -1) == "rejected_invalid"
    assert classify(0, True, True, False, 1) == "altered_to_valid"
    assert classify(0, True, True, False, 0) == "stored_invalid"
    assert classify(1, False, True, True, 1) == "not_entered"


def test_value_diff_separates_lost_changed_added():
    d = value_diff({"a": 1, "b": {"c": 2}, "l": [1, 2]}, {"a": "1", "b": {}, "l": [1], "z": 0})
    assert d == {"lost": ["/b/c", "/l/1"], "changed": ["/a"], "added": ["/z"]}
