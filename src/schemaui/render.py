"""Static HTML renderer for a form model and its state. Output is accessible markup with no scripts or styles."""

from __future__ import annotations

import json
import re
from html import escape
from typing import Any

from .formats import HTML_INPUT_TYPE
from .uimodel import Node, empty_state

ERROR_TEXT = {
    "required": "This field is required.",
    "type": "The value has the wrong type.",
    "parse": "Enter a valid value.",
    "minLength": "The value is too short.",
    "maxLength": "The value is too long.",
    "pattern": "The value does not match the required pattern.",
    "format": "The value does not match the required format.",
    "minimum": "The value is below the minimum.",
    "maximum": "The value is above the maximum.",
    "exclusiveMinimum": "The value must be greater than the lower bound.",
    "exclusiveMaximum": "The value must be less than the upper bound.",
    "multipleOf": "The value is not a valid multiple.",
    "enum": "Choose one of the listed values.",
    "const": "The value is fixed.",
    "minItems": "Too few items.",
    "maxItems": "Too many items.",
    "uniqueItems": "Items must be unique.",
    "additionalProperties": "This property is not allowed.",
    "oneOf": "The value must match exactly one option.",
    "anyOf": "The value must match at least one option.",
    "key": "Enter a key.",
}


def dpath(path: tuple) -> str:
    return ".".join(str(p) for p in path)


def dom_id(path: tuple, suffix: str = "") -> str:
    base = "f-" + "-".join(re.sub(r"\W", "_", str(p)) for p in path) if path else "f-root"
    return base + suffix


def hint_text(n: Node) -> str:
    parts = []
    if n.help:
        parts.append(n.help)
    c = n.c
    if "minimum" in c:
        parts.append(f"Minimum {c['minimum']}.")
    if "maximum" in c:
        parts.append(f"Maximum {c['maximum']}.")
    if "exclusiveMinimum" in c:
        parts.append(f"Greater than {c['exclusiveMinimum']}.")
    if "exclusiveMaximum" in c:
        parts.append(f"Less than {c['exclusiveMaximum']}.")
    if "multipleOf" in c:
        parts.append(f"Multiple of {c['multipleOf']}.")
    if "minLength" in c:
        parts.append(f"At least {c['minLength']} characters.")
    if "maxLength" in c:
        parts.append(f"At most {c['maxLength']} characters.")
    if "pattern" in c:
        parts.append(f"Pattern {c['pattern']}.")
    if "format" in c:
        parts.append(f"Format {c['format']}.")
    if "minItems" in c:
        parts.append(f"At least {c['minItems']} items.")
    if "maxItems" in c:
        parts.append(f"At most {c['maxItems']} items.")
    if c.get("uniqueItems"):
        parts.append("Items must be unique.")
    if n.kind == "raw":
        parts.append("Enter JSON.")
    return " ".join(parts)


