"""Static structure and constraint-exposure checks on rendered form markup.

These checks inspect markup only. They cover accessible names, ids, grouping, required state, constraint exposure and
error association. They are not an accessibility evaluation: no keyboard operation, focus order, colour contrast, zoom or
assistive-technology output is tested, and no WCAG conformance is claimed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .formats import HTML_INPUT_TYPE
from .render import dpath
from .uimodel import Node

VOID = {"input", "br", "hr", "img", "meta", "link"}
CONTROLS = {"input", "select", "textarea"}


@dataclass
class El:
    tag: str
    attrs: dict
    parent: "El | None" = None
    children: list = field(default_factory=list)
    text: str = ""

    def all_text(self) -> str:
        return (self.text + "".join(c.all_text() for c in self.children)).strip()

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = El("root", {})
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        el = El(tag, {k: ("" if v is None else v) for k, v in attrs}, self.cur)
        self.cur.children.append(el)
        if tag not in VOID:
            self.cur = el

    def handle_endtag(self, tag):
        c = self.cur
        while c is not self.root and c.tag != tag:
            c = c.parent
        if c is not self.root:
            self.cur = c.parent

    def handle_data(self, data):
        self.cur.text += data


def parse(html: str) -> El:
    b = _Builder()
    b.feed(html)
    return b.root


def _ids(root: El) -> dict[str, El]:
    out: dict[str, El] = {}
    for e in root.walk():
        if "id" in e.attrs:
            out.setdefault(e.attrs["id"], e)
    return out


def _is_form_control(e: El) -> bool:
    if e.tag not in CONTROLS:
        return False
    return e.attrs.get("type") not in ("hidden", "submit", "button")


def accessible_name(e: El, ids: dict[str, El], labels_for: dict[str, list[El]]) -> str:
    if e.attrs.get("aria-label", "").strip():
        return e.attrs["aria-label"].strip()
    ref = e.attrs.get("aria-labelledby")
    if ref:
        txt = " ".join(ids[r].all_text() for r in ref.split() if r in ids).strip()
        if txt:
            return txt
    for lab in labels_for.get(e.attrs.get("id", ""), []):
        if lab.all_text():
            return lab.all_text()
    p = e.parent
    while p is not None:
        if p.tag == "label" and p.all_text():
            return p.all_text()
        p = p.parent
    return ""


def structural_checks(root: El) -> dict[str, tuple[int, int]]:
    """Return {check: (passed, total)} computed on the markup alone."""
    ids = _ids(root)
    all_ids = [e.attrs["id"] for e in root.walk() if "id" in e.attrs]
    labels_for: dict[str, list[El]] = {}
    for e in root.walk():
        if e.tag == "label" and "for" in e.attrs:
            labels_for.setdefault(e.attrs["for"], []).append(e)
    controls = [e for e in root.walk() if _is_form_control(e)]
    res: dict[str, tuple[int, int]] = {}
    res["name"] = (sum(1 for c in controls if accessible_name(c, ids, labels_for)), len(controls))
    refs = [lab.attrs["for"] for lab in root.walk() if lab.tag == "label" and "for" in lab.attrs]
    desc = [r for e in root.walk() for r in e.attrs.get("aria-describedby", "").split()]
    bad_ids = len(all_ids) - len(set(all_ids))
    bad_refs = sum(1 for r in refs + desc if r not in ids)
    total_ids = len(all_ids) + len(refs) + len(desc)
    res["ids"] = (total_ids - bad_ids - bad_refs, total_ids)
    fs = [e for e in root.walk() if e.tag == "fieldset"]
    ok = 0
    for f in fs:
        first = next((c for c in f.children if c.tag == "legend"), None)
        ok += bool(first and first.all_text())
    res["groups"] = (ok, len(fs))
    forms = [e for e in root.walk() if e.tag == "form"]
    buttons = [e for e in root.walk() if e.tag == "button"]
    form_ok = sum(1 for f in forms if f.attrs.get("aria-labelledby") in ids and ids[f.attrs["aria-labelledby"]].all_text())
    res["form"] = (form_ok + sum(1 for b in buttons if b.all_text() or b.attrs.get("aria-label", "").strip() or b.attrs.get("title", "").strip()), len(forms) + len(buttons))
    return res


def _by_path(root: El) -> dict[str, list[El]]:
    out: dict[str, list[El]] = {}
    for e in root.walk():
        if "data-path" in e.attrs:
            out.setdefault(e.attrs["data-path"], []).append(e)
    return out


def _widget(e: El) -> str:
    if e.tag == "fieldset":
        return "group"
    if e.tag == "select":
        return "select"
    if e.tag == "textarea":
        return "textarea"
    return "input:" + e.attrs.get("type", "text")


def expected_widget(n: Node) -> str:
    k = n.kind
    if k in ("number", "integer"):
        return "input:number"
    if k in ("boolean",) or (k == "enum" and len(n.options or []) <= 4):
        return "group"
    if k == "enum":
        return "select"
    if k == "raw":
        return "textarea"
    if k in ("string", "text"):
        return "input:" + HTML_INPUT_TYPE.get(n.c.get("format", ""), "text")
    return "input:text"


def truth_leaves(truth_root: Node, truth_state: object, skip_maps: bool = False) -> list[tuple[tuple, Node]]:
    """Leaf controls the reference model lists for a filled form: only leaves whose key is present in the state."""
    leaves: list[tuple[tuple, Node]] = []

    def visit(n: Node, path: tuple, state: object) -> None:
        if n.kind == "object":
            f = state["f"] if isinstance(state, dict) and "f" in state else {}
            for c in n.children:
                if c.key in f:
                    visit(c, path + (c.key,), f[c.key])
        elif n.kind == "array":
            for j, st in enumerate(state if isinstance(state, list) else []):
                visit(n.item, path + (j,), st)
        elif n.kind == "choice":
            if isinstance(state, dict) and "b" in state:
                visit(n.children[state["b"]], path, state["s"])
        elif n.kind == "map":
            if skip_maps:
                return
            for j, st in enumerate(state if isinstance(state, list) else []):
                visit(n.item, path + (j,), st[1])
        else:
            leaves.append((path, n))

    visit(truth_root, (), truth_state)
    return leaves


def truth_checks(truth_root: Node, truth_state: object, form_root: El, locate=None, skip_maps: bool = False) -> dict[str, tuple[int, int]]:
    """Compare a rendered form to what the reference model says each leaf control should expose.

    locate maps a leaf path to the elements of the form that carry it (default: data-path attribute). skip_maps drops
    leaves under map-valued properties, whose positions another generator may key differently.
    """
    leaves = [(dpath(p), n, p) for p, n in truth_leaves(truth_root, truth_state, skip_maps)]
    by = _by_path(form_root)
    ids = _ids(form_root)
    present = req_tot = req_ok = con_tot = con_ok = wid_ok = 0
    for p, n, raw_path in leaves:
        els = locate(raw_path) if locate is not None else by.get(p, [])
        ctrl = els[0] if els else None
        if ctrl is not None:
            present += 1
        if n.required:
            req_tot += 1
            if ctrl is not None and ("required" in ctrl.attrs or ctrl.attrs.get("aria-required") == "true"):
                req_ok += 1
        cons = {k: v for k, v in n.c.items() if k in ("minimum", "maximum", "minLength", "maxLength", "pattern", "format", "exclusiveMinimum", "exclusiveMaximum", "multipleOf")}
        if n.kind == "enum" and n.options:
            cons["enum"] = True
        for k, v in cons.items():
            con_tot += 1
            if ctrl is None:
                continue
            attr = {"minimum": "min", "maximum": "max", "minLength": "minlength", "maxLength": "maxlength", "pattern": "pattern"}.get(k)
            exposed = attr is not None and str(ctrl.attrs.get(attr)) == str(v)
            if not exposed and k == "format":
                exposed = _widget(ctrl) == expected_widget(n) and expected_widget(n) != "input:text"
            if not exposed and k == "enum":
                exposed = ctrl.tag in ("select", "fieldset")
            if not exposed:
                desc_ids = ctrl.attrs.get("aria-describedby", "").split()
                text = " ".join(ids[i].all_text() for i in desc_ids if i in ids)
                exposed = str(v) in text and k not in ("enum",)
            con_ok += bool(exposed)
        if ctrl is not None and _widget(ctrl) == expected_widget(n):
            wid_ok += 1
    n_leaves = len(leaves)
    return {
        "present": (present, n_leaves),
        "required": (req_ok, req_tot),
        "constraints": (con_ok, con_tot),
        "widget": (wid_ok, n_leaves),
    }


def covered_required_paths(truth_root: Node, truth_state: object) -> list[str]:
    """data-path values of required leaves that truth_checks inspects in a filled form."""
    return [dpath(p) for p, n in truth_leaves(truth_root, truth_state) if n.required]


def error_checks(form_root: El, error_paths: list[tuple]) -> tuple[int, int]:
    """Of the errors whose path has a control, count those announced with aria-invalid and a described message."""
    by = _by_path(form_root)
    ids = _ids(form_root)
    ok = tot = 0
    for p in error_paths:
        els = by.get(dpath(tuple(p)))
        if not els:
            continue
        tot += 1
        e = els[0]
        described = any(ids[i].attrs.get("role") == "alert" and ids[i].all_text() for i in e.attrs.get("aria-describedby", "").split() if i in ids)
        invalid = e.attrs.get("aria-invalid") == "true" or e.tag == "fieldset"
        ok += bool(described and invalid)
    return ok, tot


def inject_defect(html: str, kind: str, path: str | None = None) -> str:
    """Remove one structural feature from markup. Used to test that the checks detect real defects.

    For drop-required, path selects the control (its data-path value); without it the first required attribute is removed.
    """
    if kind == "drop-label":
        return re.sub(r"<label for=[^>]*>.*?</label>", "", html, count=1)
    if kind == "dup-id":
        return _dup_id(html)
    if kind == "drop-legend":
        return re.sub(r"<legend>.*?</legend>", "", html, count=1)
    if kind == "drop-describedby":
        return re.sub(r'(aria-invalid="true") aria-describedby="[^"]*"', r"\1", html, count=1)
    if kind == "drop-invalid":
        return re.sub(r' aria-invalid="true"', "", html, count=1)
    if kind == "drop-required":
        if path is not None:
            head = r'(<[a-z]+[^>]* data-path="' + re.escape(path) + r'"[^>]*?)'
            out = re.sub(head + r" required(?=[ >])", r"\1", html, count=1)
            if out == html:
                out = re.sub(head + r' aria-required="true"', r"\1", html, count=1)
            return out
        return re.sub(r" required(?=[ >])", "", html, count=1)
    if kind == "unname-form":
        return html.replace(' aria-labelledby="form-title"', "", 1)
    raise ValueError(kind)


def _dup_id(html: str) -> str:
    ids = re.findall(r'<input[^>]* id="([^"]+)"', html)
    if len(ids) < 2:
        return html
    return html.replace(f'id="{ids[1]}"', f'id="{ids[0]}"', 1)
