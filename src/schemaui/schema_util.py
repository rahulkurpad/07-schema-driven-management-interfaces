"""Schema helpers shared by the generator, the instance sampler and the diff tool."""

from __future__ import annotations

import json
import re
from typing import Any

from .formats import CHECKS
from .refs import Unresolvable, deref, resolve_pointer

MIN_KEYS = {"minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties"}
MAX_KEYS = {"maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties"}
ANNOTATIONS = {
    "title", "description", "default", "examples", "$comment", "deprecated", "readOnly", "writeOnly",
    "$id", "$schema", "$defs", "definitions", "contentMediaType", "contentEncoding", "x-intellij-html-description",
    "markdownDescription", "$anchor", "externalDocs", "example", "xml", "discriminator",
}
UNSUPPORTED = {
    "patternProperties", "propertyNames", "if", "then", "else", "dependentRequired", "dependentSchemas",
    "dependencies", "not", "contains", "minContains", "maxContains", "unevaluatedProperties", "unevaluatedItems",
    "minProperties", "maxProperties", "oneOf(constraint-only)", "anyOf(constraint-only)", "$dynamicRef", "$dynamicAnchor", "$recursiveRef", "contentSchema",
    "additionalItems",
}
STANDARD_KEYWORDS = {
    "type", "enum", "const", "multipleOf", "maximum", "exclusiveMaximum", "minimum", "exclusiveMinimum", "maxLength",
    "minLength", "pattern", "format", "maxItems", "minItems", "uniqueItems", "maxContains", "minContains", "maxProperties",
    "minProperties", "required", "dependentRequired", "dependencies", "dependentSchemas", "additionalItems", "contains",
    "items", "prefixItems", "additionalProperties", "properties", "patternProperties", "propertyNames", "if", "then", "else",
    "allOf", "anyOf", "oneOf", "not", "unevaluatedProperties", "unevaluatedItems", "contentSchema", "nullable",
    "$ref", "$dynamicRef", "$recursiveRef",
}


class Unmergeable(Exception):
    """Raised when two schemas cannot be merged by keyword-wise combination."""