class Renderer:
    def __init__(self, errors: list | None = None):
        self.errmap: dict[tuple, list[str]] = {}
        for p, code in errors or []:
            self.errmap.setdefault(tuple(p), []).append(code)

    def _attrs(self, n: Node, path: tuple, extra: dict | None = None, group: bool = False, sfx: str = "") -> str:
        i = dom_id(path, sfx)
        a: dict[str, Any] = {"id": i}
        if not sfx:
            a["data-path"] = dpath(path)
        desc = []
        if hint_text(n):
            desc.append(i + "-hint")
        errs = self.errmap.get(path)
        if errs:
            desc.append(i + "-err")
            if not group:
                a["aria-invalid"] = "true"
        if desc:
            a["aria-describedby"] = " ".join(desc)
        if n.required:
            if group:
                a["aria-required"] = "true"
            else:
                a["required"] = None
        a.update(extra or {})
        return " ".join(k if v is None else f'{k}="{escape(str(v), quote=True)}"' for k, v in a.items())

    def _notes(self, n: Node, path: tuple, sfx: str = "") -> str:
        i = dom_id(path, sfx)
        out = ""
        h = hint_text(n)
        if h:
            out += f'<span id="{i}-hint" class="hint">{escape(h)}</span>'
        errs = self.errmap.get(path)
        if errs:
            msg = " ".join(ERROR_TEXT.get(e, "Invalid value.") for e in errs)
            out += f'<span id="{i}-err" class="error" role="alert">{escape(msg)}</span>'
        return out

    def _label(self, n: Node, path: tuple) -> str:
        text = escape(n.label) + (" (required)" if n.required else "")
        return f'<label for="{dom_id(path)}">{text}</label>'

    def render(self, n: Node, state: Any, path: tuple = (), top: bool = False) -> str:
        if n.nullable:
            inner = state["s"] if isinstance(state, dict) and "s" in state else state
            nid = dom_id(path, "-null")
            checked = " checked" if isinstance(state, dict) and state.get("null") else ""
            box = f'<div class="null-toggle"><input type="checkbox" id="{nid}"{checked}><label for="{nid}">Set {escape(n.label)} to null</label></div>'
            return f'<div class="nullable">{self._render(n, inner, path, top)}{box}</div>'
        return self._render(n, state, path, top)

    def _render(self, n: Node, state: Any, path: tuple, top: bool) -> str:
        k = n.kind
        i = dom_id(path)
        if k in ("text", "string", "number", "integer", "const", "null"):
            val = "" if state is None or isinstance(state, (dict, list)) else str(state)
            extra: dict[str, Any] = {"name": dpath(path), "value": val}
            if k in ("text", "string"):
                extra["type"] = HTML_INPUT_TYPE.get(n.c.get("format", ""), "text")
                for src, dst in (("minLength", "minlength"), ("maxLength", "maxlength"), ("pattern", "pattern")):
                    if src in n.c:
                        extra[dst] = n.c[src]
            elif k in ("number", "integer"):
                extra["type"] = "number"
                extra["step"] = "1" if k == "integer" else "any"
                if "minimum" in n.c:
                    extra["min"] = n.c["minimum"]
                if "maximum" in n.c:
                    extra["max"] = n.c["maximum"]
            else:
                extra["type"] = "text"
                extra["readonly"] = None
                extra["value"] = "null" if k == "null" else json.dumps(n.const)
            return f'<div class="field">{self._label(n, path)}<input {self._attrs(n, path, extra)}>{self._notes(n, path)}</div>'
        if k == "raw":
            val = "" if state in (None, "") else str(state)
            return (f'<div class="field">{self._label(n, path)}<textarea {self._attrs(n, path, {"name": dpath(path)})}>'
                    f"{escape(val)}</textarea>{self._notes(n, path)}</div>")
        if k == "boolean" or (k == "enum" and len(n.options or []) <= 4):
            opts = ["true", "false"] if k == "boolean" else [json.dumps(o) if not isinstance(o, str) else o for o in n.options]
            rows = ""
            for j, o in enumerate(opts):
                rid = f"{i}-opt{j}"
                sel = state == o if k == "boolean" else state == str(j)
                rows += (f'<div class="radio"><input type="radio" id="{rid}" name="{escape(dpath(path))}" value="{escape(o)}"'
                         f'{" checked" if sel else ""}><label for="{rid}">{escape(o)}</label></div>')
            legend = escape(n.label) + (" (required)" if n.required else "")
            return (f'<fieldset role="radiogroup" {self._attrs(n, path, group=True)}><legend>{legend}</legend>{rows}'
                    f"{self._notes(n, path)}</fieldset>")
        if k == "enum":
            opts = "".join(
                f'<option value="{j}"{" selected" if state == str(j) else ""}>{escape(o if isinstance(o, str) else json.dumps(o))}</option>'
                for j, o in enumerate(n.options)
            )
            return (f'<div class="field">{self._label(n, path)}<select {self._attrs(n, path, {"name": dpath(path)})}>'
                    f'<option value="">Choose</option>{opts}</select>{self._notes(n, path)}</div>')
        if k == "object":
            st = state if isinstance(state, dict) and "f" in state else empty_state(n)
            body = "".join(self.render(c, st["f"].get(c.key), path + (c.key,)) for c in n.children)
            if top:
                return body
            legend = escape(n.label) + (" (required)" if n.required else "")
            return f'<fieldset {self._attrs(n, path, group=True)}><legend>{legend}</legend>{body}{self._notes(n, path)}</fieldset>'
        if k in ("array", "map"):
            items = state if isinstance(state, list) else []
            rows = ""
            for j, st in enumerate(items):
                ipath = path + (j,)
                if k == "array":
                    inner = self.render(n.item, st, ipath)
                    name = f"{n.label} item {j + 1}"
                else:
                    kid = dom_id(ipath, "-key")
                    inner = (f'<div class="field"><label for="{kid}">{escape(n.label)} key {j + 1}</label>'
                             f'<input type="text" id="{kid}" name="{escape(dpath(ipath))}.key" value="{escape(str(st[0]))}"></div>'
                             + self.render(n.item, st[1], ipath))
                    name = f"{n.label} entry {j + 1}"
                rows += (f"<li>{inner}<button type=\"button\">Remove {escape(name)}</button></li>")
            legend = escape(n.label) + (" (required)" if n.required else "")
            add = f'<button type="button">Add {escape(n.label)} {"item" if k == "array" else "entry"}</button>'
            return (f'<fieldset {self._attrs(n, path, group=True)}><legend>{legend}</legend><ul>{rows}</ul>{add}'
                    f"{self._notes(n, path)}</fieldset>")
        if k == "choice":
            st = state if isinstance(state, dict) and "b" in state else empty_state(n)
            sid = dom_id(path, "-branch")
            opts = "".join(
                f'<option value="{j}"{" selected" if st["b"] == j else ""}>{escape(c.label)}</option>' for j, c in enumerate(n.children)
            )
            legend = escape(n.label) + (" (required)" if n.required else "")
            return (f'<fieldset {self._attrs(n, path, group=True, sfx="-choice")}><legend>{legend}</legend>'
                    f'<div class="field"><label for="{sid}">{escape(n.label)} type</label><select id="{sid}">{opts}</select></div>'
                    f"{self.render(n.children[st['b']], st['s'], path)}{self._notes(n, path, '-choice')}</fieldset>")
        raise ValueError(k)


def render_form(root: Node, state: Any, errors: list | None = None, title: str | None = None) -> str:
    r = Renderer(errors)
    title = title or root.label or "Form"
    summary = ""
    if errors:
        items = "".join(f"<li>{escape(dpath(p) or 'form')}: {escape(ERROR_TEXT.get(c, 'Invalid value.'))}</li>" for p, c in errors)
        summary = f'<div role="alert" id="error-summary"><ul>{items}</ul></div>'
    body = r.render(root, state, (), top=True)
    return (f'<form aria-labelledby="form-title"><h1 id="form-title">{escape(title)}</h1>{summary}{body}'
            f'<button type="submit">Save</button></form>')
