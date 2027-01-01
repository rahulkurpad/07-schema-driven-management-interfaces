"""A second Python validator with a stricter format oracle, kept separate from the reference validator.

Same library, draft selection and local-only references as the reference validator, but with jsonschema's draft 2020-12
format checker (Draft202012Validator.FORMAT_CHECKER) and the optional format libraries of the jsonschema[format-nongpl]
extra installed (requirements.lock). The 2020-12 checker is used for every draft, because the union FormatChecker()
lets the draft-3 "time" check (no offset) replace the RFC 3339 one. It asserts every format name of draft 2020-12 (date, time, date-time, duration, email, idn-email, hostname,
idn-hostname, ipv4, ipv6, uri, uri-reference, iri, iri-reference, uri-template, uuid, json-pointer,
relative-json-pointer, regex) in every draft. Its checks are those of the upstream libraries and are not complete
grammars: email and idn-email only require an "@", and regex compiles with Python's re, not ECMA-262.
It is used only to report agreement; no outcome in the study is classified by it.
"""

from __future__ import annotations

from typing import Any

import referencing
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.validators import validator_for

from .refs import Model, registry_for, validation_schema

STRICT_FORMATS = ("date", "time", "date-time", "duration", "email", "idn-email", "hostname", "idn-hostname", "ipv4", "ipv6",
                  "uri", "uri-reference", "iri", "iri-reference", "uri-template", "uuid", "json-pointer",
                  "relative-json-pointer", "regex")


def strict_checker() -> FormatChecker:
    checker = Draft202012Validator.FORMAT_CHECKER
    missing = [f for f in STRICT_FORMATS if f not in checker.checkers]
    if missing:
        raise RuntimeError(f"format libraries missing for {missing}; install requirements.lock")
    return checker


def strict_validator(model: Model):
    v = model.__dict__.get("_strict")
    if v is None:
        schema = validation_schema(model)
        cls = validator_for(schema, default=Draft202012Validator)
        v = cls(schema, format_checker=strict_checker(), registry=registry_for(model))
        model.__dict__["_strict"] = v
    return v


def strict_errors(model: Model, value: Any) -> list[str]:
    """Error keywords under the strict oracle; format errors carry the format name."""
    try:
        return sorted({f"format:{e.validator_value}" if e.validator == "format" else str(e.validator)
                       for e in strict_validator(model).iter_errors(value)})
    except referencing.exceptions.Unresolvable:
        return ["unresolvable"]
