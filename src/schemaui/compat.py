"""Second compatibility classifier and a targeted witness search, next to the rule-based classifier of diff.py.

classify_v2 keeps the rules of diff.classify and changes two of them:

* a keyword that no JSON Schema draft (04 to 2020-12) or OpenAPI defines as a validation keyword (x-* extensions,
  enumDescriptions, tombi and taplo hints, identifiers such as id) does not constrain any instance, so a change to it
  is an annotation, not an unknown change; validators ignore unknown keywords;
* references inside patternProperties subschemas are inlined like those under properties (normalize_v2);
* patternProperties is compared entry by entry instead of being an unknown keyword: a shared pattern recurses into its
  subschema; an added pattern can break old data (unless its subschema accepts anything) and admits new keys that a
  closed old object rejected; a removed pattern is the mirror image.

witnesses() looks for a concrete record that shows a predicted break. For each change the classifier marks as
breaking in a direction, it takes the records valid under the source version, and at every position the change's path
reaches it removes a newly required property, adds a property a closed object no longer allows, or splices in values
drawn from the source version's subschema at that path (seeded sampler). A candidate is a witness when the reference
validator accepts it under the source version and rejects it under the target version. A witness is a proof of a
break; finding none proves nothing.
"""

from __future__ import annotations

import copy
import json
import random
from dataclasses import replace
from typing import Any

from .diff import Change, diff_schemas, normalize
from .instances import GenFail, Sampler
from .refs import Model
from .profiles import verdict

VALIDATION_KEYWORDS = {
    "type", "enum", "const", "multipleOf", "maximum", "exclusiveMaximum", "minimum", "exclusiveMinimum", "maxLength",
    "minLength", "pattern", "maxItems", "minItems", "uniqueItems", "maxContains", "minContains", "contains", "items",
    "additionalItems", "prefixItems", "unevaluatedItems", "maxProperties", "minProperties", "required", "dependentRequired",
    "dependencies", "properties", "patternProperties", "additionalProperties", "unevaluatedProperties", "propertyNames",
    "dependentSchemas", "allOf", "anyOf", "oneOf", "not", "if", "then", "else", "format", "$ref", "$dynamicRef",
    "$recursiveRef", "nullable", "contentSchema",
}


def _is_annotation_kind(kind: str) -> bool:
    return kind.startswith("other:") and kind[6:] not in VALIDATION_KEYWORDS and not kind[6:].startswith("$")


def _pattern_changes(old: dict, new: dict, path: str) -> list[Change]:
    op, np_ = old.get("patternProperties") or {}, new.get("patternProperties") or {}
    o_closed = old.get("additionalProperties", True) is False
    n_closed = new.get("additionalProperties", True) is False
    out: list[Change] = []
    for p in sorted(set(op) & set(np_)):
        out += diff_v2(op[p], np_[p], f"{path}/~{p}")
    for p in sorted(set(np_) - set(op)):
        out.append(Change(f"{path}/~{p}", "patternProperties-added", np_[p] not in ({}, True), o_closed))
    for p in sorted(set(op) - set(np_)):
        out.append(Change(f"{path}/~{p}", "patternProperties-removed", n_closed, op[p] not in ({}, True)))
    return out


def diff_v2(old: Any, new: Any, path: str = "") -> list[Change]:
    """diff_schemas with non-validation keywords as annotations and patternProperties compared entry by entry."""
    out: list[Change] = []
    for c in diff_schemas(old, new, path):
        if c.kind == "other:patternProperties" and isinstance(old, dict) and isinstance(new, dict):
            continue
        if _is_annotation_kind(c.kind):
            out.append(replace(c, backward=False, forward=False, annotation=True))
        else:
            out.append(c)
    if isinstance(old, dict) and isinstance(new, dict):
        # diff_schemas recurses through properties, items, additionalProperties and composition branches; reach the
        # patternProperties of those nested objects too.
        out += _nested_patterns(old, new, path)
    return out


