"""Macros and tables for the validation profiles, external references, the second classifier, the compose-spec corpus,
the second browser engine and the repeat run. Called by make_macros.py with its macro helpers."""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
GEN = ROOT / "paper" / "generated"
GEN_LABEL = {"rjsf": "rjsf", "jsoneditor": "JSON Editor"}
PROFILE_LABEL = {"six": "reference (six)", "standard": "standard", "strict2020": "strict2020", "rjsf": "rjsf native",
                 "jsoneditor": "JSON Editor native"}


def _rows(path: Path) -> list[dict]:
    with open(path) as f:
        return list(csv.DictReader(f))


def _tex(s: str) -> str:
    return (s.replace("\\", "\\textbackslash{}").replace("_", "\\_").replace("$", "\\$").replace("&", "\\&")
            .replace("#", "\\#").replace("%", "\\%").replace("^", "\\^{}").replace("{", "\\{").replace("}", "\\}"))


def profile_macros(mac, camel, num, pct, ci, prefix: str = "Prof", res: Path = RES, table: str | None = "tab_profiles.tex") -> None:
    p = json.loads((res / "validator_profiles.json").read_text())
    mac(f"{prefix}Pairs", num(p["pairs"]))
    for key, t in p["agreement"].items():
        a, b = key.split("|")
        K = camel(a) + camel(b)
        mac(f"{prefix}{K}N", num(t["n"]))
        mac(f"{prefix}{K}FirstOnly", num(t["first_only"]))
        mac(f"{prefix}{K}SecondOnly", num(t["second_only"]))
        mac(f"{prefix}{K}Agree", "--" if t["agree"] is None else pct(t["agree"], 1))
        mac(f"{prefix}{K}SecondUnavailable", num(t["second_unavailable"]))
    bf = p["bundle_fidelity"]
    mac(f"{prefix}BundlePairs", num(bf["pairs"]))
    mac(f"{prefix}BundleDiffers", num(bf["differs"]))
    for key, causes in p["causes"].items():
        K = camel(key.replace("cause_", ""))
        mac(f"{prefix}Cause{K}Kinds", str(len(causes)))
        for c, n in causes.items():
            mac(f"{prefix}Cause{K}{camel(c)}", num(n))
        mac(f"{prefix}Cause{K}Unexplained", num(sum(n for c, n in causes.items() if c.startswith("unexplained"))))
    if table:
        out = []
        for key in ("cause_six_standard", "cause_six_strict2020", "cause_six_rjsf", "cause_six_jsoneditor"):
            causes = p["causes"].get(key, {})
            other = key.split("_")[-1]
            for i, (c, n) in enumerate(causes.items()):
                out.append(f"{PROFILE_LABEL[other] if i == 0 else ''} & {_tex(c)} & {num(n)}" + " \\\\")
            if causes:
                out.append("\\midrule")
        (GEN / table).write_text("\n".join(out[:-1] if out else []) + "\n\\bottomrule\n")


def external_macros(mac, num) -> None:
    m = json.loads((ROOT / "data/public/external/manifest.json").read_text())
    mac("ExtCommits", num(m["versions"]))
    mac("ExtDocuments", num(m["documents"]))
    mac("ExtMissing", num(len(m["missing"])))
    v1 = json.loads((RES / "transition_support_v1.json").read_text())
    for g in ("rjsf", "jsoneditor"):
        mac(f"TrPrev{'Rjsf' if g == 'rjsf' else 'Jsoneditor'}Supported", str(v1["supported"][g]))
        mac(f"TrPrev{'Rjsf' if g == 'rjsf' else 'Jsoneditor'}VersionsRendered", str(v1["versions_rendered"][g]))
    mac("TrPrevStrictRefOnly", num(v1["plan_validators"]["ref_only"]))
    mac("TrPrevStrictPairs", num(v1["plan_validators"]["pairs"]))


