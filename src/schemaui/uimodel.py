"""Headless generator: compile a schema into a form model, and the form's fill, assemble and check functions.

The generator is parameterised by a feature level. The five levels form an ablation ladder over one code path:

  text    every root property is a text box, no type or constraint handling (a plain CRUD scaffold)
  typed   references, types, enums, nesting and required; no keyword constraints, no composition
  constrained  typed plus length, range, pattern, format, item-count and uniqueness constraints
  composed  constrained plus allOf, oneOf/anyOf, type unions, const and map-valued additionalProperties
  full    composed plus preservation of properties the form does not know
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

from .formats import CHECKS, format_ok
from .refs import Model, Unresolvable, deref
from .schema_util import (
    ANNOTATIONS,
    STANDARD_KEYWORDS,
    UNSUPPORTED,
    Unmergeable,
    flatten_allof,
    humanize,
    infer_type,
    jeq,
    leaf_count,
    merge_schemas,
)

MISSING = object()

LEVELS: dict[str, dict[str, bool]] = {
    "text": dict(refs=False, typed=False, constraints=False, composition=False, preserve=False),
    "typed": dict(refs=True, typed=True, constraints=False, composition=False, preserve=False),
    "constrained": dict(refs=True, typed=True, constraints=True, composition=False, preserve=False),
    "composed": dict(refs=True, typed=True, constraints=True, composition=True, preserve=False),
    "full": dict(refs=True, typed=True, constraints=True, composition=True, preserve=True),
}
LEVEL_ORDER = ["text", "typed", "constrained", "composed", "full"]

STRING_C = ("minLength", "maxLength", "pattern", "format")
NUMBER_C = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf")
ARRAY_C = ("minItems", "maxItems", "uniqueItems")
SCALAR_KINDS = {"text", "string", "number", "integer", "boolean", "enum", "const", "null"}
REF_CAP = 4
NODE_CAP = 4000
LEAF_CAP = 200


@dataclass
class Node:
    kind: str
    key: str = ""
    path: tuple = ()
    label: str = ""
    label_src: str = "key"
    help: str = ""
    required: bool = False
    nullable: bool = False
    c: dict = field(default_factory=dict)
    options: list | None = None
    const: Any = None
    children: list = field(default_factory=list)
    item: "Node | None" = None
    extras: str = "drop"
    oneof: bool = False
    reason: str = ""
    leaves: int = 0

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()
        if self.item is not None:
            yield from self.item.walk()


class Compiler:
    def __init__(self, model: Model, level: str):
        self.model = model
        self.doc = model.doc
        self.level = level
        self.f = LEVELS[level]
        self.count = 0
        self.kw_present: dict[str, int] = {}
        self.kw_enforced: dict[str, int] = {}
        self.kw_extension: dict[str, int] = {}

    def compile(self) -> Node:
        root_schema = self.model.root_schema()
        if not self.f["typed"]:
            return self._text_root(root_schema)
        root = self._build(root_schema, "", (), False, 0)
        root.label = str(root_schema.get("title", self.model.name)) if isinstance(root_schema, dict) else self.model.name
        root.label_src = "title" if isinstance(root_schema, dict) and "title" in root_schema else "key"
        return root

    def _text_root(self, root_schema: Any) -> Node:
        try:
            s = deref(self.doc, root_schema)
        except Unresolvable:
            s = {}
        if not isinstance(s, dict) or infer_type(s) != "object" or "properties" not in s:
            return self._raw("", (), False, "root-not-object", root_schema)
        node = Node("object", "", (), label=self.model.name, extras="drop")
        req = set(s.get("required", []))
        for key, sub in s["properties"].items():
            self.count += 1
            title = sub.get("title") if isinstance(sub, dict) else None
            node.children.append(
                Node("text", key, (key,), label=title or humanize(key), label_src="title" if title else "key", required=key in req)
            )
        return node

    def _raw(self, key: str, path: tuple, required: bool, reason: str, schema: Any) -> Node:
        try:
            leaves = min(leaf_count(self.doc, schema), LEAF_CAP)
        except RecursionError:
            leaves = 1
        title = schema.get("title") if isinstance(schema, dict) else None
        return Node("raw", key, path, label=title or humanize(key) or "Value", label_src="title" if title else "key",
                    required=required, reason=reason, leaves=leaves)

    def _count_keywords(self, s: dict) -> None:
        for k in s:
            if k in ANNOTATIONS or k in ("type", "properties", "required", "items", "enum", "const", "$ref", "oneOf",
                                           "anyOf", "allOf", "additionalProperties", "nullable", "prefixItems"):
                continue
            if k.startswith(("x-", "$")) or (k == "format" and s[k] not in CHECKS):
                continue
            if k not in STANDARD_KEYWORDS:
                self.kw_extension[k] = self.kw_extension.get(k, 0) + 1
                continue
            if isinstance(s[k], bool) and k.startswith("exclusive"):
                continue
            if k == "uniqueItems" and s[k] is False:
                continue
            self.kw_present[k] = self.kw_present.get(k, 0) + 1

    def _enforced(self, n: "Node") -> None:
        for k in n.c:
            self.kw_enforced[k] = self.kw_enforced.get(k, 0) + 1

    def _build(self, schema: Any, key: str, path: tuple, required: bool, refs: int) -> Node:
        self.count += 1
        if self.count > NODE_CAP:
            return self._raw(key, path, required, "too-large", schema)
        if schema is True or schema == {}:
            return self._raw(key, path, required, "any", schema)
        if schema is False or not isinstance(schema, dict):
            return self._raw(key, path, required, "never", schema)
        if "$ref" in schema:
            refs += 1
            if refs > REF_CAP:
                return self._raw(key, path, required, "recursive", schema)
        try:
            s = deref(self.doc, schema)
        except Unresolvable:
            return self._raw(key, path, required, "unresolved-ref", schema)
        if not isinstance(s, dict):
            return self._raw(key, path, required, "any", schema)
        if "allOf" in s or "oneOf" in s or "anyOf" in s:
            if not self.f["composition"]:
                return self._raw(key, path, required, "composition", s)
        if "allOf" in s:
            try:
                s = flatten_allof(self.doc, s)
            except (Unresolvable, Unmergeable):
                return self._raw(key, path, required, "allOf-conflict", s)
        for comp in ("oneOf", "anyOf"):
            if comp in s and isinstance(s[comp], list) and all(self._constraint_only(b) for b in s[comp]):
                self.kw_present[f"{comp}(constraint-only)"] = self.kw_present.get(f"{comp}(constraint-only)", 0) + 1
                s = {k: v for k, v in s.items() if k != comp}
        if "oneOf" in s or "anyOf" in s:
            return self._choice(s, key, path, required, refs)
        t = s.get("type")
        nullable = False
        if isinstance(t, list):
            if not self.f["composition"]:
                return self._raw(key, path, required, "type-union", s)
            non_null = [x for x in t if x != "null"]
            if len(non_null) == 1 and "null" in t:
                s = {**s, "type": non_null[0]}
                nullable = True
            else:
                branches = [{**s, "type": x} for x in t]
                return self._choice({**{k: v for k, v in s.items() if k in ANNOTATIONS}, "anyOf": branches}, key, path, required, refs)
        if s.get("nullable") is True and self.f["composition"]:
            nullable = True
        node = self._leaf_or_container(s, key, path, required, refs)
        node.nullable = nullable and node.kind != "raw"
        title = s.get("title")
        if title:
            node.label, node.label_src = str(title), "title"
        desc = s.get("description")
        if isinstance(desc, str):
            node.help = desc[:240]
        return node

    def _constraint_only(self, branch: Any) -> bool:
        try:
            b = deref(self.doc, branch)
        except Unresolvable:
            return False
        if not isinstance(b, dict):
            return False
        if b.get("type", "object") != "object":
            return False
        return not any(k in b for k in ("properties", "items", "enum", "const", "oneOf", "anyOf", "allOf", "$ref", "additionalProperties"))

    def _base(self, kind: str, s: dict, key: str, path: tuple, required: bool) -> Node:
        title = s.get("title")
        return Node(kind, key, path, label=str(title) if title else humanize(key) or "Value",
                    label_src="title" if title else "key", required=required)

    def _leaf_or_container(self, s: dict, key: str, path: tuple, required: bool, refs: int) -> Node:
        self._count_keywords(s)
        if "const" in s and self.f["composition"]:
            n = self._base("const", s, key, path, required)
            n.const = s["const"]
            return n
        if "enum" in s and isinstance(s["enum"], list) and s["enum"]:
            n = self._base("enum", s, key, path, required)
            n.options = list(s["enum"])
            return n
        t = infer_type(s)
        if t in ("string", "number", "integer", "boolean", "null"):
            n = self._base(t, s, key, path, required)
            if self.f["constraints"]:
                keys = STRING_C if t == "string" else NUMBER_C if t in ("number", "integer") else ()
                for k in keys:
                    if k in s and not (k == "format" and s[k] not in CHECKS) and not isinstance(s[k], bool):
                        n.c[k] = s[k]
                self._enforced(n)
            return n
        if t == "object":
            return self._object(s, key, path, required, refs)
        if t == "array":
            return self._array(s, key, path, required, refs)
        return self._raw(key, path, required, "untyped", s)

    def _object(self, s: dict, key: str, path: tuple, required: bool, refs: int) -> Node:
        props = s.get("properties", {})
        ap = s.get("additionalProperties", True)
        req = list(s.get("required", []))
        if not props:
            if isinstance(ap, dict) and self.f["composition"]:
                n = self._base("map", s, key, path, required)
                n.item = self._build(ap, "value", path + ("*",), False, refs)
                return n
            return self._raw(key, path, required, "opaque-object", s)
        n = self._base("object", s, key, path, required)
        for k, sub in props.items():
            n.children.append(self._build(sub, k, path + (k,), k in req, refs))
        for k in req:
            if k not in props:
                n.children.append(self._raw(k, path + (k,), True, "undeclared-required", True))
        if ap is False and self.f["constraints"]:
            n.extras = "forbid-keep" if self.f["preserve"] else "forbid"
        elif self.f["preserve"] and ap is not False:
            n.extras = "preserve"
        return n

    def _array(self, s: dict, key: str, path: tuple, required: bool, refs: int) -> Node:
        items = s.get("items")
        if "prefixItems" in s or isinstance(items, list):
            return self._raw(key, path, required, "tuple", s)
        if not isinstance(items, dict):
            return self._raw(key, path, required, "untyped-items", s)
        n = self._base("array", s, key, path, required)
        if self.f["constraints"]:
            for k in ARRAY_C:
                if k in s and not (k == "uniqueItems" and s[k] is False):
                    n.c[k] = s[k]
            self._enforced(n)
        n.item = self._build(items, "item", path + ("*",), False, refs)
        n.item.label = f"{n.label} item"
        n.item.label_src = "derived"
        return n

    def _choice(self, s: dict, key: str, path: tuple, required: bool, refs: int) -> Node:
        comp = "oneOf" if "oneOf" in s else "anyOf"
        base = {k: v for k, v in s.items() if k not in ("oneOf", "anyOf")}
        has_body = any(k not in ANNOTATIONS for k in base)
        n = self._base("choice", s, key, path, required)
        n.oneof = comp == "oneOf"
        for i, br in enumerate(s[comp]):
            try:
                merged = merge_schemas(self.doc, base, br) if has_body else deref(self.doc, br)
            except (Unresolvable, Unmergeable):
                return self._raw(key, path, required, "branch-conflict", s)
            child = self._build(merged, key, path, False, refs)
            if child.kind == "raw":
                return self._raw(key, path, required, "branch-unsupported", s)
            if not (isinstance(br, dict) and br.get("title")):
                child.label = f"Option {i + 1}: {child.kind}"
                child.label_src = "derived"
            n.children.append(child)
        return n


def compile_ui(model: Model, level: str) -> tuple[Node, Compiler]:
    comp = Compiler(model, level)
    return comp.compile(), comp


def ui_stats(root: Node, comp: Compiler) -> dict[str, Any]:
    nodes = list(root.walk())
    covered = sum(1 for n in nodes if n.kind in SCALAR_KINDS)
    raws = [n for n in nodes if n.kind == "raw"]
    raw = len(raws)
    uncovered = sum(n.leaves for n in raws)
    reasons: dict[str, int] = {}
    for n in raws:
        reasons[n.reason] = reasons.get(n.reason, 0) + 1
    present = sum(comp.kw_present.values())
    enforced = sum(comp.kw_enforced.values())
    unsupported = sum(v for k, v in comp.kw_present.items() if k in UNSUPPORTED)
    return {
        "nodes": len(nodes), "controls": covered, "raw_nodes": raw, "uncovered_leaves": uncovered,
        "leaf_coverage": covered / max(1, covered + uncovered), "raw_reasons": reasons,
        "kw_present": present, "kw_enforced": enforced, "kw_unsupported": unsupported,
        "kw_other": present - enforced - unsupported, "kw_extension": sum(comp.kw_extension.values()),
    }


def to_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value)


def empty_state(node: Node) -> Any:
    if node.kind == "object":
        return {"f": {}, "u": {}}
    if node.kind in ("array", "map"):
        return []
    if node.kind == "choice":
        return {"b": 0, "s": empty_state(node.children[0])}
    return ""


def fill(node: Node, value: Any) -> Any:
    """Return the form state a person would produce by entering value. MISSING yields no state (None)."""
    if value is MISSING:
        return None
    if node.nullable:
        if value is None:
            return {"null": True, "s": empty_state(Node(node.kind))}
        return {"null": False, "s": _fill(node, value)}
    return _fill(node, value)


def _fill(node: Node, value: Any) -> Any:
    k = node.kind
    if k in ("text", "string", "number", "integer", "boolean"):
        return to_text(value)
    if k == "raw":
        return json.dumps(value)
    if k == "enum":
        for i, o in enumerate(node.options or []):
            if jeq(o, value):
                return str(i)
        return ""
    if k == "const":
        return "const"
    if k == "null":
        return "null" if value is None else to_text(value)
    if k == "object":
        if not isinstance(value, dict):
            return {"f": {}, "u": {}}
        known = {c.key: c for c in node.children}
        f = {key: fill(known[key], v) for key, v in value.items() if key in known}
        u = {key: v for key, v in value.items() if key not in known}
        return {"f": f, "u": u}
    if k == "array":
        if not isinstance(value, list):
            return []
        return [fill(node.item, v) for v in value]
    if k == "map":
        if not isinstance(value, dict):
            return []
        return [[key, fill(node.item, v)] for key, v in value.items()]
    if k == "choice":
        best = None
        for i, b in enumerate(node.children):
            errs: list = []
            check(b, value, (), errs)
            if not errs:
                best = i
                break
        if best is None:
            best = _closest_branch(node, value)
        return {"b": best, "s": fill(node.children[best], value)}
    raise ValueError(k)


def _closest_branch(node: Node, value: Any) -> int:
    want = {str: "string", bool: "boolean", int: "integer", float: "number", dict: "object", list: "array", type(None): "null"}[type(value)]
    for i, b in enumerate(node.children):
        if b.kind == want or (want == "integer" and b.kind == "number") or (want == "number" and b.kind == "integer"):
            return i
    return 0


_INT = re.compile(r"-?\d+")


def assemble(node: Node, state: Any, errs: list, path: tuple = ()) -> Any:
    if state is None:
        return MISSING
    if node.nullable:
        if state.get("null"):
            return None
        state = state["s"]
    k = node.kind
    if k in ("text", "string"):
        return MISSING if state == "" else state
    if k in ("number", "integer"):
        if state == "":
            return MISSING
        txt = state.strip()
        try:
            if _INT.fullmatch(txt):
                return int(txt)
            val = float(txt)
        except ValueError:
            errs.append((path, "parse"))
            return MISSING
        if not math.isfinite(val):
            errs.append((path, "parse"))
            return MISSING
        if k == "integer" and val.is_integer():
            return int(val)
        return val
    if k == "boolean":
        if state == "":
            return MISSING
        if state in ("true", "false"):
            return state == "true"
        errs.append((path, "parse"))
        return MISSING
    if k == "enum":
        return MISSING if state == "" else node.options[int(state)]
    if k == "const":
        return MISSING if state == "" else node.const
    if k == "null":
        if state == "":
            return MISSING
        if state == "null":
            return None
        errs.append((path, "parse"))
        return MISSING
    if k == "raw":
        if state == "":
            return MISSING
        try:
            return json.loads(state)
        except json.JSONDecodeError:
            errs.append((path, "parse"))
            return MISSING
    if k == "object":
        out: dict = {}
        for c in node.children:
            v = assemble(c, state["f"].get(c.key), errs, path + (c.key,))
            if v is not MISSING:
                out[c.key] = v
        if node.extras in ("preserve", "forbid-keep"):
            for key, v in state["u"].items():
                out[key] = v
        return out
    if k == "array":
        out_l = []
        for i, st in enumerate(state):
            v = assemble(node.item, st, errs, path + (i,))
            if v is not MISSING:
                out_l.append(v)
        return out_l
    if k == "map":
        out_m: dict = {}
        for key, st in state:
            if key == "":
                errs.append((path, "key"))
                continue
            v = assemble(node.item, st, errs, path + (key,))
            if v is not MISSING:
                out_m[key] = v
        return out_m
    if k == "choice":
        return assemble(node.children[state["b"]], state["s"], errs, path)
    raise ValueError(k)


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check(node: Node, value: Any, path: tuple, errs: list) -> None:
    """Validate a JSON value against the constraints the form enforces."""
    k = node.kind
    if value is None and node.nullable:
        return
    c = node.c
    if k == "raw":
        return
    if k == "text":
        if not isinstance(value, str):
            errs.append((path, "type"))
        return
    if k == "string":
        if not isinstance(value, str):
            errs.append((path, "type"))
            return
        if "minLength" in c and len(value) < c["minLength"]:
            errs.append((path, "minLength"))
        if "maxLength" in c and len(value) > c["maxLength"]:
            errs.append((path, "maxLength"))
        if "pattern" in c and not re.search(c["pattern"], value):
            errs.append((path, "pattern"))
        if "format" in c and not format_ok(c["format"], value):
            errs.append((path, "format"))
        return
    if k in ("number", "integer"):
        if not _is_number(value) or (k == "integer" and not float(value).is_integer()):
            errs.append((path, "type"))
            return
        if "minimum" in c and value < c["minimum"]:
            errs.append((path, "minimum"))
        if "maximum" in c and value > c["maximum"]:
            errs.append((path, "maximum"))
        if "exclusiveMinimum" in c and value <= c["exclusiveMinimum"]:
            errs.append((path, "exclusiveMinimum"))
        if "exclusiveMaximum" in c and value >= c["exclusiveMaximum"]:
            errs.append((path, "exclusiveMaximum"))
        if "multipleOf" in c and c["multipleOf"]:
            q = value / c["multipleOf"]
            if abs(q - round(q)) > 1e-9:
                errs.append((path, "multipleOf"))
        return
    if k == "boolean":
        if not isinstance(value, bool):
            errs.append((path, "type"))
        return
    if k == "enum":
        if not any(jeq(o, value) for o in node.options):
            errs.append((path, "enum"))
        return
    if k == "const":
        if not jeq(node.const, value):
            errs.append((path, "const"))
        return
    if k == "null":
        if value is not None:
            errs.append((path, "type"))
        return
    if k == "object":
        if not isinstance(value, dict):
            errs.append((path, "type"))
            return
        known = set()
        for ch in node.children:
            known.add(ch.key)
            if ch.key in value:
                check(ch, value[ch.key], path + (ch.key,), errs)
            elif ch.required:
                errs.append((path + (ch.key,), "required"))
        if node.extras in ("forbid", "forbid-keep"):
            for key in value:
                if key not in known:
                    errs.append((path + (key,), "additionalProperties"))
        return
    if k == "array":
        if not isinstance(value, list):
            errs.append((path, "type"))
            return
        if "minItems" in c and len(value) < c["minItems"]:
            errs.append((path, "minItems"))
        if "maxItems" in c and len(value) > c["maxItems"]:
            errs.append((path, "maxItems"))
        if c.get("uniqueItems"):
            seen = [json.dumps(v, sort_keys=True) for v in value]
            if len(set(seen)) != len(seen):
                errs.append((path, "uniqueItems"))
        for i, v in enumerate(value):
            check(node.item, v, path + (i,), errs)
        return
    if k == "map":
        if not isinstance(value, dict):
            errs.append((path, "type"))
            return
        for key, v in value.items():
            check(node.item, v, path + (key,), errs)
        return
    if k == "choice":
        hits = 0
        for b in node.children:
            sub: list = []
            check(b, value, path, sub)
            hits += not sub
        if hits == 0 or (node.oneof and hits != 1):
            errs.append((path, "oneOf" if node.oneof else "anyOf"))
        return
    raise ValueError(k)


def submit(root: Node, instance: Any) -> tuple[Any, list]:
    """Enter instance into the form, submit it, and return (submitted value or MISSING, errors)."""
    state = fill(root, instance)
    if state is None:
        state = empty_state(root)
    errs: list = []
    value = assemble(root, state, errs, ())
    if value is not MISSING:
        check(root, value, (), errs)
    else:
        errs.append(((), "required"))
    return value, errs