def jeq(a: Any, b: Any) -> bool:
    """JSON equality that does not equate booleans with numbers."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def merge_schemas(doc: dict, a: Any, b: Any) -> dict:
    a = deref(doc, a)
    b = deref(doc, b)
    if a is True:
        a = {}
    if b is True:
        b = {}
    if not isinstance(a, dict) or not isinstance(b, dict):
        raise Unmergeable("boolean-false")
    out = dict(a)
    for k, v in b.items():
        if k not in out:
            out[k] = v
        elif k == "properties":
            props = dict(out[k])
            for p, sub in v.items():
                props[p] = {"allOf": [props[p], sub]} if p in props else sub
            out[k] = props
        elif k == "required":
            out[k] = list(out[k]) + [x for x in v if x not in out[k]]
        elif k in MIN_KEYS and isinstance(v, (int, float)) and isinstance(out[k], (int, float)):
            out[k] = max(out[k], v)
        elif k in MAX_KEYS and isinstance(v, (int, float)) and isinstance(out[k], (int, float)):
            out[k] = min(out[k], v)
        elif k == "enum":
            out[k] = [x for x in out[k] if any(jeq(x, y) for y in v)]
        elif k in ("title", "description", "default", "examples", "$comment", "$id", "$schema"):
            continue
        elif k == "allOf":
            out[k] = list(out[k]) + list(v)
        elif k == "items":
            out[k] = {"allOf": [out[k], v]}
        elif k == "additionalProperties":
            if out[k] is True or out[k] == {}:
                out[k] = v
            elif v is True or v == {}:
                continue
            elif not jeq(out[k], v):
                raise Unmergeable(k)
        elif jeq(out[k], v):
            continue
        else:
            raise Unmergeable(k)
    return out


def flatten_allof(doc: dict, schema: Any, depth: int = 0) -> Any:
    """Resolve $ref and merge allOf members into a single schema. Raises Unmergeable or Unresolvable."""
    schema = deref(doc, schema)
    if not isinstance(schema, dict) or "allOf" not in schema:
        return schema
    if depth > 8:
        raise Unmergeable("allOf-depth")
    rest = {k: v for k, v in schema.items() if k != "allOf"}
    merged = rest
    for part in schema["allOf"]:
        merged = merge_schemas(doc, merged, flatten_allof(doc, part, depth + 1))
    return flatten_allof(doc, merged, depth + 1) if "allOf" in merged else merged


def infer_type(s: dict) -> str | None:
    t = s.get("type")
    if isinstance(t, str):
        return t
    if any(k in s for k in ("properties", "additionalProperties", "required")):
        return "object"
    if "items" in s or "prefixItems" in s:
        return "array"
    return None


def leaf_count(doc: dict, schema: Any, depth: int = 0, refs: int = 0) -> int:
    """Number of scalar value positions reachable from a schema. Recursion is cut after 4 reference hops."""
    try:
        s = flatten_allof(doc, schema)
    except (Unresolvable, Unmergeable):
        return 1
    if not isinstance(s, dict) or depth > 12:
        return 1
    if isinstance(schema, dict) and "$ref" in schema:
        refs += 1
        if refs > 4:
            return 1
    for comp in ("oneOf", "anyOf"):
        if comp in s:
            return max(1, sum(leaf_count(doc, b, depth + 1, refs) for b in s[comp]))
    t = infer_type(s)
    if t == "object":
        props = s.get("properties", {})
        n = sum(leaf_count(doc, p, depth + 1, refs) for p in props.values())
        ap = s.get("additionalProperties")
        if isinstance(ap, dict):
            n += leaf_count(doc, ap, depth + 1, refs)
        return max(n, 1)
    if t == "array":
        items = s.get("items")
        if isinstance(items, dict):
            return max(1, leaf_count(doc, items, depth + 1, refs))
        return 1
    return 1


def humanize(key: str) -> str:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key.replace("_", " ").replace("-", " ")).strip()
    return spaced[:1].upper() + spaced[1:] if spaced else key


CONSTRAINT_KEYWORDS = STANDARD_KEYWORDS - {"properties", "items", "allOf", "$ref", "$dynamicRef", "$recursiveRef", "prefixItems", "nullable"}


def keyword_inventory(model: Any) -> dict[str, int]:
    """Count validation keywords on every distinct subschema reachable from the model entry, each subschema once.

    References are followed. Container keywords (properties, items, allOf, prefixItems) are not counted. A format the
    reference checker does not know, and a false uniqueItems or boolean exclusive bound, cannot be violated and are skipped.
    """
    doc = model.doc
    seen: set[int] = set()
    out: dict[str, int] = {}

    def visit(s: Any) -> None:
        if isinstance(s, list):
            for x in s:
                visit(x)
            return
        if not isinstance(s, dict) or id(s) in seen:
            return
        seen.add(id(s))
        if "$ref" in s:
            try:
                visit(resolve_pointer(doc, s["$ref"]))
            except Unresolvable:
                pass
        for k, v in s.items():
            if k not in CONSTRAINT_KEYWORDS:
                continue
            if k == "format" and v not in CHECKS:
                continue
            if k == "uniqueItems" and v is False:
                continue
            if k.startswith("exclusive") and isinstance(v, bool):
                continue
            out[k] = out.get(k, 0) + 1
        for k in ("properties", "patternProperties", "dependentSchemas", "$defs", "definitions"):
            if isinstance(s.get(k), dict) and k in ("properties", "patternProperties", "dependentSchemas"):
                for sub in s[k].values():
                    visit(sub)
        for k in ("items", "additionalProperties", "not", "if", "then", "else", "contains", "propertyNames", "prefixItems",
                  "oneOf", "anyOf", "allOf", "additionalItems"):
            visit(s.get(k))

    visit(model.root_schema())
    return out
