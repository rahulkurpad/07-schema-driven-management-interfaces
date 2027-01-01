"""External baseline: react-jsonschema-form (rjsf) with the Ajv validator, run headless in Node.

rjsf is a widely used open-source form generator. It is run without a browser and without a network service:
a long-lived Node process (baselines/rjsf/worker.mjs) validates instances with rjsf's Ajv validator, computes the
form state with rjsf's getDefaultFormState, and renders the form to static HTML with react-dom/server.
Because there is no DOM, the baseline receives each instance as data and does not model typing into widgets.
The same worker also validates each raw instance with Ajv alone, which gives a second, independent validator verdict
for every instance (column ajv_ok) next to the Python reference validator (column ref_ok).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .markup import El, parse, structural_checks, truth_checks
from .experiment import N_EXTRA, N_INVALID, N_VALID, Unit, ref_valid
from .instances import mutants, valid_instances
from .refs import Model
from .schema_util import jeq
from .uimodel import compile_ui, fill

WORKER = Path(__file__).resolve().parent.parent.parent / "baselines" / "rjsf" / "worker.mjs"
UI = "rjsf"
_PROC: subprocess.Popen | None = None


def worker_available() -> bool:
    return WORKER.exists() and (WORKER.parent / "node_modules").is_dir()


def _call(req: dict) -> dict:
    global _PROC
    if _PROC is None or _PROC.poll() is not None:
        _PROC = subprocess.Popen(["node", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
    assert _PROC.stdin is not None and _PROC.stdout is not None
    _PROC.stdin.write(json.dumps(req) + "\n")
    _PROC.stdin.flush()
    return json.loads(_PROC.stdout.readline())


def js_norm(v: Any) -> Any:
    """Collapse integral floats to ints. JavaScript has one number type, so 12.0 returns from Node as 12."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: js_norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [js_norm(x) for x in v]
    return v


def schema_for(model: Model) -> dict:
    """The schema the worker receives: the version with its pinned external documents bundled in (schemaui.external)."""
    from .external import bundle
    return json.loads(json.dumps(bundle(model.reference_schema(), model.ext, model.name)))


def locate_by_id(root: El):
    ids = {e.attrs["id"]: e for e in root.walk() if "id" in e.attrs}

    def locate(path: tuple) -> list[El]:
        e = ids.get("root" + "".join("_" + str(p) for p in path))
        return [e] if e is not None else []

    return locate


def markup_rows(unit: Unit, k: int, model: Model, inst: Any, html: str) -> list[dict]:
    truth, _ = compile_ui(model, "full")
    el = parse(html)
    checks = {**structural_checks(el), **truth_checks(truth, fill(truth, inst), el, locate_by_id(el), skip_maps=True)}
    checks.pop("widget")
    return [{"study": unit.study, "unit": unit.name, "step": k, "ui": UI, "check": name, "passed": p, "total": t}
            for name, (p, t) in checks.items()]


def run_unit_baseline(unit: Unit) -> dict[str, list[dict]]:
    rows: list[dict] = []
    markup: list[dict] = []
    failures: list[dict] = []
    vs = unit.versions
    valid_sets, invalid_sets, extra_sets = [], [], []
    for k, m in enumerate(vs):
        seed = f"{unit.study}:{unit.name}:v{k}"
        valid, _ = valid_instances(m, N_VALID, seed)
        valid_sets.append(valid)
        invalid_sets.append(mutants(m, valid, N_INVALID, seed))
        extras, _ = valid_instances(m, N_EXTRA, seed + ":x", extra_p=0.5)
        extra_sets.append([x for x in extras if "x_extra" in json.dumps(x)])
    for k, m in enumerate(vs):
        batches: list[tuple[str, list[tuple[Any, str]]]] = [
            ("valid", [(x, "") for x in valid_sets[k]]), ("invalid", invalid_sets[k]),
            ("valid_extra", [(x, "") for x in extra_sets[k]])]
        if k >= 1:
            batches.append(("migrated", [(x, "") for x in valid_sets[k - 1]]))
        flat = [(kind, inst, kw) for kind, items in batches for inst, kw in items]
        render = valid_sets[k][0] if valid_sets[k] and unit.study == "chain" else None
        reply = _call({"id": k, "schema": schema_for(m), "instances": [x[1] for x in flat], "render": render})
        if "error" in reply:
            failures.append({"study": unit.study, "unit": unit.name, "step": k, "error": reply["error"]})
            continue
        for (kind, inst, kw), res in zip(flat, reply["results"]):
            rv = ref_valid(m, inst)
            if rv < 0:
                continue
            acc = res["errors"] == 0
            rows.append({"study": unit.study, "unit": unit.name, "step": k, "ui": UI, "inst": kind, "kw": kw, "ref_ok": rv,
                         "accepted": int(acc), "equal": int(acc and jeq(js_norm(res["value"]), js_norm(inst))),
                         "sub_ref_ok": ref_valid(m, res["value"]) if acc else -1, "n_err": res["errors"],
                         "ajv_ok": int(res["raw_errors"] == 0), "ajv_kw": res.get("raw_kw", ""), "draft": reply.get("draft", "")})
        if unit.study == "chain" and reply["html"] and valid_sets[k]:
            markup += markup_rows(unit, k, m, valid_sets[k][0], reply["html"])
    return {"instances": rows, "markup": markup, "failures": failures}