def _nested_patterns(old: dict, new: dict, path: str) -> list[Change]:
    out: list[Change] = []
    if (old.get("patternProperties") or new.get("patternProperties")) and old.get("patternProperties") != new.get("patternProperties"):
        out += _pattern_changes(old, new, path)
    for p in sorted(set(old.get("properties", {})) & set(new.get("properties", {}))):
        a, b = old["properties"][p], new["properties"][p]
        if isinstance(a, dict) and isinstance(b, dict) and a != b:
            out += _nested_patterns(a, b, f"{path}/{p}")
    for k, seg in (("items", "/[]"), ("additionalProperties", "/*")):
        a, b = old.get(k), new.get(k)
        if isinstance(a, dict) and isinstance(b, dict) and a != b:
            out += _nested_patterns(a, b, path + seg)
    for comp in ("oneOf", "anyOf"):
        a, b = old.get(comp), new.get(comp)
        if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for i, (x, y) in enumerate(zip(a, b)):
                if isinstance(x, dict) and isinstance(y, dict) and x != y:
                    out += _nested_patterns(x, y, f"{path}/{comp}[{i}]")
    return out


def normalize_v2(doc: dict, schema: Any, refs: int = 0) -> Any:
    """diff.normalize, and also inline references inside patternProperties subschemas, which normalize keeps raw; a change
    behind a $ref under patternProperties is otherwise invisible to the differ."""
    from .refs import Unresolvable
    from .schema_util import Unmergeable, flatten_allof
    out = normalize(doc, schema, refs)
    if not isinstance(schema, dict) or not isinstance(out, dict):
        return out
    refs += 1 if "$ref" in schema else 0
    if refs > 3:
        return out
    try:
        flat = flatten_allof(doc, schema)
    except (Unresolvable, Unmergeable):
        return out
    if isinstance(flat.get("patternProperties"), dict):
        out["patternProperties"] = {p: normalize_v2(doc, sub, refs) for p, sub in flat["patternProperties"].items()}
    for k in ("properties",):
        if isinstance(flat.get(k), dict) and isinstance(out.get(k), dict):
            out[k] = {p: normalize_v2(doc, sub, refs) for p, sub in flat[k].items()}
    for k in ("items", "additionalProperties"):
        if isinstance(flat.get(k), dict):
            out[k] = normalize_v2(doc, flat[k], refs)
    for k in ("oneOf", "anyOf"):
        if isinstance(flat.get(k), list):
            out[k] = [normalize_v2(doc, b, refs) for b in flat[k]]
    return out


def classify_v2(old: Model, new: Model) -> dict[str, Any]:
    a = normalize_v2(old.doc, old.root_schema())
    b = normalize_v2(new.doc, new.root_schema())
    changes = diff_v2(a, b)
    real = [c for c in changes if not c.annotation]
    return {"backward_breaking": any(c.backward for c in real), "forward_breaking": any(c.forward for c in real),
            "n_changes": len(real), "n_annotation_changes": len(changes) - len(real), "kinds": sorted({c.kind for c in real}),
            "changes": real, "old_tree": a, "new_tree": b}


def _segments(path: str) -> list[str]:
    return path.split("/")[1:] if path else []


def _subschema(tree: Any, segs: list[str]) -> Any:
    cur = tree
    for s in segs:
        if not isinstance(cur, dict):
            return None
        if s == "*":
            cur = cur.get("additionalProperties")
        elif s == "[]":
            cur = cur.get("items")
        elif s.startswith("~"):
            cur = (cur.get("patternProperties") or {}).get(s[1:])
        elif s.startswith(("oneOf[", "anyOf[")):
            comp, idx = s[:5], int(s[6:-1])
            br = cur.get(comp) or []
            cur = br[idx] if idx < len(br) else None
        else:
            cur = (cur.get("properties") or {}).get(s)
    return cur


def _positions(inst: Any, segs: list[str]):
    """(container, key) pairs of an instance that a change path reaches; the empty path yields (None, None)."""
    if not segs:
        yield None, None
        return
    frontier = [inst]
    for j, s in enumerate(segs):
        last = j == len(segs) - 1
        nxt = []
        for node in frontier:
            if s.startswith(("oneOf[", "anyOf[")):
                if last:
                    yield None, None
                nxt.append(node)
                continue
            if s == "[]" and isinstance(node, list):
                pairs = [(node, i) for i in range(len(node))]
            elif s == "*" and isinstance(node, dict):
                pairs = [(node, k) for k in node]
            elif s.startswith("~") and isinstance(node, dict):
                from .profiles import ecma
                rx = ecma(s[1:])
                pairs = [(node, k) for k in node if rx is not None and rx.find(k) is not None]
            elif isinstance(node, dict):
                pairs = [(node, s)] if (last or s in node) else []
            else:
                pairs = []
            for c, k in pairs:
                if last:
                    yield c, k
                elif k in (c if isinstance(c, dict) else range(len(c))):
                    nxt.append(c[k])
        frontier = nxt


