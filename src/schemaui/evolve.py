"""Controlled schema-evolution operators and seeded evolution chains.

Each operator edits a copy of a model in place and returns True when it found a site to edit. A step is
kept only when the edited document is a valid schema and still admits enough sampled instances.
"""

from __future__ import annotations

import copy
import json
import random
from typing import Any, Callable

from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for

from .instances import valid_instances
from .refs import Model, Unresolvable, resolve_pointer


def _all_schemas(m: Model) -> list[dict]:
    out: list[dict] = []
    seen: set[int] = set()

    def visit(s: Any) -> None:
        if not isinstance(s, dict) or id(s) in seen:
            return
        seen.add(id(s))
        out.append(s)
        for k in ("properties", "$defs", "definitions", "schemas"):
            if isinstance(s.get(k), dict):
                for v in s[k].values():
                    visit(v)
        for k in ("items", "additionalProperties"):
            visit(s.get(k))
        for k in ("oneOf", "anyOf", "allOf"):
            for v in s.get(k, []) or []:
                visit(v)

    doc = m.doc
    visit(doc)
    if "components" in doc:
        for v in doc["components"].get("schemas", {}).values():
            visit(v)
    return out


def _real(m: Model, s: Any) -> dict | None:
    hops = 0
    while isinstance(s, dict) and "$ref" in s and hops < 8:
        try:
            s = resolve_pointer(m.doc, s["$ref"])
        except Unresolvable:
            return None
        hops += 1
    return s if isinstance(s, dict) else None


def _objects(m: Model) -> list[dict]:
    return [s for s in _all_schemas(m) if isinstance(s.get("properties"), dict) and s["properties"]]


def _props(m: Model) -> list[tuple[dict, str]]:
    return [(o, k) for o in _objects(m) for k in o["properties"]]


def _new_prop(r: random.Random) -> dict:
    opts = [
        {"type": "string", "maxLength": 40},
        {"type": "integer", "minimum": 0, "maximum": 100},
        {"enum": ["a", "b", "c"]},
        {"type": "boolean"},
        {"type": "array", "items": {"type": "string", "maxLength": 20}, "maxItems": 5},
        {"type": "string", "format": "date"},
    ]
    s = copy.deepcopy(r.choice(opts))
    if r.random() < 0.5:
        s["title"] = "Added field"
    return s


def _name(r: random.Random, base: str = "added") -> str:
    return f"{base}{r.randint(10, 99)}"


def op_add_optional_property(m: Model, r: random.Random) -> bool:
    o = r.choice(_objects(m))
    o["properties"][_name(r)] = _new_prop(r)
    return True


def op_add_required_property(m: Model, r: random.Random) -> bool:
    o = r.choice(_objects(m))
    k = _name(r, "needed")
    o["properties"][k] = _new_prop(r)
    o.setdefault("required", []).append(k)
    return True


def op_remove_property(m: Model, r: random.Random) -> bool:
    c = [(o, k) for o, k in _props(m) if k not in o.get("required", []) and not _referenced(o, k)]
    if not c:
        return False
    o, k = r.choice(c)
    del o["properties"][k]
    return True


def _referenced(o: dict, k: str) -> bool:
    dr = o.get("dependentRequired", {})
    return k in dr or any(k in v for v in dr.values())


def op_make_optional(m: Model, r: random.Random) -> bool:
    c = [o for o in _objects(m) if o.get("required")]
    if not c:
        return False
    o = r.choice(c)
    o["required"].remove(r.choice(o["required"]))
    if not o["required"]:
        del o["required"]
    return True


def op_make_required(m: Model, r: random.Random) -> bool:
    c = [(o, k) for o, k in _props(m) if k not in o.get("required", [])]
    if not c:
        return False
    o, k = r.choice(c)
    o.setdefault("required", []).append(k)
    return True


def op_rename_property(m: Model, r: random.Random) -> bool:
    c = [(o, k) for o, k in _props(m) if not _referenced(o, k)]
    if not c:
        return False
    o, k = r.choice(c)
    new = k + "V2"
    o["properties"] = {(new if key == k else key): v for key, v in o["properties"].items()}
    if k in o.get("required", []):
        o["required"] = [new if x == k else x for x in o["required"]]
    return True


def _scalars(m: Model) -> list[dict]:
    out = []
    for o, k in _props(m):
        s = _real(m, o["properties"][k])
        if s is not None:
            out.append(s)
    return out


def op_widen_type(m: Model, r: random.Random) -> bool:
    c = [s for s in _scalars(m) if s.get("type") in ("integer", "string") and "enum" not in s]
    if not c:
        return False
    s = r.choice(c)
    s["type"] = "number" if s["type"] == "integer" else ["string", "null"]
    return True


def op_narrow_type(m: Model, r: random.Random) -> bool:
    c = [s for s in _scalars(m) if s.get("type") == "number" or s.get("type") == ["string", "null"]]
    if not c:
        return False
    s = r.choice(c)
    s["type"] = "integer" if s["type"] == "number" else "string"
    return True


