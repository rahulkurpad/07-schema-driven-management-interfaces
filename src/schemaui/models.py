"""Six synthetic base models written for this study. They describe generic administrative records.

Three are bare JSON Schema 2020-12 documents with $defs. Three are OpenAPI 3.1 documents whose model
lives under components/schemas. They are original works released with the rest of the code.
"""

from __future__ import annotations

from .refs import JSON_SCHEMA_2020, Model

S = "string"


def _openapi(name: str, schemas: dict, entry: str) -> Model:
    doc = {
        "openapi": "3.1.0",
        "info": {"title": f"{name} API", "version": "1.0.0"},
        "paths": {},
        "components": {"schemas": schemas},
    }
    return Model(name, doc, f"#/components/schemas/{entry}")


def inventory_item() -> Model:
    doc = {
        "$schema": JSON_SCHEMA_2020,
        "title": "Inventory item",
        "type": "object",
        "required": ["id", "name", "category", "price"],
        "properties": {
            "id": {"type": S, "format": "uuid", "title": "Identifier"},
            "name": {"type": S, "minLength": 1, "maxLength": 80},
            "category": {"enum": ["tool", "part", "consumable", "equipment"]},
            "price": {"type": "number", "minimum": 0, "maximum": 100000},
            "quantity": {"type": "integer", "minimum": 0, "maximum": 10000},
            "tags": {"type": "array", "items": {"type": S, "maxLength": 24}, "uniqueItems": True, "maxItems": 8},
            "dimensions": {"$ref": "#/$defs/Dimensions"},
            "supplier": {"$ref": "#/$defs/Supplier"},
            "discontinued": {"type": "boolean"},
            "added": {"type": S, "format": "date-time"},
        },
        "$defs": {
            "Dimensions": {
                "type": "object",
                "required": ["width", "height"],
                "properties": {
                    "width": {"type": "number", "exclusiveMinimum": 0},
                    "height": {"type": "number", "exclusiveMinimum": 0},
                    "depth": {"type": "number", "exclusiveMinimum": 0},
                    "unit": {"enum": ["mm", "cm", "in"]},
                },
            },
            "Supplier": {
                "type": "object",
                "required": ["name"],
                "properties": {
                    "name": {"type": S, "minLength": 1},
                    "contact": {"type": S, "format": "email"},
                    "country": {"type": S, "pattern": "^[A-Z]{2}$"},
                },
                "additionalProperties": False,
            },
        },
    }
    return Model("inventory_item", doc)


def device_config() -> Model:
    schemas = {
        "DeviceConfig": {
            "type": "object",
            "required": ["hostname", "network", "logging"],
            "properties": {
                "hostname": {"type": S, "pattern": "^[a-z][a-z0-9-]{2,30}$", "description": "Lowercase host name."},
                "network": {"$ref": "#/components/schemas/Network"},
                "logging": {"$ref": "#/components/schemas/Logging"},
                "ntpServers": {"type": "array", "items": {"type": S, "format": "ipv4"}, "maxItems": 4},
                "labels": {"type": "object", "additionalProperties": {"type": S, "maxLength": 32}},
                "maintenanceWindowHours": {"type": "integer", "minimum": 1, "maximum": 24},
                "firmware": {"type": S, "pattern": "^\\d+\\.\\d+\\.\\d+$"},
            },
        },
        "Network": {
            "type": "object",
            "required": ["mode"],
            "properties": {
                "mode": {"enum": ["static", "dhcp"]},
                "address": {"type": S, "format": "ipv4"},
                "mtu": {"type": "integer", "minimum": 576, "maximum": 9000},
                "ports": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 65535}, "uniqueItems": True},
            },
        },
        "Logging": {
            "type": "object",
            "required": ["level"],
            "properties": {
                "level": {"enum": ["debug", "info", "warn", "error"]},
                "retentionDays": {"type": "integer", "minimum": 1, "maximum": 365},
                "remote": {"type": S, "format": "uri"},
            },
            "additionalProperties": False,
        },
    }
    return _openapi("device_config", schemas, "DeviceConfig")


def job_template() -> Model:
    doc = {
        "$schema": JSON_SCHEMA_2020,
        "title": "Job template",
        "type": "object",
        "required": ["name", "steps", "schedule"],
        "properties": {
            "name": {"type": S, "minLength": 3, "maxLength": 60},
            "description": {"type": S, "maxLength": 400},
            "owner": {"type": S, "format": "email"},
            "steps": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"$ref": "#/$defs/Step"}},
            "schedule": {
                "oneOf": [
                    {"title": "Interval", "type": "object", "required": ["everyMinutes"],
                     "properties": {"everyMinutes": {"type": "integer", "minimum": 1, "maximum": 1440}},
                     "additionalProperties": False},
                    {"title": "Daily", "type": "object", "required": ["at"],
                     "properties": {"at": {"type": S, "pattern": "^[a-z0-9-]+$"}, "weekdaysOnly": {"type": "boolean"}},
                     "additionalProperties": False},
                ]
            },
            "priority": {"type": "integer", "minimum": 0, "maximum": 9},
            "enabled": {"type": "boolean"},
        },
        "$defs": {
            "Step": {
                "type": "object",
                "required": ["command"],
                "properties": {
                    "command": {"type": S, "minLength": 1, "maxLength": 200},
                    "retries": {"type": "integer", "minimum": 0, "maximum": 10},
                    "timeoutSeconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 86400},
                    "onFailure": {"enum": ["stop", "continue", "retry"]},
                },
            }
        },
    }
    return Model("job_template", doc)