def compat_v2_macros(mac, camel, num, pct, ci) -> None:
    rows = _rows(RES / "summary_history_compat_v2.csv")
    out = []
    labels = {"rules": "rules", "rules_v2": "rules v2"}
    truths = {"sampled": "sampled", "sampled_or_witness": "+ witness"}
    for r in rows:
        K = camel(r["corpus"]) + camel(r["direction"]) + camel(r["classifier"]) + camel(r["truth"])
        for k in ("observed", "tp", "fp", "fn", "tn", "witness_targeted", "witness_extended", "witness_only"):
            mac(f"Cv{K}{camel(k)}", num(int(r[k])))
        mac(f"Cv{K}Precision", pct(r["precision"], 0))
        mac(f"Cv{K}PrecisionCI", ci(r["prec_lo"], r["prec_hi"], 0))
        mac(f"Cv{K}Recall", pct(r["recall"], 0))
        mac(f"Cv{K}RecallCI", ci(r["rec_lo"], r["rec_hi"], 0))
        corpus = "SchemaStore" if r["corpus"] == "schemastore" else "compose-spec"
        out.append(f"{corpus} & {r['direction']} & {labels[r['classifier']]} & {truths[r['truth']]} & {r['observed']} & {r['tp']} & {r['fp']} & {r['fn']} & "
                   f"{100 * float(r['precision']):.0f} [{100 * float(r['prec_lo']):.0f}, {100 * float(r['prec_hi']):.0f}] & "
                   f"{100 * float(r['recall']):.0f} [{100 * float(r['rec_lo']):.0f}, {100 * float(r['rec_hi']):.0f}]" + " \\\\")
    (GEN / "tab_histcompat_v2.tex").write_text("\n".join(out) + "\n\\bottomrule\n")
    hist = json.loads((RES / "history.json").read_text())
    c = hist["compose"]
    mac("CmpHistTransitions", num(c["transitions"]))
    mac("CmpHistWithChanges", num(c["transitions_with_changes"]))
    for fam, n in c["changes_by_family"].items():
        mac(f"CmpHistFam{camel(fam)}", num(n))
    prov = json.loads((ROOT / "data/public/provenance.json").read_text())["compose"][0]
    mac("CmpCommits", num(prov["commits"]))
    mac("CmpInvalidJson", num(len(prov["invalid_json_commits"])))
    mac("CmpHead", prov["head"][:8])


def compose_transition_macros(mac, camel, num, pct, ci) -> None:
    st = json.loads((RES / "compose" / "transition_stats.json").read_text())
    tr = st["transitions"]
    mac("CmpTrTransitions", num(tr["total"]))
    mac("CmpTrVersions", num(tr["versions"]))
    for cl, n in tr["change_class"].items():
        mac(f"CmpTr{camel(cl)}", num(n))
    for mode, d in st["records"].items():
        mac(f"CmpTr{camel(mode)}Records", num(sum(d.values())))
        for cls, n in d.items():
            mac(f"CmpTr{camel(mode)}{camel(cls)}", num(n))
    for g in ("rjsf", "jsoneditor"):
        G = camel(g)
        mac(f"CmpTr{G}Supported", num(tr["supported"][g]))
        mac(f"CmpTr{G}VersionsRendered", num(tr["versions_rendered"][g]))
        for mode in ("load", "typed"):
            M = camel(mode)
            e = st["estimates"][f"{g}.{mode}"]
            mac(f"CmpTr{G}{M}Replays", num(st["replays"][f"{g}.{mode}"]))
            for cell in ("own_old", "cross_backward", "own_new", "cross_forward"):
                cc = e[cell]
                C = camel(cell)
                for k in ("valid", "invalid", "timeout", "runtime_failure"):
                    mac(f"CmpTr{G}{M}{C}{camel(k)}N", num(cc[k]))
                for k in ("exact", "silent_loss", "altered", "rejected_valid", "not_entered", "stored_invalid", "altered_to_valid", "rejected_invalid"):
                    v = cc[k]
                    mac(f"CmpTr{G}{M}{C}{camel(k)}", "--" if v[0] != v[0] else pct(v[0], 1))
            for d in ("backward", "forward"):
                f = e[f"migration_fail_{d}"]
                mac(f"CmpTr{G}{M}Fail{camel(d)}N", num(f["fail"]))
                mac(f"CmpTr{G}{M}Fail{camel(d)}Pairs", num(f["pairs"]))
                mac(f"CmpTr{G}{M}Fail{camel(d)}", "--" if f["rate"][0] != f["rate"][0] else pct(f["rate"][0], 1))
            mac(f"CmpTr{G}{M}CompileErrorReplays", num(e["compile_error_replays"]))
    profile_macros(mac, camel, num, pct, ci, prefix="CmpProf", res=RES / "compose", table="tab_profiles_compose.tex")
    cells = (("own_old", "old rec., old form"), ("cross_backward", "old rec., new form"), ("own_new", "new rec., new form"),
             ("cross_forward", "new rec., old form"))

    def p_(v):
        return "--" if v != v else f"{100 * v:.1f}"
    out = []
    for g in ("rjsf", "jsoneditor"):
        for mode in ("load", "typed"):
            e = st["estimates"][f"{g}.{mode}"]
            for i, (cell, label) in enumerate(cells):
                c = e[cell]
                lead = f"{GEN_LABEL[g]}, {mode}" if i == 0 else ""
                out.append(" & ".join([lead, label, num(c["valid"]), p_(c["exact"][0]), p_(c["altered"][0]), p_(c["silent_loss"][0]),
                                       p_(c["rejected_valid"][0]), p_(c["not_entered"][0]), num(c["invalid"]), p_(c["stored_invalid"][0]),
                                       p_(c["altered_to_valid"][0]), num(c["runtime_failure"] + c["timeout"])]) + " \\\\")
            out.append("\\midrule")
    (GEN / "tab_transitions_compose.tex").write_text("\n".join(out[:-1]) + "\n\\bottomrule\n")


