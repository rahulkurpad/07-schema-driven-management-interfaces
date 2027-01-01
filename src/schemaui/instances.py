"""Seeded sampling of valid instances from a schema, and single-fault mutation to invalid instances.

Every instance kept by this module has been checked against the reference validator: sampled instances
must validate, mutants must be rejected. The reference validator is the only oracle.
"""

from __future__ import annotations

import copy
import random
import re
from dataclasses import dataclass, field
from typing import Any

import referencing.exceptions
from jsonschema.exceptions import best_match

from .formats import reference_format_checker
from .refs import Model, Unresolvable, registry_for, validator_for_model
from .regexgen import generate as regex_generate
from .schema_util import Unmergeable, flatten_allof, infer_type, merge_schemas

WORDS = ["alpha", "bravo", "delta", "ember", "falcon", "granite", "harbor", "indigo", "juniper", "kepler",
         "lumen", "meadow", "nimbus", "onyx", "prairie", "quartz", "ridge", "summit", "tundra", "vertex"]
POOL = WORDS + ["A1", "x_y", "v1.0.0", "2024-01-01", "a-b", "https://example.org/a", "/path/to", "ABC", "a", "A",
                "Alpha Beta", "node-01", "us-east", "1", "42", "abc123", "#00ff00", "main", "default", "x.y.z"]


class GenFail(Exception):
    """Raised when the sampler cannot produce a value for a schema."""


def _hostname(r: random.Random) -> str:
    return r.choice(WORDS) + "-" + str(r.randint(1, 99))


KNOWN_PATTERNS = {
    r"^[a-z][a-z0-9-]{2,30}$": _hostname,
    r"^#[0-9a-fA-F]{6}$": lambda r: "#%06x" % r.randint(0, 0xFFFFFF),
    r"^\d+\.\d+\.\d+$": lambda r: f"{r.randint(0, 9)}.{r.randint(0, 20)}.{r.randint(0, 99)}",
    r"^[a-z0-9-]+$": lambda r: r.choice(WORDS) + "-" + str(r.randint(0, 99)),
    r"^[A-Z]{2}$": lambda r: r.choice(["US", "DE", "IN", "JP", "BR"]),
    r"^[A-Z]{3}-\d{4}$": lambda r: r.choice(["ABC", "XYZ", "QRS"]) + "-" + "%04d" % r.randint(0, 9999),
    r"^EPSG:\d{4,5}$": lambda r: "EPSG:" + str(r.choice([4326, 3857, 32633, 27700])),
}


def _fmt_value(fmt: str, r: random.Random) -> str | None:
    if fmt == "date":
        return f"{r.randint(2015, 2026)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}"
    if fmt == "date-time":
        return f"{r.randint(2015, 2026)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}T{r.randint(0, 23):02d}:{r.randint(0, 59):02d}:{r.randint(0, 59):02d}Z"
    if fmt == "email":
        return f"user{r.randint(1, 999)}@example.com"
    if fmt == "uuid":
        h = "%032x" % r.getrandbits(128)
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"
    if fmt == "uri":
        return f"https://example.org/{r.choice(WORDS)}/{r.randint(1, 99)}"
    if fmt == "ipv4":
        return ".".join(str(r.randint(1, 254)) for _ in range(4))
    return None


@dataclass
class GenStats:
    attempts: int = 0
    kept: int = 0
    gen_fail: int = 0
    ref_error: int = 0
    invalid: int = 0
    reasons: dict = field(default_factory=dict)
    invalid_reasons: dict = field(default_factory=dict)
    optional_seen: set = field(default_factory=set)