def user_profile() -> Model:
    schemas = {
        "UserProfile": {
            "type": "object",
            "required": ["email", "displayName", "locale"],
            "properties": {
                "email": {"type": S, "format": "email"},
                "displayName": {"type": S, "minLength": 1, "maxLength": 50},
                "locale": {"enum": ["en", "de", "fr", "hi", "ja"]},
                "birthDate": {"type": S, "format": "date"},
                "address": {"anyOf": [{"type": "null"}, {"$ref": "#/components/schemas/Address"}]},
                "roles": {"type": "array", "items": {"enum": ["viewer", "editor", "admin"]}, "uniqueItems": True, "minItems": 1},
                "notifications": {
                    "type": "object",
                    "properties": {
                        "email": {"type": "boolean"},
                        "digestHours": {"type": "integer", "minimum": 1, "maximum": 168},
                    },
                    "additionalProperties": False,
                },
                "nickname": {"type": [S, "null"], "maxLength": 20},
            },
        },
        "Address": {
            "type": "object",
            "required": ["city", "country"],
            "properties": {
                "street": {"type": S, "maxLength": 80},
                "city": {"type": S, "minLength": 1},
                "country": {"type": S, "pattern": "^[A-Z]{2}$"},
            },
        },
    }
    return _openapi("user_profile", schemas, "UserProfile")


def geo_layer() -> Model:
    doc = {
        "$schema": JSON_SCHEMA_2020,
        "title": "Map layer",
        "type": "object",
        "required": ["name", "crs", "source"],
        "properties": {
            "name": {"type": S, "minLength": 1, "maxLength": 64},
            "crs": {"type": S, "pattern": "^EPSG:\\d{4,5}$"},
            "bbox": {"type": "array", "items": {"type": "number", "minimum": -180, "maximum": 180}, "minItems": 4, "maxItems": 4},
            "geometryType": {"enum": ["point", "line", "polygon"]},
            "source": {
                "oneOf": [
                    {"title": "Remote", "type": "object", "required": ["url"],
                     "properties": {"url": {"type": S, "format": "uri"}, "refreshMinutes": {"type": "integer", "minimum": 1}}},
                    {"title": "Inline", "type": "object", "required": ["features"],
                     "properties": {"features": {"type": "integer", "minimum": 0}, "checksum": {"type": S, "maxLength": 64}}},
                ]
            },
            "style": {
                "type": "object",
                "properties": {
                    "color": {"type": S, "pattern": "^#[0-9a-fA-F]{6}$"},
                    "opacity": {"type": "number", "minimum": 0, "maximum": 1},
                    "lineWidth": {"type": "number", "minimum": 0.1, "maximum": 20},
                },
            },
            "visible": {"type": "boolean"},
            "attribution": {"type": S, "maxLength": 200},
        },
    }
    return Model("geo_layer", doc)


def pipeline_spec() -> Model:
    schemas = {
        "PipelineSpec": {
            "type": "object",
            "required": ["name", "version", "stages"],
            "properties": {
                "name": {"type": S, "pattern": "^[a-z0-9-]+$", "maxLength": 40},
                "version": {"type": S, "pattern": "^\\d+\\.\\d+\\.\\d+$"},
                "kind": {"const": "pipeline"},
                "stages": {"type": "array", "minItems": 1, "items": {"$ref": "#/components/schemas/Stage"}},
                "env": {"type": "object", "additionalProperties": {"type": S, "maxLength": 100}},
                "concurrency": {"type": "integer", "minimum": 1, "maximum": 64},
                "notify": {
                    "oneOf": [
                        {"title": "Email", "type": "object", "required": ["address"],
                         "properties": {"address": {"type": S, "format": "email"}}, "additionalProperties": False},
                        {"title": "Webhook", "type": "object", "required": ["endpoint"],
                         "properties": {"endpoint": {"type": S, "format": "uri"}, "secretName": {"type": S, "minLength": 1}},
                         "additionalProperties": False},
                    ]
                },
            },
        },
        "Stage": {
            "type": "object",
            "required": ["name", "action"],
            "properties": {
                "name": {"type": S, "minLength": 1, "maxLength": 40},
                "action": {"enum": ["build", "test", "package", "deploy"]},
                "manualApproval": {"type": "boolean"},
                "timeoutMinutes": {"type": "integer", "minimum": 1, "maximum": 720},
            },
        },
    }
    return _openapi("pipeline_spec", schemas, "PipelineSpec")


DOMAINS = {
    "inventory_item": inventory_item,
    "device_config": device_config,
    "job_template": job_template,
    "user_profile": user_profile,
    "geo_layer": geo_layer,
    "pipeline_spec": pipeline_spec,
}