def op_add_enum_value(m: Model, r: random.Random) -> bool:
    c = [s for s in _all_schemas(m) if isinstance(s.get("enum"), list) and s["enum"] and all(isinstance(x, str) for x in s["enum"])]
    if not c:
        return False
    r.choice(c)["enum"].append(_name(r, "extra"))
    return True


def op_remove_enum_value(m: Model, r: random.Random) -> bool:
    c = [s for s in _all_schemas(m) if isinstance(s.get("enum"), list) and len(s["enum"]) >= 3]
    if not c:
        return False
    s = r.choice(c)
    s["enum"].pop(r.randrange(len(s["enum"])))
    return True


def op_tighten_range(m: Model, r: random.Random) -> bool:
    c = [s for s in _scalars(m) if s.get("type") in ("integer", "number")]
    if not c:
        return False
    s = r.choice(c)
    if "maximum" in s:
        lo = s.get("minimum", 0)
        s["maximum"] = type(s["maximum"])(lo + (s["maximum"] - lo) // 2) if isinstance(s["maximum"], int) else lo + (s["maximum"] - lo) / 2
    elif "minimum" in s:
        s["minimum"] = s["minimum"] + 10
    else:
        s["maximum"] = 50
    return True


def op_loosen_range(m: Model, r: random.Random) -> bool:
    c = [s for s in _scalars(m) if s.get("type") in ("integer", "number") and ("maximum" in s or "minimum" in s)]
    if not c:
        return False
    s = r.choice(c)
    if "maximum" in s:
        s["maximum"] = s["maximum"] * 2
    else:
        s["minimum"] = s["minimum"] - 10
    return True


def op_tighten_length(m: Model, r: random.Random) -> bool:
    c = [s for s in _scalars(m) if s.get("type") == "string" and not any(k in s for k in ("enum", "format", "pattern"))]
    if not c:
        return False
    s = r.choice(c)
    s["maxLength"] = max(1, s["maxLength"] // 3) if "maxLength" in s else 6
    return True


def op_add_format(m: Model, r: random.Random) -> bool:
    c = [s for s in _scalars(m) if s.get("type") == "string" and not any(k in s for k in ("enum", "format", "pattern"))]
    if not c:
        return False
    r.choice(c)["format"] = "email"
    return True


def op_forbid_additional(m: Model, r: random.Random) -> bool:
    c = [o for o in _objects(m) if o.get("additionalProperties", True) is not False]
    if not c:
        return False
    r.choice(c)["additionalProperties"] = False
    return True


def op_allow_additional(m: Model, r: random.Random) -> bool:
    c = [o for o in _objects(m) if o.get("additionalProperties") is False]
    if not c:
        return False
    del r.choice(c)["additionalProperties"]
    return True


def op_nest_properties(m: Model, r: random.Random) -> bool:
    c = [o for o in _objects(m) if len([k for k in o["properties"] if k not in o.get("required", []) and not _referenced(o, k)]) >= 2]
    if not c:
        return False
    o = r.choice(c)
    opt = [k for k in o["properties"] if k not in o.get("required", []) and not _referenced(o, k)]
    pick = r.sample(opt, 2)
    group = {"type": "object", "properties": {k: o["properties"].pop(k) for k in pick}}
    o["properties"][_name(r, "group")] = group
    return True


def op_widen_to_oneof(m: Model, r: random.Random) -> bool:
    c = [(o, k) for o, k in _props(m) if isinstance(o["properties"][k], dict) and o["properties"][k].get("type") in ("string", "integer")
         and "enum" not in o["properties"][k]]
    if not c:
        return False
    o, k = r.choice(c)
    sub = o["properties"][k]
    title = sub.pop("title", None)
    wrapped: dict = {"oneOf": [sub, {"title": "Structured", "type": "object", "required": ["value"], "properties": {"value": copy.deepcopy(sub)}}]}
    if title:
        wrapped["title"] = title
    o["properties"][k] = wrapped
    return True


def op_add_oneof_branch(m: Model, r: random.Random) -> bool:
    c = [s for s in _all_schemas(m) if isinstance(s.get("oneOf"), list) or isinstance(s.get("anyOf"), list)]
    if not c:
        return False
    s = r.choice(c)
    key = "oneOf" if "oneOf" in s else "anyOf"
    s[key].append({"title": "Reference", "type": "object", "required": ["refId"], "properties": {"refId": {"type": "integer", "minimum": 0}},
                   "additionalProperties": False})
    return True


def _def_target(m: Model) -> tuple[dict, str]:
    if "components" in m.doc:
        return m.doc["components"]["schemas"], "#/components/schemas/"
    return m.doc.setdefault("$defs", {}), "#/$defs/"


def op_extract_ref(m: Model, r: random.Random) -> bool:
    c = [(o, k) for o, k in _props(m) if isinstance(o["properties"][k], dict) and o["properties"][k].get("type") == "object"
         and "properties" in o["properties"][k] and "$ref" not in o["properties"][k]]
    if not c:
        return False
    o, k = r.choice(c)
    sub = o["properties"][k]
    title = sub.pop("title", None)
    store, prefix = _def_target(m)
    name = f"Extracted{r.randint(10, 99)}"
    store[name] = sub
    ref: dict = {"$ref": prefix + name}
    if title:
        ref["title"] = title
    o["properties"][k] = ref
    return True


def op_inline_ref(m: Model, r: random.Random) -> bool:
    c = [(o, k) for o, k in _props(m) if isinstance(o["properties"][k], dict) and "$ref" in o["properties"][k]
         and isinstance(_real(m, o["properties"][k]), dict) and "$ref" not in json.dumps(_real(m, o["properties"][k]))]
    if not c:
        return False
    o, k = r.choice(c)
    sub = o["properties"][k]
    target = copy.deepcopy(_real(m, sub))
    for key, v in sub.items():
        if key != "$ref":
            target[key] = v
    o["properties"][k] = target
    return True


def op_edit_annotation(m: Model, r: random.Random) -> bool:
    o, k = r.choice(_props(m))
    s = o["properties"][k]
    if not isinstance(s, dict):
        return False
    s["title"] = (s.get("title") or k) + " (revised)"
    s["description"] = "Revised help text."
    return True


def op_add_dependent_required(m: Model, r: random.Random) -> bool:
    c = [o for o in _objects(m) if len([k for k in o["properties"] if k not in o.get("required", [])]) >= 2 and "dependentRequired" not in o]
    if not c:
        return False
    o = r.choice(c)
    opt = [k for k in o["properties"] if k not in o.get("required", [])]
    a, b = r.sample(opt, 2)
    o["dependentRequired"] = {a: [b]}
    return True


def op_tighten_array(m: Model, r: random.Random) -> bool:
    c = [s for s in _scalars(m) if s.get("type") == "array"]
    if not c:
        return False
    r.choice(c)["maxItems"] = 1
    return True


OPS: dict[str, tuple[Callable[[Model, random.Random], bool], str]] = {
    "add_optional_property": (op_add_optional_property, "additive"),
    "add_required_property": (op_add_required_property, "tightening"),
    "remove_property": (op_remove_property, "structural"),
    "make_optional": (op_make_optional, "loosening"),
    "make_required": (op_make_required, "tightening"),
    "rename_property": (op_rename_property, "structural"),
    "widen_type": (op_widen_type, "loosening"),
    "narrow_type": (op_narrow_type, "tightening"),
    "add_enum_value": (op_add_enum_value, "loosening"),
    "remove_enum_value": (op_remove_enum_value, "tightening"),
    "tighten_range": (op_tighten_range, "tightening"),
    "loosen_range": (op_loosen_range, "loosening"),
    "tighten_length": (op_tighten_length, "tightening"),
    "add_format": (op_add_format, "tightening"),
    "forbid_additional": (op_forbid_additional, "tightening"),
    "allow_additional": (op_allow_additional, "loosening"),
    "nest_properties": (op_nest_properties, "structural"),
    "widen_to_oneof": (op_widen_to_oneof, "composition"),
    "add_oneof_branch": (op_add_oneof_branch, "composition"),
    "extract_ref": (op_extract_ref, "refactor"),
    "inline_ref": (op_inline_ref, "refactor"),
    "edit_annotation": (op_edit_annotation, "annotation"),
    "add_dependent_required": (op_add_dependent_required, "unsupported"),
    "tighten_array": (op_tighten_array, "tightening"),
}


def schema_ok(m: Model, seed: str, min_valid: int = 15) -> bool:
    schema = m.reference_schema()
    try:
        validator_for(schema).check_schema(schema)
    except SchemaError:
        return False
    inst, _ = valid_instances(m, 20, f"ok:{seed}")
    return len(inst) >= min_valid


def apply_op(m: Model, op: str, seed: str) -> Model | None:
    r = random.Random(f"op:{op}:{seed}")
    new = m.copy()
    fn, _ = OPS[op]
    if not fn(new, r):
        return None
    return new if schema_ok(new, f"{op}:{seed}") else None


def build_chain(base: Model, seed: int, length: int = 8) -> list[dict]:
    """Return versions [{index, op, family, model}] with version 0 the base model."""
    r = random.Random(f"chain:{base.name}:{seed}")
    versions = [{"index": 0, "op": None, "family": None, "model": base.copy()}]
    cur = base
    names = list(OPS)
    for i in range(1, length + 1):
        order = names[:]
        r.shuffle(order)
        for op in order:
            new = apply_op(cur, op, f"{base.name}:{seed}:{i}")
            if new is not None:
                versions.append({"index": i, "op": op, "family": OPS[op][1], "model": new})
                cur = new
                break
        else:
            break
    return versions
