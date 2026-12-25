"""Build the browser replay case set: hand-written feature probes and records sampled from the six base models.

Writes data/browser/cases.json and data/browser/manifest.json (SHA-256). Every record carries the reference verdict
and the generator-neutral entry plan, so both generators receive identical records and identical abstract actions.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.browser import build_plan, reference_errors, reference_valid  # noqa: E402
from schemaui.corpus import load_units  # noqa: E402
from schemaui.instances import mutants, valid_instances  # noqa: E402
from schemaui.refs import Model  # noqa: E402

S2020 = "https://json-schema.org/draft/2020-12/schema"
N_BASE_VALID = 8
N_BASE_INVALID = 8


def probe(cid: str, feature: str, schema: dict, valid: list, invalid: list) -> dict:
    return {"case": cid, "feature": feature, "source": "probe", "schema": {"$schema": S2020, **schema},
            "records": [("valid", v) for v in valid] + [("invalid", v) for v in invalid]}


PROBES = [
    probe("conditional-then", "conditional", {
        "type": "object",
        "properties": {"country": {"type": "string", "enum": ["US", "CA"]}},
        "required": ["country"],
        "if": {"properties": {"country": {"const": "US"}}},
        "then": {"properties": {"zip": {"type": "string", "pattern": "^[0-9]{5}$"}}, "required": ["zip"]},
        "else": {"properties": {"postal": {"type": "string", "pattern": "^[A-Z][0-9][A-Z] [0-9][A-Z][0-9]$"}}, "required": ["postal"]},
    }, [{"country": "US", "zip": "98101"}, {"country": "CA", "postal": "K1A 0B1"}],
        [{"country": "US"}, {"country": "US", "zip": "9810"}, {"country": "CA", "postal": "k1a0b1"}]),
    probe("dependent-required", "conditional", {
        "type": "object",
        "properties": {"card": {"type": "string", "minLength": 4}, "billing": {"type": "string", "minLength": 2}},
        "dependentRequired": {"card": ["billing"]},
    }, [{"card": "4111", "billing": "Main St"}, {"billing": "Main St"}], [{"card": "4111"}]),
    probe("array-primitive", "array", {
        "type": "object",
        "properties": {"tags": {"type": "array", "items": {"type": "string", "minLength": 2}, "minItems": 1, "maxItems": 3, "uniqueItems": True}},
        "required": ["tags"],
    }, [{"tags": ["alpha"]}, {"tags": ["alpha", "beta", "gamma"]}],
        [{"tags": []}, {"tags": ["alpha", "alpha"]}, {"tags": ["a1", "b2", "c3", "d4"]}, {"tags": ["x"]}]),
    probe("array-objects", "array", {
        "type": "object",
        "properties": {"points": {"type": "array", "items": {"type": "object", "properties": {
            "x": {"type": "integer"}, "y": {"type": "integer", "minimum": 0}}, "required": ["x", "y"]}}},
    }, [{"points": [{"x": 1, "y": 2}, {"x": -3, "y": 0}]}], [{"points": [{"x": 1}]}, {"points": [{"x": 1, "y": -1}]}]),
    probe("oneof-objects", "oneOf", {
        "type": "object",
        "properties": {"notify": {"oneOf": [
            {"title": "Email", "type": "object", "properties": {"email": {"type": "string", "format": "email"}}, "required": ["email"], "additionalProperties": False},
            {"title": "Webhook", "type": "object", "properties": {"url": {"type": "string", "format": "uri"}}, "required": ["url"], "additionalProperties": False}]}},
        "required": ["notify"],
    }, [{"notify": {"email": "ops@example.org"}}, {"notify": {"url": "https://example.org/hook"}}],
        [{"notify": {"email": "not-an-address"}}, {"notify": {"url": "no scheme"}}]),
    probe("oneof-scalar", "oneOf", {
        "type": "object",
        "properties": {"port": {"oneOf": [{"title": "Number", "type": "integer", "minimum": 1, "maximum": 65535},
                                          {"title": "Automatic", "type": "string", "enum": ["auto"]}]}},
        "required": ["port"],
    }, [{"port": 8080}, {"port": "auto"}], [{"port": 0}, {"port": 70000}]),
    probe("pattern-properties", "patternProperties", {
        "type": "object",
        "properties": {"labels": {"type": "object", "patternProperties": {"^x-[a-z]+$": {"type": "string", "maxLength": 8}},
                                  "additionalProperties": False}},
        "required": ["labels"],
    }, [{"labels": {"x-team": "core"}}, {"labels": {"x-team": "core", "x-tier": "gold"}}],
        [{"labels": {"team": "core"}}, {"labels": {"x-team": "far-too-long"}}]),
    probe("additional-properties", "patternProperties", {
        "type": "object",
        "properties": {"env": {"type": "object", "additionalProperties": {"type": "string", "maxLength": 6}}},
        "required": ["env"],
    }, [{"env": {"STAGE": "prod"}}], [{"env": {"STAGE": "production"}}]),
    probe("formats-six", "format", {
        "type": "object",
        "properties": {"email": {"type": "string", "format": "email"}, "site": {"type": "string", "format": "uri"},
                       "day": {"type": "string", "format": "date"}, "at": {"type": "string", "format": "date-time"},
                       "uid": {"type": "string", "format": "uuid"}, "ip": {"type": "string", "format": "ipv4"}},
    }, [{"email": "a@example.org", "site": "https://example.org/x", "day": "2024-02-29", "at": "2024-02-29T10:00:00Z",
         "uid": "123e4567-e89b-12d3-a456-426614174000", "ip": "192.0.2.10"}],
        [{"email": "a@b"}, {"site": "example.org"}, {"day": "2023-02-30"}, {"at": "2024-02-29 10:00"},
         {"uid": "123e4567"}, {"ip": "192.0.2.300"}]),
    probe("formats-other", "format", {
        "type": "object",
        "properties": {"ip6": {"type": "string", "format": "ipv6"}, "host": {"type": "string", "format": "hostname"},
                       "t": {"type": "string", "format": "time"}, "ref": {"type": "string", "format": "uri-reference"}},
    }, [{"ip6": "2001:db8::1", "host": "db.example.org", "t": "10:00:00Z", "ref": "/path/x"},
        {"ip6": "2001:db8::zz"}, {"host": "-bad-.example"}, {"t": "25:00:00Z"}, {"ref": "a b"}], []),
    probe("regex-dialect", "format", {
        "type": "object",
        "properties": {"code": {"type": "string", "pattern": "^\\d+$"}, "word": {"type": "string", "pattern": "^\\w+$"}},
    }, [{"code": "123", "word": "abc"}, {"code": "\u0661\u0662\u0663"}, {"word": "caf\u00e9"}], [{"code": "12a"}]),
    probe("nullable-union", "type", {
        "type": "object",
        "properties": {"note": {"type": ["string", "null"], "maxLength": 10}},
        "required": ["note"],
    }, [{"note": None}, {"note": "short"}], [{"note": 5}, {"note": "longer than ten"}]),
    probe("numeric", "type", {
        "type": "object",
        "properties": {"step": {"type": "integer", "multipleOf": 5}, "ratio": {"type": "number", "exclusiveMaximum": 1}},
    }, [{"step": 10, "ratio": 0.5}], [{"step": 12}, {"ratio": 1}, {"step": "10"}, {"step": 2.5}]),
    probe("const-and-default", "type", {
        "type": "object",
        "properties": {"kind": {"const": "pipeline"}, "level": {"type": "string", "enum": ["info", "debug"], "default": "info"},
                       "name": {"type": "string", "minLength": 1}},
        "required": ["kind", "name"],
    }, [{"kind": "pipeline", "name": "build"}, {"kind": "pipeline", "name": "build", "level": "debug"}],
        [{"kind": "job", "name": "build"}]),
]


def base_cases() -> list[dict]:
    seen: dict[str, Model] = {}
    for u in load_units(singles=False, public=False):
        seen.setdefault(u.versions[0].name, u.versions[0])
    out = []
    for name, m in sorted(seen.items()):
        seed = f"browser:{name}:v0"
        valid, _ = valid_instances(m, N_BASE_VALID, seed)
        invalid = [x for x, _kw in mutants(m, valid, N_BASE_INVALID, seed)]
        out.append({"case": f"base-{name}", "feature": "base model", "source": "corpus", "model": m,
                    "records": [("valid", v) for v in valid] + [("invalid", v) for v in invalid]})
    return out


def main() -> int:
    cases = []
    for c in PROBES + base_cases():
        m = c.pop("model", None) or Model(c["case"], c["schema"], "#")
        recs = []
        for i, (kind, value) in enumerate(c["records"]):
            ref = reference_valid(m, value)
            if (kind == "valid") != (ref == 1):
                raise SystemExit(f"{c['case']} record {i}: declared {kind} but reference says {ref}")
            recs.append({"rid": f"{c['case']}/{i}", "kind": kind, "value": value, "ref_ok": ref,
                         "ref_errors": reference_errors(m, value), "plan": build_plan(m, value)})
        cases.append({"case": c["case"], "feature": c["feature"], "source": c["source"],
                      "schema": m.reference_schema(), "model": {"name": m.name, "doc": m.doc, "entry": m.entry}, "records": recs})
    out = ROOT / "data" / "browser"
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"cases": cases}, indent=1, sort_keys=True) + "\n"
    (out / "cases.json").write_text(text)
    n = sum(len(c["records"]) for c in cases)
    manifest = {"sha256": hashlib.sha256(text.encode()).hexdigest(), "cases": len(cases), "records": n,
                "probe_cases": len(PROBES), "base_cases": len(cases) - len(PROBES)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(json.dumps(manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
