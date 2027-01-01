"""Models, reference resolution and the reference validator.

A Model is a JSON document plus a JSON pointer to the schema of interest. Bare JSON Schema documents use
the pointer "#". OpenAPI 3.1 documents use "#/components/schemas/Name". The generator and the sampler resolve only
local references. A SchemaStore version also carries ext, the key of its pinned external documents
(schemaui.external): the validators resolve its external references from those pinned copies and nothing else.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

import referencing
from jsonschema import Draft202012Validator
from jsonschema.validators import validator_for

from .formats import reference_format_checker

JSON_SCHEMA_2020 = "https://json-schema.org/draft/2020-12/schema"


class Unresolvable(Exception):
    """Raised for a reference that is not a local JSON pointer or does not exist."""


@dataclass
class Model:
    name: str
    doc: dict
    entry: str = "#"
    ext: str | None = None

    def digest_json(self) -> str:
        d: dict[str, Any] = {"doc": self.doc, "entry": self.entry}
        if self.ext:
            d["ext"] = self.ext
        return json.dumps(d, sort_keys=True, separators=(",", ":"))

    def copy(self) -> "Model":
        return Model(self.name, copy.deepcopy(self.doc), self.entry, self.ext)

    def root_schema(self) -> dict:
        return resolve_pointer(self.doc, self.entry)

    def reference_schema(self) -> dict:
        """Self-contained schema for the reference validator."""
        if self.entry == "#":
            return self.doc
        wrapper: dict[str, Any] = {"$schema": JSON_SCHEMA_2020, "$ref": self.entry}
        for key in ("components", "$defs", "definitions"):
            if key in self.doc:
                wrapper[key] = self.doc[key]
        return wrapper


def resolve_pointer(doc: Any, ref: str) -> Any:
    if not isinstance(ref, str) or not ref.startswith("#"):
        raise Unresolvable(ref)
    if ref == "#":
        return doc
    if not ref.startswith("#/"):
        raise Unresolvable(ref)
    cur = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            raise Unresolvable(ref)
    return cur


def deref(doc: dict, schema: Any, limit: int = 12) -> Any:
    """Follow $ref chains. Sibling keywords of $ref are merged over the target (2019-09 and later semantics)."""
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema:
        seen += 1
        if seen > limit:
            raise Unresolvable("cycle")
        target = resolve_pointer(doc, schema["$ref"])
        siblings = {k: v for k, v in schema.items() if k != "$ref"}
        if isinstance(target, dict):
            schema = {**target, **siblings}
        else:
            schema = target
    return schema


_STRICT = referencing.Registry()


def registry_for(model: Model) -> referencing.Registry:
    """Empty registry (local references only), or the pinned external documents of a SchemaStore version."""
    if not model.ext:
        return _STRICT
    from .external import registry
    return registry(model.ext)


def validation_schema(model: Model) -> Any:
    """reference_schema(), with the version's site URL as its base URI when it has external documents and no $id, so
    that relative external references resolve as they do on the SchemaStore site."""
    schema = model.reference_schema()
    if not model.ext or not isinstance(schema, dict):
        return schema
    from .external import _id_of, base_uri
    if _id_of(schema):
        return schema
    key = "id" if "draft-04" in str(schema.get("$schema", "")) else "$id"
    return {**schema, key: base_uri(schema, model.name)}


def make_validator(model: Model):
    schema = validation_schema(model)
    cls = validator_for(schema, default=Draft202012Validator)
    return cls(schema, format_checker=reference_format_checker(), registry=registry_for(model))


def validator_for_model(model: Model):
    v = model.__dict__.get("_v")
    if v is None:
        v = make_validator(model)
        model.__dict__["_v"] = v
    return v


def is_valid(model: Model, value: Any) -> bool:
    return validator_for_model(model).is_valid(value)
