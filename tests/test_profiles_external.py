"""Validation profiles, pinned external references, the bundle, cause attribution and the second classifier."""

import gzip
import hashlib
import json
import sys
from pathlib import Path

import pytest

from schemaui import external, profiles
from schemaui.compat import classify_v2, diff_v2, witnesses
from schemaui.diff import classify
from schemaui.refs import Model

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import run_transitions as rt  # noqa: E402
import validator_profiles as vp  # noqa: E402

S7 = "http://json-schema.org/draft-07/schema#"
S4 = "http://json-schema.org/draft-04/schema#"
S20 = "https://json-schema.org/draft/2020-12/schema"


def m(schema, name="t", ext=None):
    return Model(name, schema, "#", ext)


# Profiles -------------------------------------------------------------------------------------------------------------

def test_anyof_ipv4_ipv6_is_a_profile_difference_not_a_reference_bug():
    # The appveyor host shape: six asserts ipv4 only, so the ipv6 branch accepts any string; standard asserts both.
    s = m({"$schema": S4, "type": "object", "additionalProperties": {"anyOf": [{"format": "ipv4"}, {"format": "ipv6"}]}})
    v = {"key1": "ember-12"}
    assert profiles.verdict("six", s, v) == 1
    assert profiles.verdict("standard", s, v) == 0
    assert profiles.verdict("standard", s, {"key1": "10.0.0.1"}) == 1
    assert profiles.verdict("standard", s, {"key1": "2001:db8::1"}) == 1
    assert vp.explain(s, v, "standard", 1, 0) == "format:ipv4+ipv6"


def test_standard_profile_is_draft_aware():
    # date is not a draft-04 format, so it is an annotation there; draft-07 asserts it.
    for draft, expect in ((S4, 1), (S7, 0)):
        s = m({"$schema": draft, "type": "string", "format": "date"})
        assert profiles.verdict("standard", s, "2024-02-30") == expect
    assert "uuid" not in profiles.DRAFT_FORMATS["draft-07"] and "uuid" in profiles.DRAFT_FORMATS["2020-12"]
    # A format no draft defines (OpenAPI byte) is never asserted by standard.
    assert profiles.verdict("standard", m({"$schema": S20, "type": "string", "format": "byte"}), "***") == 1


def test_standard_profile_uses_ecma_regular_expressions():
    s = m({"$schema": S7, "type": "string", "pattern": r"^\d+$"})
    arabic = "\u0663"  # ARABIC-INDIC DIGIT THREE: a digit for Python re, not for ECMA-262 \d
    assert profiles.verdict("six", s, arabic) == 1
    assert profiles.verdict("standard", s, arabic) == 0
    assert vp.explain(s, arabic, "standard", 1, 0) == "regex dialect (ECMA-262)"
    pp = m({"$schema": S7, "type": "object", "patternProperties": {r"^\d$": {"type": "integer"}}, "additionalProperties": False})
    assert profiles.verdict("six", pp, {arabic: 1}) == 1
    assert profiles.verdict("standard", pp, {arabic: 1}) == 0
    assert profiles.verdict("standard", m({"$schema": S7, "type": "string", "format": "regex"}), "(?<name>a)") == 1
    assert profiles.verdict("standard", m({"$schema": S7, "type": "string", "format": "regex"}), "(?P<name>a)") == 0


def test_ref_siblings_attribution():
    # Draft-07 ignores keywords next to $ref; Ajv and JSON Editor apply them (the github-workflow env case).
    s = m({"$schema": S7, "definitions": {"e": {"type": "string", "pattern": "^x"}},
           "oneOf": [{"$ref": "#/definitions/e", "pattern": "^xa"}, {"$ref": "#/definitions/e", "pattern": "^xb"}]})
    assert profiles.verdict("six", s, "xa") == 0  # both branches reduce to #/definitions/e
    assert vp.explain(s, "xa", "rjsf", 0, 1, {"errors": []}) == "draft: $ref siblings applied"


def test_native_compile_error_is_its_own_cause():
    s = m({"$schema": S4, "type": "object"})
    assert vp.explain(s, {}, "rjsf", 1, -9, {"compileError": "no schema with key or ref"}) == "draft-04 schema not compiled"


# External references --------------------------------------------------------------------------------------------------

def test_schemastore_path_and_external_refs():
    assert external.schemastore_path("https://json.schemastore.org/base.json") == "src/schemas/json/base.json"
    assert external.schemastore_path("https://www.schemastore.org/tombi.json") == "src/schemas/json/tombi.json"
    assert external.schemastore_path("https://example.org/x.json") is None
    doc = {"properties": {"a": {"$ref": "https://json.schemastore.org/base.json#/definitions/license"},
                          "b": {"$ref": "#/definitions/x"}, "c": {"$ref": "other.json"}}}
    assert external.external_refs(doc, "https://json.schemastore.org/me.json") == {
        "https://json.schemastore.org/base.json", "https://json.schemastore.org/other.json"}


def test_external_store_is_pinned_and_hash_checked():
    index = json.loads((ROOT / "data/public/external/index.json").read_text())
    with gzip.open(ROOT / "data/public/external/blobs.jsonl.gz", "rt") as f:
        blobs = {json.loads(line)["sha256"]: json.loads(line)["text"] for line in f}
    for h, text in blobs.items():
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == h
    for refs in index.values():
        for url, h in refs.items():
            assert h is None or h in blobs
            assert url.startswith("https://")
    manifest = json.loads((ROOT / "data/public/external/manifest.json").read_text())
    assert manifest["blobs_sha256"] == hashlib.sha256((ROOT / "data/public/external/blobs.jsonl.gz").read_bytes()).hexdigest()


