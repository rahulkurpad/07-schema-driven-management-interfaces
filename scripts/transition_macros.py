"""Macros and tables for the transition replay, called by make_macros.py with its macro helpers."""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
GEN = ROOT / "paper" / "generated"
GEN_LABEL = {"rjsf": "rjsf", "jsoneditor": "JSON Editor"}
CELLS = (("own_old", "old rec., old form"), ("cross_backward", "old rec., new form"), ("own_new", "new rec., new form"),
         ("cross_forward", "new rec., old form"))
RATES = ("exact", "silent_loss", "altered", "rejected_valid", "not_entered", "stored_invalid", "altered_to_valid", "rejected_invalid")


def _rows(name: str) -> list[dict]:
    with open(RES / name) as f:
        return list(csv.DictReader(f))


def _pp(v: float) -> str:
    """Signed percentage points with one decimal; a value that rounds to zero prints as 0.0."""
    t = f"{100 * v:+.1f}"
    return "0.0" if t in ("+0.0", "-0.0") else t


def _p(v: float) -> str:
    return "--" if v != v else f"{100 * v:.1f}"


def transition_macros(mac, camel, num, pct, ci) -> None:
    st = json.loads((RES / "transition_stats.json").read_text())
    meta = json.loads((RES / "transition_meta.json").read_text())
    tr = st["transitions"]
    mac("TrTransitions", str(tr["total"]))
    mac("TrSchemas", str(tr["schemas"]))
    mac("TrVersions", str(tr["versions"]))
    mac("TrWithoutRecords", str(tr["without_records"]))
    for c, n in tr["change_class"].items():
        mac("Tr" + camel(c), str(n))
    for mode, d in st["records"].items():
        mac(f"Tr{camel(mode)}Records", num(sum(d.values())))
        for cls, n in d.items():
            mac(f"Tr{camel(mode)}{camel(cls)}", num(n))
    mac("TrPlanStepsTyped", num(st["plan_steps_typed"]))
    pv = st["plan_validators"]
    mac("TrStrictPairs", num(pv["pairs"]))
    mac("TrStrictRefOnly", num(pv["ref_only"]))
    mac("TrStrictStrictOnly", num(pv["strict_only"]))
    mac("TrStrictAgree", pct((pv["both_valid"] + pv["both_invalid"]) / pv["pairs"], 1))
    mac("TrStrictKeywords", ", ".join(f"\\texttt{{{k}}} ({v})" for k, v in pv["strict_keywords_on_ref_valid"].items()) or "none")
    for g in ("rjsf", "jsoneditor"):
        G = camel(g)
        mac(f"Tr{G}Supported", str(tr["supported"][g]))
        mac(f"Tr{G}SupportedWithRecords", str(tr["supported_with_records"][g]))
        mac(f"Tr{G}Unsupported", str(tr["total"] - tr["supported"][g]))
        mac(f"Tr{G}UnsupportedSchemas", str(len(tr["unsupported_schemas"][g])))
        mac(f"Tr{G}UnsupportedSchemaList", ", ".join(f"\\texttt{{{s}}}" for s in tr["unsupported_schemas"][g]))
        mac(f"Tr{G}VersionsRendered", str(tr["versions_rendered"][g]))
        for mode in ("load", "typed"):
            M = camel(mode)
            e = st["estimates"][f"{g}.{mode}"]
            mac(f"Tr{G}{M}Replays", num(st["replays"][f"{g}.{mode}"]))
            for cell, _ in CELLS:
                c = e[cell]
                C = camel(cell)
                for k in ("valid", "invalid", "runtime_failure", "timeout"):
                    mac(f"Tr{G}{M}{C}{camel(k)}N", num(c[k]))
                for k in RATES:
                    v = c[k]
                    mac(f"Tr{G}{M}{C}{camel(k)}", "--" if v[0] != v[0] else pct(v[0], 1))
                    mac(f"Tr{G}{M}{C}{camel(k)}CI", "--" if v[0] != v[0] else ci(v[1], v[2], 1))
            for d in ("backward", "forward"):
                f = e[f"migration_fail_{d}"]
                D = camel(d)
                mac(f"Tr{G}{M}Fail{D}Pairs", num(f["pairs"]))
                mac(f"Tr{G}{M}Fail{D}N", num(f["fail"]))
                mac(f"Tr{G}{M}Fix{D}N", num(f["fix"]))
                mac(f"Tr{G}{M}Fail{D}", "--" if f["rate"][0] != f["rate"][0] else pct(f["rate"][0], 1))
                mac(f"Tr{G}{M}Fail{D}CI", "--" if f["rate"][0] != f["rate"][0] else ci(f["rate"][1], f["rate"][2], 1))
                mac(f"Tr{G}{M}Fail{D}Schemas", str(f["schemas_with_fail"]))
                nc = e[f"migration_fail_{d}_no_change"]
                mac(f"Tr{G}{M}Fail{D}NoChangePairs", num(nc["pairs"]))
                mac(f"Tr{G}{M}Fail{D}NoChangeN", num(nc["fail"] + nc["fix"]))
            a = e["asymmetry_backward_minus_forward"]
            mac(f"Tr{G}{M}Asym", "--" if a[0] != a[0] else _pp(a[0]))
            mac(f"Tr{G}{M}AsymCI", "--" if a[0] != a[0] else f"{_pp(a[1])} to {_pp(a[2])}")
            for k in ("transitions_with_migration_fail", "transitions_observed", "trusted_events", "untrusted_events", "page_errors",
                      "select_steps", "compile_error_replays"):
                mac(f"Tr{G}{M}{camel(k)}", num(e[k]))
            mac(f"Tr{G}{M}CompileErrorSchemas", str(len(e["compile_error_schemas"])))
            for cell, _ in CELLS:
                c = e[cell]
                v = c["exact_compiled"]
                mac(f"Tr{G}{M}{camel(cell)}ValidCompiledN", num(c["valid_compiled"]))
                mac(f"Tr{G}{M}{camel(cell)}ExactCompiled", "--" if v[0] != v[0] else pct(v[0], 1))
                mac(f"Tr{G}{M}{camel(cell)}ExactCompiledCI", "--" if v[0] != v[0] else ci(v[1], v[2], 1))
    gm = meta["generators"]
    mac("TrChromiumVersion", gm["rjsf"]["load"]["browser"])
    mac("TrNodeVersion", gm["rjsf"]["load"]["node"].lstrip("v"))
    for k, v in meta["python"].items():
        mac("TrPy" + camel(k), v)
    for g in ("rjsf", "jsoneditor"):
        mac(f"Tr{camel(g)}RenderTimeouts", str(sum(1 for r in _rows("transition_render.csv") if r["generator"] == g and r["error"].startswith("timeout"))))
    ps = st["plan_standard"]
    mac("TrStandardPairs", num(ps["pairs"]))
    mac("TrStandardRefOnly", num(ps["ref_only"]))
    mac("TrStandardStandardOnly", num(ps["standard_only"]))
    mac("TrStandardAgree", pct((ps["both_valid"] + ps["both_invalid"]) / ps["pairs"], 1))
    mac("TrStandardKeywords", ", ".join(f"\\texttt{{{k}}} ({v})" for k, v in ps["standard_keywords_on_ref_valid"].items()) or "none")
    for g in ("rjsf", "jsoneditor"):
        for lim, n in tr["render_limitations"][g].items():
            mac(f"Tr{camel(g)}Limit{camel(lim)}", num(n))
        for lim, n in tr["unsupported_transitions_by_limitation"][g].items():
            mac(f"Tr{camel(g)}UnsupportedBy{camel(lim)}", num(n))
    causes: dict[str, int] = {}
    for r in _rows("raw_transitions.csv"):
        if r["cause"]:
            key = f"TrCause{camel(r['generator'])}{camel(r['mode'])}{camel(r['cause'])}"
            causes[key] = causes.get(key, 0) + 1
    for k, n in sorted(causes.items()):
        mac(k, num(n))

    out = []
    for g in ("rjsf", "jsoneditor"):
        for mode in ("load", "typed"):
            e = st["estimates"][f"{g}.{mode}"]
            for i, (cell, label) in enumerate(CELLS):
                c = e[cell]
                lead = f"{GEN_LABEL[g]}, {mode}" if i == 0 else ""
                out.append(" & ".join([lead, label, num(c["valid"]), _p(c["exact"][0]), _p(c["altered"][0]), _p(c["silent_loss"][0]),
                                       _p(c["rejected_valid"][0]), _p(c["not_entered"][0]), num(c["invalid"]), _p(c["stored_invalid"][0]),
                                       _p(c["altered_to_valid"][0]), num(c["runtime_failure"] + c["timeout"])]) + " \\\\")
            out.append("\\midrule")
    (GEN / "tab_transitions.tex").write_text("\n".join(out[:-1]) + "\n\\bottomrule\n")

    out = []
    for g in ("rjsf", "jsoneditor"):
        for mode in ("load", "typed"):
            e = st["estimates"][f"{g}.{mode}"]
            cells = [f"{GEN_LABEL[g]}, {mode}"]
            for d in ("backward", "forward"):
                f = e[f"migration_fail_{d}"]
                r = f["rate"]
                cells += [num(f["pairs"]), num(f["fail"]), "--" if r[0] != r[0] else f"{100 * r[0]:.1f} [{100 * r[1]:.1f}, {100 * r[2]:.1f}]"]
            a = e["asymmetry_backward_minus_forward"]
            cells.append("--" if a[0] != a[0] else f"{_pp(a[0])} [{_pp(a[1])}, {_pp(a[2])}]")
            out.append(" & ".join(cells) + " \\\\")
    (GEN / "tab_transition_pairs.tex").write_text("\n".join(out) + "\n\\bottomrule\n")

    sup = _rows("transition_support.csv")
    raw = [r for r in _rows("raw_transitions.csv") if r["mode"] == "load"]
    out = []
    for schema in sorted({r["schema"] for r in sup}):
        cells = [f"\\texttt{{{schema}}}", str(sum(1 for r in sup if r["schema"] == schema and r["generator"] == "rjsf"))]
        for g in ("rjsf", "jsoneditor"):
            cells.append(str(sum(int(r["supported"]) for r in sup if r["schema"] == schema and r["generator"] == g)))
            rs = [r for r in raw if r["schema"] == schema and r["generator"] == g and r["outcome"] not in ("runtime_failure", "timeout")]
            valid = [r for r in rs if r["ref_form"] == "1"]
            invalid = [r for r in rs if r["ref_form"] == "0"]
            cells.append(f"{100 * sum(r['outcome'] == 'exact' for r in valid) / len(valid):.0f}" if valid else "--")
            cells.append(f"{sum(r['outcome'] in ('stored_invalid', 'altered_to_valid') for r in invalid)}/{len(invalid)}" if invalid else "--")
        out.append(" & ".join(cells) + " \\\\")
    (GEN / "tab_transition_schema.tex").write_text("\n".join(out) + "\n\\bottomrule\n")

    names = {"ref_form": "reference", "strict_form": "strict2020", "standard_form": "standard", "gen_validator_ok": "native"}
    out = []
    for r in _rows("transition_validators.csv"):
        out.append(f"{GEN_LABEL[r['generator']]} & {names[r['first']]} / {names[r['second']]} & {num(int(r['n']))} & "
                   f"{num(int(r['first_only']))} & {num(int(r['second_only']))} & {100 * float(r['agree']):.1f}" + " \\\\")
    (GEN / "tab_transition_validators.tex").write_text("\n".join(out) + "\n\\bottomrule\n")
