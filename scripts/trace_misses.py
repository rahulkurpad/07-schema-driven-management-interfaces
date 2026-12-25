"""Trace two kinds of miss to a cause: stored invalid input at the full level for format mutants, and the markup check for required state.

Writes results/trace_misses.json. Both traces re-derive instances from the same seeds as the experiment.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from jsonschema.exceptions import best_match  # noqa: E402

from schemaui.markup import covered_required_paths, inject_defect, parse, truth_checks  # noqa: E402
from schemaui.corpus import load_units  # noqa: E402
from schemaui.experiment import N_INVALID, N_VALID, ref_valid  # noqa: E402
from schemaui.instances import mutants, valid_instances  # noqa: E402
from schemaui.refs import validator_for_model  # noqa: E402
from schemaui.render import render_form  # noqa: E402
from schemaui.uimodel import compile_ui, fill, submit  # noqa: E402


def format_misses() -> list[dict]:
    out = []
    for u in load_units(singles=False, public=False):
        if u.study != "chain":
            continue
        for k, m in enumerate(u.versions):
            seed = f"{u.study}:{u.name}:v{k}"
            valid, _ = valid_instances(m, N_VALID, seed)
            bad = mutants(m, valid, N_INVALID, seed)
            root, _ = compile_ui(m, "full")
            for inst, kw in bad:
                if kw != "format":
                    continue
                value, errs = submit(root, inst)
                if errs or ref_valid(m, value) != 0:
                    continue
                v = validator_for_model(m)
                inst_err = best_match(list(v.iter_errors(inst)))
                stored_err = best_match(list(v.iter_errors(value)))
                dropped = sorted(set(map(str, _paths(inst))) - set(map(str, _paths(value))))
                out.append({
                    "unit": u.name, "step": k, "instance_error": inst_err.validator, "instance_path": [str(p) for p in inst_err.absolute_path],
                    "instance_value": inst_err.instance, "stored_error": stored_err.validator, "stored_message": stored_err.message[:100],
                    "dropped_paths": dropped,
                })
    return out


def _paths(v, prefix=()):
    if isinstance(v, dict):
        for k, x in v.items():
            yield prefix + (k,)
            yield from _paths(x, prefix + (k,))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _paths(x, prefix + (i,))


def required_misses() -> dict:
    units = [u for u in load_units(singles=False, public=False)]
    forms = [(u.name, k, u.versions[k]) for u in units[::6] for k in (0, len(u.versions) - 1)]
    applicable = hit = 0
    misses = []
    for name, k, model in forms:
        valid, _ = valid_instances(model, 3, f"sens:{name}:{k}")
        if not valid:
            continue
        root, _ = compile_ui(model, "full")
        tstate = fill(root, valid[0])
        html = render_form(root, tstate)
        broken = inject_defect(html, "drop-required")
        if broken == html:
            continue
        base = truth_checks(root, tstate, parse(html))["required"]
        after = truth_checks(root, tstate, parse(broken))["required"]
        if base[1] == 0:
            continue
        applicable += 1
        if after[0] < base[0]:
            hit += 1
            continue
        i = html.find(" required")
        tag_start = html.rfind("<", 0, i)
        m = re.search(r'data-path="([^"]*)"', html[tag_start:i + 1])
        path = m.group(1) if m else None
        covered = set(covered_required_paths(root, tstate))
        misses.append({"unit": name, "step": k, "dropped_control": path, "control_inspected_by_check": path in covered,
                       "covered_required_controls": len(covered)})
    return {"applicable_forms": applicable, "detected": hit, "misses": misses}


def _schemas(doc):
    stack = [doc]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            yield x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def _diff(a, b, path=()):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in set(a) | set(b):
            if k not in a:
                yield path + (k,), b[k]
            elif k in b:
                yield from _diff(a[k], b[k], path + (k,))
    elif isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from _diff(x, y, path + (i,))


def rjsf_alterations() -> dict:
    """Why rjsf rejects or changes valid instances: it materialises defaults, const values and fixed-length arrays into the form state."""
    from collections import Counter

    from schemaui.baseline import _call, js_norm, schema_for, worker_available

    if not worker_available():
        return {}
    causes: Counter = Counter()
    total = rejected = altered = 0
    for u in load_units(singles=False, public=False):
        if u.study != "chain":
            continue
        for k, m in enumerate(u.versions):
            valid, _ = valid_instances(m, N_VALID, f"{u.study}:{u.name}:v{k}")
            reply = _call({"id": k, "schema": schema_for(m), "instances": valid, "render": None})
            props = [x for x in _schemas(m.doc)]
            for inst, res in zip(valid, reply["results"]):
                total += 1
                value = js_norm(res["value"])
                added = list(_diff(js_norm(inst), value))
                if res["errors"]:
                    rejected += 1
                elif added:
                    altered += 1
                else:
                    continue
                for path, val in added:
                    key = str(path[-1])
                    if isinstance(val, list) and val and all(v is None for v in val):
                        causes["fixed-length array padded with null"] += 1
                    elif any(isinstance(x.get("properties"), dict) and key in x["properties"] and isinstance(x["properties"][key], dict)
                             and x["properties"][key].get("const") == val for x in props if isinstance(x, dict)):
                        causes["const value added"] += 1
                    elif any(isinstance(x.get("properties"), dict) and key in x["properties"] and isinstance(x["properties"][key], dict)
                             and x["properties"][key].get("default") == val for x in props if isinstance(x, dict)):
                        causes["default value added"] += 1
                    else:
                        causes["other"] += 1
    return {"valid_instances": total, "rejected": rejected, "accepted_but_changed": altered, "added_keys_by_cause": dict(causes.most_common())}


def rjsf_dangling() -> dict:
    """Count aria-describedby tokens in rjsf markup that point to an id the markup does not contain (every tenth chain, version 0)."""
    from collections import Counter

    from schemaui.baseline import _call, schema_for, worker_available

    if not worker_available():
        return {}
    kinds: Counter = Counter()
    total = dangling = forms = 0
    for u in [u for u in load_units(singles=False, public=False) if u.study == "chain"][::10]:
        m = u.versions[0]
        valid, _ = valid_instances(m, 1, f"trace:{u.name}")
        html = _call({"id": 1, "schema": schema_for(m), "instances": [], "render": valid[0]})["html"]
        ids = set(re.findall(r' id="([^"]+)"', html))
        forms += 1
        for d in re.findall(r'aria-describedby="([^"]*)"', html):
            for t in d.split():
                total += 1
                if t not in ids:
                    dangling += 1
                    kinds[t.rsplit("__", 1)[-1]] += 1
    return {"forms": forms, "describedby_tokens": total, "dangling": dangling, "dangling_by_suffix": dict(kinds)}


def main() -> None:
    fm = format_misses()
    rm = required_misses()
    ra = rjsf_alterations()
    out = {"format": {"count": len(fm), "all_dependentRequired": all(x["stored_error"] == "dependentRequired" for x in fm),
                      "all_empty_string": all(x["instance_value"] == "" for x in fm), "cases": fm},
           "required": rm, "rjsf": ra, "rjsf_markup": rjsf_dangling()}
    (ROOT / "results" / "trace_misses.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "cases" and kk != "misses"} for k, v in out.items()}))


if __name__ == "__main__":
    main()
