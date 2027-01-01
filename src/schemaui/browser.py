"""Browser interaction replay: generator-neutral entry plans and outcome classification.

A plan is the list of abstract user actions that enter one record into an empty form: choose a oneOf or anyOf branch,
add array items, add a property name, set a scalar. The same plan is given to every generator; a small adapter per
generator (baselines/browser/replay.mjs) turns each action into browser input events. Plans are built from the
schema and the record only, so they do not depend on what a generator renders.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from .refs import JSON_SCHEMA_2020, Model, Unresolvable, deref, validator_for_model
from .schema_util import Unmergeable, flatten_allof, jeq, merge_schemas

Path = list[Any]


def _sub_model(model: Model, schema: Any) -> Model:
    doc: dict[str, Any] = {k: copy.deepcopy(model.doc[k]) for k in ("$defs", "definitions", "components", "$id", "id") if k in model.doc}
    doc["$schema"] = model.doc.get("$schema", JSON_SCHEMA_2020)
    doc["allOf"] = [schema]
    return Model(model.name, doc, "#", model.ext)


def _errors(model: Model, schema: Any, value: Any) -> int:
    """Number of reference-validator errors of value under a subschema of model (local references resolve)."""
    sub = _sub_model(model, schema)
    try:
        return sum(1 for _ in validator_for_model(sub).iter_errors(value))
    except Unresolvable:
        return 10**6


def _validates(model: Model, schema: Any, value: Any) -> bool:
    return _errors(model, schema, value) == 0


def _resolve(model: Model, schema: Any) -> Any:
    try:
        return flatten_allof(model.doc, schema)
    except (Unmergeable, Unresolvable):
        return deref(model.doc, schema)


def choose_branch(model: Model, branches: list[Any], base: dict, value: Any) -> int:
    """Index of the first branch the value satisfies, else the branch with fewest errors (first on ties)."""
    scored = []
    for i, b in enumerate(branches):
        try:
            merged = merge_schemas(model.doc, base, b)
        except (Unmergeable, Unresolvable):
            merged = b
        scored.append((_errors(model, merged, value), i))
    for n, i in scored:
        if n == 0:
            return i
    return min(scored)[1]


def _type_of(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def build_plan(model: Model, value: Any) -> list[dict]:
    steps: list[dict] = []
    _walk(model, model.root_schema() if model.entry != "#" else model.doc, value, [], steps, 0)
    return steps


def _walk(model: Model, schema: Any, value: Any, path: Path, steps: list[dict], depth: int) -> None:
    if depth > 24:
        steps.append({"op": "set", "path": path, "value": value, "hint": "depth"})
        return
    s = _resolve(model, schema)
    if not isinstance(s, dict):
        steps.append({"op": "set", "path": path, "value": value})
        return
    for kw in ("oneOf", "anyOf"):
        if isinstance(s.get(kw), list) and s[kw]:
            base = {k: v for k, v in s.items() if k != kw}
            i = choose_branch(model, s[kw], base, value)
            steps.append({"op": "branch", "path": path, "keyword": kw, "index": i, "n": len(s[kw])})
            try:
                s = merge_schemas(model.doc, base, s[kw][i])
            except (Unmergeable, Unresolvable):
                s = _resolve(model, s[kw][i])
            s = _resolve(model, s)
            break
    if isinstance(value, dict):
        _walk_object(model, s, value, path, steps, depth)
    elif isinstance(value, list):
        steps.append({"op": "items", "path": path, "n": len(value)})
        items = s.get("items", {})
        for i, x in enumerate(value):
            _walk(model, items if isinstance(items, (dict, bool)) else {}, x, path + [i], steps, depth + 1)
    else:
        step = {"op": "set", "path": path, "value": value, "type": _type_of(value)}
        if "format" in s:
            step["format"] = s["format"]
        if "enum" in s or "const" in s:
            step["enum"] = True
        steps.append(step)


def _walk_object(model: Model, s: dict, value: dict, path: Path, steps: list[dict], depth: int) -> None:
    props = dict(s.get("properties") or {})
    if "if" in s:
        branch = s.get("then") if _validates(model, s["if"], value) else s.get("else")
        if isinstance(branch, dict):
            branch = _resolve(model, branch)
            for k, sub in (branch.get("properties") or {}).items():
                props[k] = {"allOf": [props[k], sub]} if k in props else sub
    declared = [k for k in props if k in value]
    rest = [k for k in value if k not in props]
    for k in declared:
        _walk(model, props[k], value[k], path + [k], steps, depth + 1)
    patterns = s.get("patternProperties") or {}
    extra = s.get("additionalProperties", True)
    for k in rest:
        sub: Any = None
        via = "additional"
        for pat, psub in patterns.items():
            if re.search(pat, k):
                sub, via = psub, "pattern"
                break
        if sub is None:
            sub = extra if isinstance(extra, dict) else {}
            if extra is False:
                via = "forbidden"
        steps.append({"op": "key", "path": path, "key": k, "via": via, "subtree": value})
        _walk(model, sub, value[k], path + [k], steps, depth + 1)


def classify(ref_record: int, entered: bool, accepted: bool, equal: bool, ref_stored: int) -> str:
    """Outcome of one replay, in the taxonomy of the paper plus `not_entered` for records the UI could not take."""
    if not entered:
        return "not_entered"
    if ref_record:
        if not accepted:
            return "rejected_valid"
        return "exact" if equal else "altered"
    if not accepted:
        return "rejected_invalid"
    return "altered_to_valid" if ref_stored == 1 else "stored_invalid"


def value_diff(record: Any, stored: Any, path: str = "") -> dict[str, list[str]]:
    """Paths whose value was lost (present in the record, absent or different in the stored value) or added."""
    out: dict[str, list[str]] = {"lost": [], "changed": [], "added": []}
    if isinstance(record, dict) and isinstance(stored, dict):
        for k, v in record.items():
            p = f"{path}/{k}"
            if k not in stored:
                out["lost"].append(p)
            else:
                for key, vals in value_diff(v, stored[k], p).items():
                    out[key] += vals
        out["added"] += [f"{path}/{k}" for k in stored if k not in record]
        return out
    if isinstance(record, list) and isinstance(stored, list):
        for i, v in enumerate(record):
            if i >= len(stored):
                out["lost"].append(f"{path}/{i}")
            else:
                for key, vals in value_diff(v, stored[i], f"{path}/{i}").items():
                    out[key] += vals
        out["added"] += [f"{path}/{i}" for i in range(len(record), len(stored))]
        return out
    if not jeq(record, stored):
        out["changed"].append(path or "/")
    return out


def reference_valid(model: Model, value: Any) -> int:
    try:
        return int(validator_for_model(model).is_valid(value))
    except Unresolvable:
        return -1


def reference_errors(model: Model, value: Any) -> list[str]:
    try:
        return sorted({f"format:{e.validator_value}" if e.validator == "format" else str(e.validator)
                       for e in validator_for_model(model).iter_errors(value)})
    except Unresolvable:
        return ["unresolvable"]


def dumps(x: Any) -> str:
    return json.dumps(x, sort_keys=True, separators=(",", ":"))