def engine_macros(mac, camel, num, pct) -> None:
    e = json.loads((RES / "engine_comparison.json").read_text())
    mac("EngName", "WebKit" if e["engine"] == "webkit" else e["engine"])
    mac("EngSample", str(e["sample"]))
    mac("EngBrowserVersion", ", ".join(sorted({v for vs in e["browser"].values() for v in vs})))
    for g, r in e["render"].items():
        G = camel(g)
        mac(f"Eng{G}RenderVersions", num(r["versions"]))
        mac(f"Eng{G}RenderChromium", num(r["chromium"]))
        mac(f"Eng{G}RenderOther", num(r[e["engine"]]))
        mac(f"Eng{G}RenderDiffer", num(len(r["differ"])))
    for k, r in e["replays"].items():
        K = camel(k)
        mac(f"Eng{K}Replays", num(r["replays"]))
        mac(f"Eng{K}BothObserved", num(r["both_observed"]))
        mac(f"Eng{K}Same", num(r["same_outcome"]))
        mac(f"Eng{K}Agree", "--" if r["agreement"] is None else pct(r["agreement"], 1))
        mac(f"Eng{K}ExactChromium", num(r["exact_chromium"]))
        mac(f"Eng{K}ExactOther", num(r[f"exact_{e['engine']}"]))
        mac(f"Eng{K}ExcludedChromium", num(r["excluded_chromium"]))
        mac(f"Eng{K}ExcludedOther", num(r[f"excluded_{e['engine']}"]))
        mac(f"Eng{K}Changed", num(r["both_observed"] - r["same_outcome"]))
        mac(f"Eng{K}ChangedSchemas", ", ".join(f"\\texttt{{{s}}}" for s in r["schemas_with_change"]) or "none")
    out = []
    for k, r in e["replays"].items():
        g, mode = k.split(".")
        top = ", ".join(f"{c['chromium'].replace('_', ' ')} $\\to$ {c[e['engine']].replace('_', ' ')} ({c['replays']})" for c in r["changes"][:3]) or "--"
        out.append(f"{GEN_LABEL[g]}, {mode} & {num(r['replays'])} & {num(r['both_observed'])} & "
                   f"{'--' if r['agreement'] is None else f'{100 * r['agreement']:.1f}'} & {num(r['exact_chromium'])} & {num(r[f'exact_{e['engine']}'])} & "
                   f"{num(r['excluded_chromium'])} & {num(r[f'excluded_{e['engine']}'])} & {top}" + " \\\\")
    (GEN / "tab_engines.tex").write_text("\n".join(out) + "\n\\bottomrule\n")


def repeat_macros(mac, camel, num, pct) -> None:
    rp = json.loads((RES / "transition_repeat.json").read_text())["generators"]
    for g, r in rp.items():
        G = camel(g)
        mac(f"TrRepeat{G}Replays", num(r["replays"]))
        mac(f"TrRepeat{G}Changed", num(r["outcome_changed"]))
        mac(f"TrRepeat{G}ChangedShare", pct(r["outcome_changed"] / r["replays"], 1) if r["replays"] else "--")
        mac(f"TrRepeat{G}BetweenOutcomes", num(r["changed_between_generator_outcomes"]))
        mac(f"TrRepeat{G}MaxShift", f"{100 * r['max_valid_rate_shift']:.1f}")
        for run in ("first", "second"):
            for k, v in r[f"budget_{run}"].items():
                mac(f"TrRepeat{G}{camel(run)}{camel(k)}", num(v))
