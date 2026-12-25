"""Experiment harness: evaluate generated and frozen interfaces on schema version sequences.

A unit is an ordered list of schema versions (an evolution chain, a single-operator pair, or snapshots of a
public schema). For every version the harness samples valid and single-fault invalid instances, evaluates
every interface level plus two maintenance baselines, runs the markup checks, and compares predicted and
observed compatibility between consecutive versions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import referencing.exceptions

from .markup import error_checks, parse, structural_checks, truth_checks
from .diff import classify, ui_edit_count
from .instances import mutants, optional_positions, valid_instances
from .refs import Model, validator_for_model
from .render import render_form
from .schema_util import jeq, keyword_inventory
from .uimodel import LEVEL_ORDER, Node, compile_ui, fill, submit, ui_stats

N_VALID = 30
N_INVALID = 30
N_EXTRA = 15
N_MARKUP_ERRORS = 3
MAINTENANCE = ("frozen", "lag3")
UI_NAMES = LEVEL_ORDER + list(MAINTENANCE)


@dataclass
class Unit:
    study: str
    name: str
    versions: list[Model]
    ops: list[str | None]
    families: list[str | None]
    markup: bool = True


def ref_valid(model: Model, value: Any) -> int:
    try:
        return int(validator_for_model(model).is_valid(value))
    except referencing.exceptions.Unresolvable:
        return -1


def outcome(root: Node, model: Model, inst: Any) -> dict[str, int]:
    value, errs = submit(root, inst)
    acc = not errs
    return {
        "accepted": int(acc),
        "equal": int(acc and jeq(value, inst)),
        "sub_ref_ok": ref_valid(model, value) if acc else -1,
        "n_err": len(errs),
    }


def _uis(versions: list[Model], k: int, study: str, roots: dict[tuple[int, str], Node]) -> dict[str, Node]:
    out = {lvl: roots[(k, lvl)] for lvl in LEVEL_ORDER}
    if k >= 1:
        out["frozen"] = roots[(0, "full")]
        if study == "chain":
            out["lag3"] = roots[(3 * (k // 3), "full")]
    return out


def run_unit(unit: Unit, n_valid: int = N_VALID, n_invalid: int = N_INVALID) -> dict[str, list[dict]]:
    rows: list[dict] = []
    markup_rows: list[dict] = []
    cov_rows: list[dict] = []
    gen_rows: list[dict] = []
    compat_rows: list[dict] = []
    exercise_rows: list[dict] = []
    vs = unit.versions
    roots: dict[tuple[int, str], Node] = {}
    for k, m in enumerate(vs):
        for lvl in LEVEL_ORDER:
            root, comp = compile_ui(m, lvl)
            roots[(k, lvl)] = root
            st = ui_stats(root, comp)
            reasons = st.pop("raw_reasons")
            cov_rows.append({"study": unit.study, "unit": unit.name, "step": k, "ui": lvl, **st,
                             "raw_reasons": json.dumps(reasons, sort_keys=True)})
    valid_sets: list[list] = []
    extra_sets: list[list] = []
    invalid_sets: list[list[tuple[Any, str]]] = []
    for k, m in enumerate(vs):
        seed = f"{unit.study}:{unit.name}:v{k}"
        valid, gst = valid_instances(m, n_valid, seed)
        bad = mutants(m, valid, n_invalid, seed)
        valid_sets.append(valid)
        invalid_sets.append(bad)
        extras, _ = valid_instances(m, N_EXTRA, seed + ":x", extra_p=0.5)
        extra_sets.append([x for x in extras if "x_extra" in json.dumps(x)])
        gen_rows.append({"study": unit.study, "unit": unit.name, "step": k, "attempts": gst.attempts, "kept": gst.kept,
                         "gen_fail": gst.gen_fail, "ref_error": gst.ref_error, "invalid": gst.invalid,
                         "mutants": len(bad), "fail_reasons": json.dumps(gst.reasons, sort_keys=True),
                         "invalid_reasons": json.dumps(gst.invalid_reasons, sort_keys=True)})
        exercise_rows.append(_exercise(unit, k, m, gst, bad))
    for k, m in enumerate(vs):
        uis = _uis(vs, k, unit.study, roots)
        batches: list[tuple[str, list[tuple[Any, str]]]] = [("valid", [(x, "") for x in valid_sets[k]]), ("invalid", invalid_sets[k]),
                                                   ("valid_extra", [(x, "") for x in extra_sets[k]])]
        if k >= 1:
            batches.append(("migrated", [(x, "") for x in valid_sets[k - 1]]))
        for ui_name, root in uis.items():
            for kind, items in batches:
                for inst, kw in items:
                    rv = ref_valid(m, inst)
                    if rv < 0:
                        continue
                    o = outcome(root, m, inst)
                    rows.append({"study": unit.study, "unit": unit.name, "step": k, "ui": ui_name, "inst": kind, "kw": kw,
                                 "ref_ok": rv, **o})
        if unit.markup and valid_sets[k]:
            markup_rows += _markup_version(unit, k, m, uis, roots[(k, "full")], valid_sets[k][0], invalid_sets[k])
        if k >= 1:
            compat_rows.append(_compat(unit, k, vs, roots, valid_sets, n_valid))
    return {"instances": rows, "markup": markup_rows, "coverage": cov_rows, "generation": gen_rows, "compat": compat_rows,
            "exercise": exercise_rows}


def _exercise(unit: Unit, k: int, m: Model, gst, bad: list) -> dict:
    """What the sampled valid instances and single-fault mutants of one version actually reach in the schema."""
    inv = keyword_inventory(m)
    hit = {kw for _, kw in bad}
    opt = optional_positions(m)
    seen = gst.optional_seen & opt.keys()
    omitted = [p for p in opt if p not in seen]
    exercised = {kw: n for kw, n in inv.items() if kw in hit}
    return {
        "study": unit.study, "unit": unit.name, "step": k,
        "opt_total": len(opt), "opt_seen": len(seen), "opt_omitted": len(omitted),
        "opt_omitted_deep": sum(1 for p in omitted if opt[p] >= 4),
        "kw_types": len(inv), "kw_types_exercised": len(exercised),
        "kw_occ": sum(inv.values()), "kw_occ_exercised": sum(exercised.values()),
        "kw_unexercised": ";".join(sorted(set(inv) - hit)),
    }


def _markup_version(unit: Unit, k: int, m: Model, uis: dict[str, Node], truth: Node, inst: Any, bad: list) -> list[dict]:
    out = []
    tstate = fill(truth, inst)
    for ui_name, root in uis.items():
        html = render_form(root, fill(root, inst))
        el = parse(html)
        checks = {**structural_checks(el), **truth_checks(truth, tstate, el)}
        e_ok = e_tot = 0
        for b, _ in bad[:N_MARKUP_ERRORS]:
            _, errs = submit(root, b)
            if not errs:
                continue
            ehtml = render_form(root, fill(root, b), errs)
            ok, tot = error_checks(parse(ehtml), [p for p, _ in errs])
            e_ok += ok
            e_tot += tot
        checks["errors"] = (e_ok, e_tot)
        for name, (p, t) in checks.items():
            out.append({"study": unit.study, "unit": unit.name, "step": k, "ui": ui_name, "check": name, "passed": p, "total": t})
    return out


def _compat(unit: Unit, k: int, vs: list[Model], roots: dict, valid_sets: list[list], n_valid: int) -> dict:
    old, new = vs[k - 1], vs[k]
    pred = classify(old, new)
    surv_b = [ref_valid(new, x) for x in valid_sets[k - 1]]
    surv_b = [x for x in surv_b if x >= 0]
    surv_f = [ref_valid(old, x) for x in valid_sets[k]]
    surv_f = [x for x in surv_f if x >= 0]
    return {
        "study": unit.study, "unit": unit.name, "step": k, "op": unit.ops[k], "family": unit.families[k],
        "pred_backward": int(pred["backward_breaking"]), "pred_forward": int(pred["forward_breaking"]),
        "n_changes": pred["n_changes"], "n_annotation_changes": pred["n_annotation_changes"], "kinds": ";".join(pred["kinds"]),
        "back_n": len(surv_b), "back_ok": sum(surv_b), "fwd_n": len(surv_f), "fwd_ok": sum(surv_f),
        "ui_edits_full": ui_edit_count(roots[(k - 1, "full")], roots[(k, "full")]),
        "ui_edits_constrained": ui_edit_count(roots[(k - 1, "constrained")], roots[(k, "constrained")]),
        "ui_edits_typed": ui_edit_count(roots[(k - 1, "typed")], roots[(k, "typed")]),
    }