def _version(schema, i):
    prov = {e["file"][:-5]: e for e in json.loads((ROOT / "data/public/provenance.json").read_text())["schemastore"]}
    from schemaui.corpus import history_rows
    rows = history_rows(ROOT, prov[schema])
    r = rows[i]
    return Model(schema, json.loads(r["text"]), "#", f"{schema}@{r['commit']}")


def test_registry_resolves_pinned_external_documents_and_bundle_agrees():
    # cargo's license field refers to base.json, whose subschema carries a relative $id ("license").
    v = next(_version("cargo", i) for i in range(60) if external.documents(_version("cargo", i).ext))
    good = {"package": {"name": "x", "version": "0.1.0", "license": "MIT"}}
    assert profiles.verdict("six", v, good) in (0, 1)
    b = external.bundle(v.doc, v.ext, v.name)
    assert all(not (isinstance(r, str) and r.startswith("http")) for r in _refs(b))
    for value in (good, {"package": {"name": "x", "version": "0.1.0", "license": 5}}):
        assert profiles.verdict("six", v, value) == profiles.verdict("six", Model("b", b, "#"), value)
    without = Model(v.name, v.doc, "#")
    with pytest.raises(Exception):
        profiles.validator("six", without).validate({"package": {"name": "x", "version": "0.1.0", "license": "MIT"}})


def _refs(x):
    if isinstance(x, dict):
        if "$ref" in x:
            yield x["$ref"]
        for v in x.values():
            yield from _refs(v)
    elif isinstance(x, list):
        for v in x:
            yield from _refs(v)


def test_bundle_rewrites_nested_ids_and_keeps_missing_references():
    m_ = _version("compilerconfig", 1)
    assert external.missing(m_.ext) == [] or all(u.endswith(".json") for u in external.missing(m_.ext))
    b = external.bundle(m_.doc, m_.ext, m_.name)
    left = [r for r in _refs(b) if not r.startswith("#")]
    assert all(any(u.rsplit("/", 1)[-1] in r for u in external.missing(m_.ext)) for r in left)


def test_mount_limitation_rules():
    model = Model("x", {}, "#")
    assert rt.limitation({"rendered": True}, None, model) == ""
    assert rt.limitation({"rendered": False, "page_errors": [], "error": "timeout: x@1"}, {"rendered": True}, model) == "harness: mount time budget"
    assert rt.limitation({"rendered": False, "page_errors": [], "error": "timeout: x@1"}, {"rendered": False}, model).startswith("generator: mount did not finish")
    assert rt.limitation({"rendered": False, "page_errors": ["Must set ajax option to true to load external ref https://x"], "error": None}, None, model) == "harness: external document not provided"
    assert rt.limitation({"rendered": False, "page_errors": ["TypeError: boom"], "error": None}, None, model) == "generator: page error"


# Second classifier and witnesses ------------------------------------------------------------------------------------------

def test_vendor_keywords_are_annotations_in_v2():
    a = m({"$schema": S7, "type": "object", "properties": {"x": {"type": "string"}}})
    b = m({"$schema": S7, "type": "object", "properties": {"x": {"type": "string", "x-taplo": {"hidden": True}, "enumDescriptions": ["a"]}}})
    assert classify(a, b)["backward_breaking"] is True
    assert classify_v2(a, b)["backward_breaking"] is False
    assert classify_v2(a, b)["n_annotation_changes"] == 2


def test_pattern_properties_compared_entry_by_entry():
    a = {"type": "object", "patternProperties": {"^a": {"type": "string"}}}
    b = {"type": "object", "patternProperties": {"^a": {"type": "string", "maxLength": 3}, "^b": {"type": "integer"}}}
    kinds = {(c.kind, c.path, c.backward, c.forward) for c in diff_v2(a, b)}
    assert ("maxLength-added", "/~^a", True, False) in kinds
    assert ("patternProperties-added", "/~^b", True, False) in kinds


def test_witness_search_finds_real_breaks_and_only_real_ones():
    old = m({"$schema": S20, "type": "object", "properties": {"n": {"type": "integer", "minimum": 0, "maximum": 100}, "s": {"type": "string"}}, "required": ["s"]})
    new = m({"$schema": S20, "type": "object", "properties": {"n": {"type": "integer", "minimum": 0, "maximum": 5}, "s": {"type": "string"}}, "required": ["s", "n"]})
    base = [{"s": "a"}, {"s": "b", "n": 3}]
    w = witnesses(old, new, base, [{"s": "a", "n": 1}], "t")
    assert w["backward"]["found"] == 1
    value = json.loads(w["backward"]["value"])
    assert profiles.verdict("six", old, value) == 1 and profiles.verdict("six", new, value) == 0
    assert w["forward"]["found"] == 0  # every record valid under new is valid under old


def test_v2_sees_changes_behind_refs_under_pattern_properties():
    def doc(n):
        return {"$schema": S7, "definitions": {"svc": {"type": "object", "properties": {"n": {"type": "integer", "maximum": n}}}},
                "type": "object", "properties": {"services": {"type": "object", "patternProperties": {"^a": {"$ref": "#/definitions/svc"}}}}}
    a, b = m(doc(10)), m(doc(5))
    assert classify(a, b)["backward_breaking"] is False
    v2 = classify_v2(a, b)
    assert v2["backward_breaking"] is True
    assert "maximum-changed" in v2["kinds"]
