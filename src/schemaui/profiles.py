"""Explicit validation profiles. A verdict in this study always names the profile that produced it.

A profile fixes five things: the format names it asserts, how it picks the draft, the regular-expression dialect of
pattern, patternProperties and the regex format, how $ref siblings are treated, and where external references come
from. The profiles are kept apart on purpose; none is adjusted to agree with another.

six (the reference; classifies every outcome in the study)
    jsonschema, draft chosen from $schema (2020-12 when absent), the six formats of schemaui.formats (date, date-time,
    email, uuid, uri, ipv4) in every draft and no other, Python re, $ref siblings as the draft defines them, local
    references plus the pinned SchemaStore copies (schemaui.external).
standard (draft-aware, complete available format assertions)
    jsonschema with the same draft selection and references, every format name the selected draft defines, asserted
    with jsonschema's checkers and the optional format libraries (requirements.lock): draft-04 date-time, email,
    hostname, ipv4, ipv6, uri; draft-06 adds uri-reference, uri-template, json-pointer; draft-07 adds date, time,
    idn-email, idn-hostname, iri, iri-reference, relative-json-pointer, regex; 2019-09 and 2020-12 add duration and
    uuid. Formats the draft does not define (OpenAPI's byte, int32 and similar) are annotations, as the drafts say.
    pattern, patternProperties and the regex format use ECMA-262 (the regress library, unicode mode, falling back to
    non-unicode mode for a pattern that unicode mode rejects).
strict2020 (the earlier stricter oracle, schemaui.formatoracle)
    as six, but asserting every draft 2020-12 format name in every draft with Python re. Kept so that the earlier
    comparison can be reproduced.
native profiles (the generators' own validators; recorded, never used to classify)
    rjsf: Ajv 8.20 as @rjsf/validator-ajv8 6.11 configures it (draft-07 class, the 2020 class for 2020-12 schemas,
    ajv-formats full mode, unicode regular expressions, $ref siblings applied in every draft, draft-04 schemas fail
    to compile), on the bundled schema (schemaui.external.bundle). Run headless by baselines/browser/native.mjs.
    jsoneditor: JSON Editor 2.17's own validator, read from the browser traces (validate on a detached editor).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import referencing.exceptions
from jsonschema import Draft4Validator, Draft6Validator, Draft7Validator, Draft201909Validator, Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError
from jsonschema.validators import extend, validator_for

from .refs import Model, registry_for, validation_schema

try:
    import regress
except ImportError:  # pragma: no cover - requirements.lock installs it
    regress = None

DRAFT_FORMATS = {
    "draft-04": ("date-time", "email", "hostname", "ipv4", "ipv6", "uri"),
    "draft-06": ("date-time", "email", "hostname", "ipv4", "ipv6", "uri", "uri-reference", "uri-template", "json-pointer"),
    "draft-07": ("date-time", "email", "hostname", "ipv4", "ipv6", "uri", "uri-reference", "uri-template", "json-pointer",
                 "date", "time", "idn-email", "idn-hostname", "iri", "iri-reference", "relative-json-pointer", "regex"),
}
DRAFT_FORMATS["2019-09"] = DRAFT_FORMATS["draft-07"] + ("duration", "uuid")
DRAFT_FORMATS["2020-12"] = DRAFT_FORMATS["2019-09"]
_CLASS_DRAFT = {Draft4Validator: "draft-04", Draft6Validator: "draft-06", Draft7Validator: "draft-07",
                Draft201909Validator: "2019-09", Draft202012Validator: "2020-12"}
PROFILES = ("six", "standard", "strict2020")


def draft_of(schema: Any) -> str:
    cls = validator_for(schema, default=Draft202012Validator) if isinstance(schema, dict) else Draft202012Validator
    return _CLASS_DRAFT.get(cls, "2020-12")


@lru_cache(maxsize=4096)
def ecma(pattern: str):
    """Compiled ECMA-262 pattern (unicode mode, else non-unicode mode), or None when neither mode accepts it."""
    if regress is None:
        raise RuntimeError("regress is not installed; install requirements.lock")
    for flags in ("u", ""):
        try:
            return regress.Regex(pattern, flags)
        except Exception:  # noqa: BLE001 - regress raises its own error type for a syntax error
            continue
    return None


def ecma_search(pattern: str, value: str) -> bool:
    r = ecma(pattern)
    if r is None:
        raise ValueError(f"not an ECMA-262 pattern: {pattern!r}")
    return r.find(value) is not None


def _ecma_pattern(validator, patrn, instance, schema):
    if not validator.is_type(instance, "string"):
        return
    try:
        ok = ecma_search(patrn, instance)
    except ValueError:
        yield ValidationError(f"{patrn!r} is not an ECMA-262 regular expression")
        return
    if not ok:
        yield ValidationError(f"{instance!r} does not match {patrn!r}")


def _ecma_pattern_properties(validator, patternProperties, instance, schema):
    if not validator.is_type(instance, "object"):
        return
    for pattern, subschema in patternProperties.items():
        for k, v in instance.items():
            try:
                hit = ecma_search(pattern, k)
            except ValueError:
                yield ValidationError(f"{pattern!r} is not an ECMA-262 regular expression")
                return
            if hit:
                yield from validator.descend(v, subschema, path=k, schema_path=pattern)


def _ecma_additional_properties(validator, aP, instance, schema):
    """additionalProperties with patternProperties matched in ECMA-262 (jsonschema matches them with re)."""
    if not validator.is_type(instance, "object"):
        return
    props = schema.get("properties", {})
    pats = list(schema.get("patternProperties", {}))

    def matched(k):
        return k in props or any(ecma(p) is not None and ecma_search(p, k) for p in pats)
    extras = [k for k in instance if not matched(k)]
    if validator.is_type(aP, "object"):
        for k in extras:
            yield from validator.descend(instance[k], aP, path=k)
    elif not aP and extras:
        yield ValidationError(f"Additional properties are not allowed ({', '.join(map(repr, sorted(extras)))} unexpected)")


@lru_cache(maxsize=16)
def standard_checker(draft: str) -> FormatChecker:
    base = {"draft-04": Draft4Validator, "draft-06": Draft6Validator, "draft-07": Draft7Validator,
            "2019-09": Draft201909Validator, "2020-12": Draft202012Validator}[draft].FORMAT_CHECKER
    names = DRAFT_FORMATS[draft]
    missing = [f for f in names if f not in base.checkers and f != "regex"]
    if missing:
        raise RuntimeError(f"format libraries missing for {missing}; install requirements.lock")
    checker = FormatChecker(formats=())
    for name in names:
        if name == "regex":
            checker.checks("regex", raises=ValueError)(lambda v: not isinstance(v, str) or ecma(v) is not None)
        else:
            checker.checkers[name] = base.checkers[name]
    return checker


@lru_cache(maxsize=16)
def _standard_class(cls):
    return extend(cls, {"pattern": _ecma_pattern, "patternProperties": _ecma_pattern_properties,
                        "additionalProperties": _ecma_additional_properties})


def standard_validator(model: Model):
    v = model.__dict__.get("_standard")
    if v is None:
        schema = validation_schema(model)
        cls = validator_for(schema, default=Draft202012Validator)
        v = _standard_class(cls)(schema, format_checker=standard_checker(_CLASS_DRAFT.get(cls, "2020-12")), registry=registry_for(model))
        model.__dict__["_standard"] = v
    return v


def validator(profile: str, model: Model):
    if profile == "six":
        from .refs import validator_for_model
        return validator_for_model(model)
    if profile == "standard":
        return standard_validator(model)
    if profile == "strict2020":
        from .formatoracle import strict_validator
        return strict_validator(model)
    raise ValueError(profile)


def verdict(profile: str, model: Model, value: Any) -> int:
    """1 valid, 0 invalid, -1 when a reference cannot be resolved."""
    try:
        return int(validator(profile, model).is_valid(value))
    except referencing.exceptions.Unresolvable:
        return -1


def leaf_errors(profile: str, model: Model, value: Any) -> list[dict]:
    """Leaf errors of a profile: anyOf, oneOf and if/then descend into the branch errors that explain the failure."""
    out: list[dict] = []

    def walk(e):
        kids = list(e.context or [])
        if e.validator in ("anyOf", "oneOf") and kids:
            for k in kids:
                walk(k)
            return
        out.append({"keyword": str(e.validator), "format": e.validator_value if e.validator == "format" else None,
                    "pattern": e.validator_value if e.validator == "pattern" else None,
                    "schema_path": "/".join(map(str, e.absolute_schema_path)), "instance_path": "/".join(map(str, e.absolute_path)),
                    "value": e.instance if isinstance(e.instance, (str, int, float, bool)) else None})
    try:
        for e in validator(profile, model).iter_errors(value):
            walk(e)
    except referencing.exceptions.Unresolvable as e:
        out.append({"keyword": "unresolvable", "format": None, "pattern": None, "schema_path": str(e), "instance_path": "", "value": None})
    return out


def profile_errors(profile: str, model: Model, value: Any) -> list[str]:
    """Error keywords of a profile, as stored in the plan; format errors carry the format name."""
    try:
        return sorted({f"format:{e.validator_value}" if e.validator == "format" else str(e.validator)
                       for e in validator(profile, model).iter_errors(value)})
    except referencing.exceptions.Unresolvable:
        return ["unresolvable"]