class Sampler:
    def __init__(self, model: Model, rng: random.Random, optional_p: float = 0.7, extra_p: float = 0.25):
        self.model = model
        self.doc = model.doc
        self.r = rng
        self.optional_p = optional_p
        self.extra_p = extra_p
        self.trail: set[tuple] = set()

    def sample(self) -> Any:
        self.trail = set()
        return self._gen(self.model.root_schema(), 0, 0)

    def _gen(self, schema: Any, depth: int, refs: int, path: tuple = ()) -> Any:
        r = self.r
        if schema is True or schema == {}:
            return r.choice(["any", 1, True])
        if schema is False:
            raise GenFail("false-schema")
        if isinstance(schema, dict) and "$ref" in schema:
            refs += 1
            if refs > 5:
                raise GenFail("recursion")
        try:
            s = flatten_allof(self.doc, schema)
        except (Unresolvable, Unmergeable) as e:
            raise GenFail("unresolved:" + type(e).__name__) from e
        if not isinstance(s, dict):
            raise GenFail("non-dict")
        if depth > 14:
            raise GenFail("depth")
        for comp in ("oneOf", "anyOf"):
            if comp in s:
                base = {k: v for k, v in s.items() if k not in ("oneOf", "anyOf")}
                last: GenFail | None = None
                for _ in range(8):
                    idx = r.randrange(len(s[comp]))
                    try:
                        merged = merge_schemas(self.doc, base, s[comp][idx])
                        value = self._gen(merged, depth + 1, refs, path + (f"#{idx}",))
                    except (Unresolvable, Unmergeable) as e:
                        last = GenFail("branch-merge")
                        last.__cause__ = e
                        continue
                    except GenFail as e:
                        last = e
                        continue
                    if self._branches_ok(comp, s[comp], value):
                        return value
                    last = GenFail("branch-exclusivity")
                raise last or GenFail("branch-merge")
        if "const" in s:
            return copy.deepcopy(s["const"])
        if "enum" in s and s["enum"]:
            return copy.deepcopy(r.choice(s["enum"]))
        t = s.get("type")
        if isinstance(t, list):
            t = r.choice(t)
        if t is None:
            t = infer_type(s)
        if t is None:
            raise GenFail("untyped")
        if s.get("nullable") is True and r.random() < 0.15:
            return None
        if t == "string":
            return self._string(s)
        if t in ("integer", "number"):
            return self._number(s, t)
        if t == "boolean":
            return r.random() < 0.5
        if t == "null":
            return None
        if t == "object":
            return self._object(s, depth, refs, path)
        if t == "array":
            return self._array(s, depth, refs, path)
        raise GenFail("type:" + str(t))

    def _branch_validator(self, branch: Any):
        """Validator for one composition branch, with the document's definitions available for local references."""
        cache = self.__dict__.setdefault("_bv", {})
        hit = cache.get(id(branch))
        if hit is None:
            wrapper = {k: self.doc[k] for k in ("definitions", "$defs", "components") if k in self.doc}
            if "$schema" in self.doc:
                wrapper["$schema"] = self.doc["$schema"]
            if isinstance(branch, dict):
                wrapper.update(branch)
            v = validator_for_model(self.model).__class__(wrapper, format_checker=reference_format_checker(), registry=registry_for(self.model))
            hit = cache[id(branch)] = (branch, v)
        return hit[1]

    def _branches_ok(self, comp: str, branches: list, value: Any) -> bool:
        """Whether the value satisfies the composition: exactly one branch for oneOf, at least one for anyOf."""
        if not all(isinstance(b, dict) for b in branches):
            return True
        try:
            n = sum(1 for b in branches if self._branch_validator(b).is_valid(value))
        except referencing.exceptions.Unresolvable:
            return True
        return n == 1 if comp == "oneOf" else n >= 1

    def _string(self, s: dict) -> str:
        r = self.r
        lo, hi = s.get("minLength", 1), s.get("maxLength", 10**6)
        pat = s.get("pattern")
        if pat is not None:
            if pat in KNOWN_PATTERNS:
                return KNOWN_PATTERNS[pat](r)
            cands = [w for w in POOL if re.search(pat, w) and lo <= len(w) <= hi]
            if cands:
                return r.choice(cands)
            g = regex_generate(pat, r, lo, hi)
            if g is None:
                raise GenFail("pattern")
            return g
        fv = _fmt_value(s.get("format", ""), r)
        if fv is not None:
            return fv
        w = r.choice(WORDS) + str(r.randint(0, 99))
        while len(w) < lo:
            w += r.choice(WORDS)
        return w[: max(hi, 1)] if len(w) > hi else w

    def _number(self, s: dict, t: str) -> int | float:
        r = self.r
        lo = s.get("minimum")
        hi = s.get("maximum")
        if isinstance(s.get("exclusiveMinimum"), (int, float)) and not isinstance(s.get("exclusiveMinimum"), bool):
            lo = s["exclusiveMinimum"] + (1 if t == "integer" else 0.01)
        if isinstance(s.get("exclusiveMaximum"), (int, float)) and not isinstance(s.get("exclusiveMaximum"), bool):
            hi = s["exclusiveMaximum"] - (1 if t == "integer" else 0.01)
        if lo is None and hi is None:
            lo, hi = 0, 100
        elif lo is None:
            lo = hi - 100
        elif hi is None:
            hi = lo + 100
        if lo > hi:
            raise GenFail("empty-range")
        mult = s.get("multipleOf")
        if mult:
            k_lo, k_hi = -(-lo // mult), hi // mult
            if k_lo > k_hi:
                raise GenFail("multipleOf-range")
            v = r.randint(int(k_lo), int(k_hi)) * mult
            return int(v) if t == "integer" and float(v).is_integer() else v
        if t == "integer":
            a, b = int(-(-lo // 1)), int(hi // 1)
            if a > b:
                raise GenFail("int-range")
            return r.randint(a, b)
        return round(r.uniform(lo, hi), 2)

    def _object(self, s: dict, depth: int, refs: int, path: tuple = ()) -> dict:
        r = self.r
        props = s.get("properties", {})
        req = set(s.get("required", []))
        out: dict = {}
        for k, sub in props.items():
            if k in req or (depth < 4 and r.random() < self.optional_p):
                try:
                    out[k] = self._gen(sub, depth + 1, refs, path + (k,))
                    if k not in req:
                        self.trail.add(path + (k,))
                except GenFail:
                    if k in req:
                        raise
        for k in req:
            if k not in props:
                out[k] = "value"
        pp = s.get("patternProperties")
        if isinstance(pp, dict) and pp:
            for i in range(r.randint(1, 2)):
                pat, sub = r.choice(sorted(pp.items()))
                key = regex_generate(pat, r, 1, 40)
                if key is None or key in out or (key in props):
                    continue
                try:
                    out[key] = self._gen(sub, depth + 1, refs, path + ("*",))
                except GenFail:
                    pass
        ap = s.get("additionalProperties", True)
        if isinstance(ap, dict) and (not props or r.random() < 0.5):
            for i in range(r.randint(1 if not props else 0, 2)):
                try:
                    out[f"key{i + 1}"] = self._gen(ap, depth + 1, refs, path + ("*",))
                except GenFail:
                    break
        elif ap is not False and props and r.random() < self.extra_p:
            out["x_extra"] = r.choice(WORDS)
        self._fill_min_properties(s, out, props, ap, depth, refs, path)
        return out

    def _fill_min_properties(self, s: dict, out: dict, props: dict, ap: Any, depth: int, refs: int, path: tuple) -> None:
        """Add properties until minProperties is met: more declared properties first, then free keys when allowed."""
        need = s.get("minProperties", 0)
        if len(out) >= need:
            return
        for k, sub in props.items():
            if len(out) >= need:
                return
            if k not in out:
                try:
                    out[k] = self._gen(sub, depth + 1, refs, path + (k,))
                except GenFail:
                    pass
        i = 0
        while len(out) < need and ap is not False and i < need + 4:
            i += 1
            try:
                out[f"key{i}"] = self._gen(ap if isinstance(ap, dict) else {"type": "string"}, depth + 1, refs, path + ("*",))
            except GenFail:
                break

    def _array(self, s: dict, depth: int, refs: int, path: tuple = ()) -> list:
        r = self.r
        items = s.get("items", {})
        if isinstance(items, list) or "prefixItems" in s:
            raise GenFail("tuple")
        lo, hi = s.get("minItems", 0), s.get("maxItems", 10**6)
        if lo > hi:
            raise GenFail("empty-array-range")
        n = r.randint(max(lo, 1 if depth < 4 else 0), min(hi, max(lo, 1) + 2))
        out: list = []
        tries = 0
        while len(out) < n and tries < n * 8 + 8:
            tries += 1
            v = self._gen(items, depth + 1, refs, path + ("*",))
            if s.get("uniqueItems") and any(v == o and type(v) is type(o) for o in out):
                continue
            out.append(v)
        if len(out) < lo:
            raise GenFail("unique-items")
        return out


def valid_instances(model: Model, n: int, seed: str, extra_p: float = 0.0) -> tuple[list, GenStats]:
    r = random.Random(f"valid:{seed}")
    sampler = Sampler(model, r, extra_p=extra_p)
    st = GenStats()
    out: list = []
    v = validator_for_model(model)
    while len(out) < n and st.attempts < n * 8:
        st.attempts += 1
        try:
            inst = sampler.sample()
        except GenFail as e:
            st.gen_fail += 1
            st.reasons[str(e)] = st.reasons.get(str(e), 0) + 1
            continue
        try:
            ok = v.is_valid(inst)
        except referencing.exceptions.Unresolvable:
            st.ref_error += 1
            continue
        if ok:
            out.append(inst)
            st.optional_seen |= sampler.trail
        else:
            st.invalid += 1
            try:
                kw = str(best_match(v.iter_errors(inst)).validator)
            except referencing.exceptions.Unresolvable:
                kw = "unresolvable"
            st.invalid_reasons[kw] = st.invalid_reasons.get(kw, 0) + 1
    st.kept = len(out)
    return out, st


def optional_positions(model: Model, max_depth: int = 12, cap: int = 5000) -> dict[tuple, int]:
    """Optional (not required) property positions reachable from the entry schema, mapped to the sampler depth of the parent object.

    Positions are paths of property names, "*" for array items and map values, and "#i" for the i-th branch of a oneOf or anyOf.
    The sampler offers an optional property only when the parent object is below depth 4.
    """
    out: dict[tuple, int] = {}
    doc = model.doc

    def visit(schema: Any, path: tuple, depth: int, refs: int) -> None:
        if len(out) >= cap or depth > max_depth:
            return
        if schema is True or schema == {} or schema is False:
            return
        if isinstance(schema, dict) and "$ref" in schema:
            refs += 1
            if refs > 5:
                return
        try:
            s = flatten_allof(doc, schema)
        except (Unresolvable, Unmergeable):
            return
        if not isinstance(s, dict):
            return
        for comp in ("oneOf", "anyOf"):
            if comp in s:
                base = {k: v for k, v in s.items() if k not in ("oneOf", "anyOf")}
                for i, b in enumerate(s[comp]):
                    try:
                        merged = merge_schemas(doc, base, b)
                    except (Unresolvable, Unmergeable):
                        continue
                    visit(merged, path + (f"#{i}",), depth + 1, refs)
                return
        t = s.get("type")
        types = t if isinstance(t, list) else [t if t is not None else infer_type(s)]
        if "object" in types:
            req = set(s.get("required", []))
            props = s.get("properties", {})
            for k, sub in props.items():
                if k not in req:
                    out[path + (k,)] = depth
                visit(sub, path + (k,), depth + 1, refs)
            ap = s.get("additionalProperties", True)
            if isinstance(ap, dict):
                visit(ap, path + ("*",), depth + 1, refs)
        if "array" in types and isinstance(s.get("items"), dict):
            visit(s["items"], path + ("*",), depth + 1, refs)

    visit(model.root_schema(), (), 0, 0)
    return out


def _sites(value: Any, path: tuple = ()):
    yield path, value
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _sites(v, path + (k,))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _sites(v, path + (i,))


def _set(root: Any, path: tuple, new: Any) -> Any:
    if not path:
        return new
    cur = root
    for p in path[:-1]:
        cur = cur[p]
    cur[path[-1]] = new
    return root


def _mutate_once(inst: Any, r: random.Random) -> Any:
    root = copy.deepcopy(inst)
    sites = list(_sites(root))
    path, val = r.choice(sites)
    ops = ["retype", "null"]
    if path and isinstance(path[-1], str):
        ops += ["delete", "delete"]
    if isinstance(val, str):
        ops += ["empty", "long", "bad", "notmember"]
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        ops += ["big", "neg", "frac"]
    if isinstance(val, list):
        ops += ["clear", "dup", "grow"]
    if isinstance(val, dict):
        ops += ["extra", "extra"]
    op = r.choice(ops)
    if op == "delete":
        parent = root
        for p in path[:-1]:
            parent = parent[p]
        del parent[path[-1]]
        return root
    if op == "retype":
        new = {str: 42, bool: "yes", int: "not a number", float: "not a number", list: {}, dict: [], type(None): "x"}[type(val)]
    elif op == "null":
        new = None
    elif op == "empty":
        new = ""
    elif op == "long":
        new = "x" * 400
    elif op == "bad":
        new = "!!bad value!!"
    elif op == "notmember":
        new = "__not_a_member__"
    elif op == "big":
        new = val + 1_000_000
    elif op == "neg":
        new = -abs(val) - 1
    elif op == "frac":
        new = val + 0.5
    elif op == "clear":
        new = []
    elif op == "dup":
        new = val + val[:1] if val else val + [1, 1]
    elif op == "grow":
        new = val + (val or [1]) * 40
    else:
        new = {**val, "zz_unexpected": 1}
    return _set(root, path, new)


def mutants(model: Model, valid: list, n: int, seed: str) -> list[tuple[Any, str]]:
    """Single-fault mutants of valid instances. Returns (instance, violated keyword of the best reference error)."""
    r = random.Random(f"mutant:{seed}")
    v = validator_for_model(model)
    out: list[tuple[Any, str]] = []
    if not valid:
        return out
    tries = 0
    while len(out) < n and tries < n * 40:
        tries += 1
        base = r.choice(valid)
        cand = _mutate_once(base, r)
        try:
            errs = list(v.iter_errors(cand))
        except referencing.exceptions.Unresolvable:
            continue
        if not errs:
            continue
        bm = best_match(errs)
        out.append((cand, str(bm.validator)))
    return out
