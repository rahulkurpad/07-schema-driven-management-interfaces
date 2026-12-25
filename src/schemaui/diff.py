"""Rule-based schema compatibility classifier and form-model signature differ.

The classifier compares two schemas structurally after inlining references and decides, for each change,
whether data valid under the old schema can become invalid under the new one (backward breaking) and
whether data valid under the new schema can be invalid under the old one (forward breaking). It is a
small checker written for this study, not a complete subschema decision procedure.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .refs import Model, Unresolvable, deref
from .schema_util import ANNOTATIONS, Unmergeable, flatten_allof, infer_type
from .uimodel import Node

NUM_ORDER = {"integer": {"integer"}, "number": {"integer", "number"}}
MIN_LIKE = ("minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties")
MAX_LIKE = ("maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties")
KNOWN = set(MIN_LIKE) | set(MAX_LIKE) | {
    "type", "enum", "const", "required", "properties", "additionalProperties", "items", "oneOf", "anyOf",
    "pattern", "format", "uniqueItems", "multipleOf", "nullable", "$ref", "allOf",
}


@dataclass
class Change:
    path: str
    kind: str
    backward: bool
    forward: bool
    annotation: bool = False


def normalize(doc: dict, schema: Any, refs: int = 0) -> Any:
    """Inline references and allOf into a plain tree. Cycles are cut after 3 hops."""
    if schema is True or schema == {}:
        return {}
    if not isinstance(schema, dict):
        return {"$never": True}
    if "$ref" in schema:
        refs += 1
        if refs > 3:
            return {"$cycle": True}
    try:
        s = flatten_allof(doc, schema)
    except (Unresolvable, Unmergeable):
        return {"$unresolved": True}
    out: dict = {}
    for k, v in s.items():
        if k == "properties":
            out[k] = {p: normalize(doc, sub, refs) for p, sub in v.items()}
        elif k == "items" and isinstance(v, dict):
            out[k] = normalize(doc, v, refs)
        elif k == "additionalProperties" and isinstance(v, dict):
            out[k] = normalize(doc, v, refs)
        elif k in ("oneOf", "anyOf"):
            out[k] = [normalize(doc, b, refs) for b in v]
        elif k in ANNOTATIONS and k not in ("title", "description", "default"):
            continue
        else:
            out[k] = v
    return out


def _types(s: dict) -> set[str] | None:
    t = s.get("type")
    if t is None:
        t = infer_type(s)
    if t is None:
        return None
    ts = set(t) if isinstance(t, list) else {t}
    out: set[str] = set()
    for x in ts:
        out |= {"integer", "number"} if x == "number" else {x}
    if s.get("nullable") is True:
        out.add("null")
    return out


def _dump(x: Any) -> str:
    return json.dumps(x, sort_keys=True)


def diff_schemas(old: Any, new: Any, path: str = "") -> list[Change]:
    ch: list[Change] = []
    if not isinstance(old, dict) or not isinstance(new, dict):
        return ch
    if _dump(old) == _dump(new):
        return ch
    for ann in ("title", "description", "default"):
        if old.get(ann) != new.get(ann):
            ch.append(Change(path, f"annotation:{ann}", False, False, annotation=True))
    ot, nt = _types(old), _types(new)
    if ot != nt and ot is not None and nt is not None:
        ch.append(Change(path, "type", not ot <= nt, not nt <= ot))
    elif ot != nt:
        ch.append(Change(path, "type-untyped", ot is not None, nt is not None))
    if ("enum" in old) or ("enum" in new):
        oe = old.get("enum")
        ne = new.get("enum")
        if oe != ne:
            if oe is None:
                ch.append(Change(path, "enum-added", True, False))
            elif ne is None:
                ch.append(Change(path, "enum-removed", False, True))
            else:
                os_, ns = {_dump(x) for x in oe}, {_dump(x) for x in ne}
                if os_ != ns:
                    ch.append(Change(path, "enum-values", bool(os_ - ns), bool(ns - os_)))
    if old.get("const") != new.get("const") and ("const" in old or "const" in new):
        ch.append(Change(path, "const", "const" in new, "const" in old))
    for k in MIN_LIKE + MAX_LIKE:
        a, b = old.get(k), new.get(k)
        if a == b or isinstance(a, bool) or isinstance(b, bool):
            continue
        tighter = k in MIN_LIKE
        if a is None:
            ch.append(Change(path, f"{k}-added", True, False))
        elif b is None:
            ch.append(Change(path, f"{k}-removed", False, True))
        else:
            up = b > a
            ch.append(Change(path, f"{k}-changed", up if tighter else not up, (not up) if tighter else up))
    for k in ("pattern", "format", "multipleOf"):
        a, b = old.get(k), new.get(k)
        if a != b:
            ch.append(Change(path, f"{k}", b is not None, a is not None))
    if old.get("uniqueItems", False) != new.get("uniqueItems", False):
        ch.append(Change(path, "uniqueItems", bool(new.get("uniqueItems")), bool(old.get("uniqueItems"))))
    o_req, n_req = set(old.get("required", [])), set(new.get("required", []))
    for p in sorted(n_req - o_req):
        ch.append(Change(f"{path}/{p}", "required-added", True, False))
    for p in sorted(o_req - n_req):
        ch.append(Change(f"{path}/{p}", "required-removed", False, True))
    o_ap, n_ap = old.get("additionalProperties", True), new.get("additionalProperties", True)
    o_closed, n_closed = o_ap is False, n_ap is False
    if o_closed != n_closed:
        ch.append(Change(path, "additionalProperties", n_closed, o_closed))
    elif isinstance(o_ap, dict) and isinstance(n_ap, dict):
        ch += diff_schemas(o_ap, n_ap, path + "/*")
    elif isinstance(o_ap, dict) != isinstance(n_ap, dict):
        ch.append(Change(path, "additionalProperties-schema", isinstance(n_ap, dict), isinstance(o_ap, dict)))
    op, np_ = old.get("properties", {}), new.get("properties", {})
    for p in sorted(set(op) - set(np_)):
        ch.append(Change(f"{path}/{p}", "property-removed", o_closed or n_closed, p in o_req))
    for p in sorted(set(np_) - set(op)):
        ch.append(Change(f"{path}/{p}", "property-added", False, o_closed))
    for p in sorted(set(op) & set(np_)):
        ch += diff_schemas(op[p], np_[p], f"{path}/{p}")
    if "items" in old or "items" in new:
        if isinstance(old.get("items"), dict) and isinstance(new.get("items"), dict):
            ch += diff_schemas(old["items"], new["items"], path + "/[]")
        elif old.get("items") != new.get("items"):
            ch.append(Change(path, "items", True, True))
    for comp in ("oneOf", "anyOf"):
        if comp in old or comp in new:
            ob = {_dump(b) for b in old.get(comp, [])}
            nb = {_dump(b) for b in new.get(comp, [])}
            if comp not in old:
                base_dump = _dump({k: v for k, v in old.items() if k not in ANNOTATIONS})
                contained = any(_dump({k: v for k, v in json.loads(b).items() if k not in ANNOTATIONS}) == base_dump for b in nb)
                ch.append(Change(path, f"{comp}-introduced", not contained, contained))
            elif comp not in new:
                ch.append(Change(path, f"{comp}-removed", True, True))
            elif ob != nb:
                if len(old[comp]) == len(new[comp]):
                    for i, (x, y) in enumerate(zip(old[comp], new[comp])):
                        ch += diff_schemas(x, y, f"{path}/{comp}[{i}]")
                else:
                    ch.append(Change(path, f"{comp}-branches", bool(ob - nb), bool(nb - ob)))
    for k in sorted((set(old) | set(new)) - KNOWN - ANNOTATIONS):
        if old.get(k) != new.get(k):
            ch.append(Change(path, f"other:{k}", k in new, k in old))
    return ch


def classify(old: Model, new: Model) -> dict[str, Any]:
    a = normalize(old.doc, old.root_schema())
    b = normalize(new.doc, new.root_schema())
    changes = diff_schemas(a, b)
    real = [c for c in changes if not c.annotation]
    return {
        "backward_breaking": any(c.backward for c in real),
        "forward_breaking": any(c.forward for c in real),
        "n_changes": len(real),
        "n_annotation_changes": len(changes) - len(real),
        "kinds": sorted({c.kind for c in real}),
    }


def ui_signature(root: Node) -> dict[tuple, tuple]:
    sig: dict[tuple, tuple] = {}

    def visit(n: Node, key: tuple) -> None:
        sig[key] = (n.kind, n.label, n.required, n.nullable, _dump(n.c), _dump(n.options), _dump(n.const), n.extras, n.oneof)
        for i, c in enumerate(n.children):
            visit(c, key + (n.kind == "choice" and f"#{i}" or c.key,))
        if n.item is not None:
            visit(n.item, key + ("*",))

    visit(root, ())
    return sig


def ui_edit_count(old: Node, new: Node) -> int:
    """Number of controls added, removed or changed between two form models."""
    a, b = ui_signature(old), ui_signature(new)
    changed = sum(1 for k in set(a) & set(b) if a[k] != b[k])
    return changed + len(set(a) ^ set(b))


def schema_resolves(model: Model) -> bool:
    try:
        deref(model.doc, model.root_schema())
    except Unresolvable:
        return False
    return True