def _candidates(change: Change, src_tree: Any, base: list, rng: random.Random, sampler: Sampler, per_change: int):
    segs = _segments(change.path)
    kind = change.kind
    for inst in base:
        if kind == "required-added":
            for c, k in _positions(inst, segs):
                if isinstance(c, dict) and k in c:
                    x = copy.deepcopy(inst)
                    for cc, kk in _positions(x, segs):
                        if isinstance(cc, dict) and kk in cc:
                            del cc[kk]
                            break
                    yield x
                    break
            continue
        sub = _subschema(src_tree, segs)
        if kind in ("additionalProperties", "property-removed", "patternProperties-removed") or sub is None:
            parent = segs[:-1] if kind != "additionalProperties" else segs
            for c, k in (_positions(inst, parent) if parent else [(None, None)]):
                tgt = inst if c is None else (c.get(k) if isinstance(c, dict) else c[k] if isinstance(c, list) and isinstance(k, int) and k < len(c) else None)
                if isinstance(tgt, dict):
                    x = copy.deepcopy(inst)
                    key = segs[-1] if kind == "property-removed" else "zz-extra-1"
                    if kind == "patternProperties-removed":
                        continue
                    for cc, kk in (_positions(x, parent) if parent else [(None, None)]):
                        t2 = x if cc is None else (cc.get(kk) if isinstance(cc, dict) else None)
                        if isinstance(t2, dict):
                            t2[key] = 1 if sub is None else _draw(sampler, sub, 1)
                            break
                    yield x
                    break
            if sub is None:
                continue
        for _ in range(per_change):
            v = _draw(sampler, sub, 0)
            if v is _NONE:
                continue
            x = copy.deepcopy(inst)
            hit = False
            for c, k in list(_positions(x, segs)):
                if c is None:
                    x, hit = copy.deepcopy(v), True
                    break
                if isinstance(c, dict) or (isinstance(c, list) and isinstance(k, int)):
                    c[k] = copy.deepcopy(v)
                    hit = True
            if hit:
                yield x


_NONE = object()


def _draw(sampler: Sampler, sub: Any, fallback: Any) -> Any:
    try:
        return sampler._gen(sub, 0, 0)
    except (GenFail, RecursionError, KeyError, TypeError, ValueError):
        return _NONE if fallback == 0 else fallback


def witnesses(old: Model, new: Model, base_old: list, base_new: list, seed: str, budget: int = 800, per_change: int = 20,
              extra: int = 60) -> dict:
    """Search both directions for a record that the reference accepts under the source version and rejects under the
    target version: first targeted candidates for the changes classify_v2 marks as breaking in that direction (from
    up to 10 source records), then up to `extra` further source-valid records drawn with a seed of their own (not the
    seeds of the 20-record check). Returns {direction: {found, how, checked, kind, path, value}}."""
    from .instances import valid_instances
    res = classify_v2(old, new)
    out = {}
    for direction, src, dst, base, tree, flag in (("backward", old, new, base_old, res["old_tree"], "backward"),
                                                  ("forward", new, old, base_new, res["new_tree"], "forward")):
        rng = random.Random(f"witness:{seed}:{direction}")
        sampler = Sampler(src, rng)
        checked, found = 0, None
        for ch in [c for c in res["changes"] if getattr(c, flag)]:
            for cand in _candidates(ch, tree, base[:10], rng, sampler, per_change):
                checked += 1
                if verdict("six", src, cand) == 1 and verdict("six", dst, cand) == 0:
                    found = {"how": "targeted", "kind": ch.kind, "path": ch.path, "value": json.dumps(cand, sort_keys=True)[:200]}
                    break
                if checked >= budget:
                    break
            if found or checked >= budget:
                break
        if found is None and extra:
            pool, _ = valid_instances(src, extra, f"witness-pool:{seed}:{direction}")
            for cand in pool:
                checked += 1
                if verdict("six", dst, cand) == 0:
                    found = {"how": "extended sample", "kind": "", "path": "", "value": json.dumps(cand, sort_keys=True)[:200]}
                    break
        out[direction] = {"found": int(found is not None), "checked": checked,
                          **(found or {"how": "", "kind": "", "path": "", "value": ""})}
    return out
