"""Summarise raw results into tables, interval estimates and paired tests. Writes results/summary_*.csv and results/stats.json."""

from __future__ import annotations

import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.stats import cluster_ratio_ci, group_diffs, paired_diff, slope_ci, wilson  # noqa: E402

RES = ROOT / "results"
SEED = 20261223
UI_ORDER = ["text", "typed", "constrained", "composed", "full", "frozen", "lag3", "rjsf"]
LEVELS_SHOWN = ["typed", "constrained", "composed", "full"]
N, EX, SA, FR, FA, REJ = range(6)


def base_of(study: str, unit: str) -> str:
    """Base model (or schema) a cluster descends from: chains and single edits share six base models, a public schema is its own base."""
    if study == "chain":
        return unit.split("#")[0]
    if study == "single":
        return unit.split(":")[0]
    return unit


def load_instances(paths: list[Path]) -> dict:
    agg: dict[tuple, np.ndarray] = defaultdict(lambda: np.zeros(6))
    kw: dict[tuple, np.ndarray] = defaultdict(lambda: np.zeros(4))
    rows_iter = []
    for path in paths:
        if path.exists():
            rows_iter.append(gzip.open(path, "rt", newline=""))
    for f in rows_iter:
        for r in csv.DictReader(f):
            inst = r["inst"]
            ref_ok = int(r["ref_ok"])
            if inst == "migrated":
                inst = "migrated_ok" if ref_ok else "migrated_bad"
            acc, eq, sub = int(r["accepted"]), int(r["equal"]), int(r["sub_ref_ok"])
            v = agg[(r["study"], r["unit"], int(r["step"]), r["ui"], inst)]
            v[N] += 1
            v[EX] += acc and eq
            v[SA] += acc and not eq
            v[FR] += ref_ok == 1 and not acc
            v[FA] += ref_ok == 0 and acc and sub == 0
            v[REJ] += ref_ok == 0 and not acc
            if inst == "invalid":
                k = kw[(r["study"], r["ui"], r["kw"])]
                k[0] += 1
                k[1] += acc and sub == 0
                k[2] += not acc
                k[3] += acc and not eq and sub != 0
        f.close()
    return {"agg": agg, "kw": kw}


def unit_vectors(agg: dict, study: str, ui: str, inst: str, min_step: int = 0) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = defaultdict(lambda: np.zeros(6))
    for (s, unit, step, u, i), v in agg.items():
        if s == study and u == ui and i == inst and step >= min_step:
            out[unit] += v
    return out


METRICS = {
    "valid_exact": ("valid", EX), "valid_reject": ("valid", FR), "valid_altered": ("valid", SA),
    "extra_exact": ("valid_extra", EX), "extra_altered": ("valid_extra", SA),
    "invalid_stored": ("invalid", FA), "invalid_rejected": ("invalid", REJ), "invalid_altered": ("invalid", SA),
    "migrated_ok_exact": ("migrated_ok", EX), "migrated_ok_reject": ("migrated_ok", FR), "migrated_ok_altered": ("migrated_ok", SA),
    "migrated_bad_stored": ("migrated_bad", FA), "migrated_bad_rejected": ("migrated_bad", REJ), "migrated_bad_altered": ("migrated_bad", SA),
}


def arrays(agg, study, ui, metric, min_step):
    inst, col = METRICS[metric]
    uv = unit_vectors(agg, study, ui, inst, min_step)
    keys = sorted(uv)
    return keys, np.array([uv[k][col] for k in keys]), np.array([uv[k][N] for k in keys])


def main() -> None:
    rng = np.random.default_rng(SEED)
    data = load_instances([RES / "raw_instances.csv.gz", RES / "raw_baseline_instances.csv.gz"])
    agg, kwagg = data["agg"], data["kw"]
    stats: dict = {}

    rows = []
    for study, min_step in (("chain", 1), ("single", 1), ("public", 0), ("openapi", 0)):
        for ui in UI_ORDER:
            for metric in METRICS:
                keys, num, den = arrays(agg, study, ui, metric, min_step)
                if den.sum() == 0:
                    continue
                p, lo, hi = cluster_ratio_ci(num, den, rng)
                n_models = len({base_of(study, k) for k in keys})
                rows.append({"study": study, "ui": ui, "metric": metric, "k": int(num.sum()), "n": int(den.sum()), "rate": p, "lo": lo, "hi": hi,
                             "clusters": int((den > 0).sum()), "models": n_models})
                stats[f"{study}.{ui}.{metric}"] = {"rate": p, "lo": lo, "hi": hi, "k": int(num.sum()), "n": int(den.sum())}
    write(RES / "summary_correctness.csv", rows)

    brows = []
    for ui in ("typed", "constrained", "composed", "full", "frozen", "lag3", "rjsf"):
        for metric in ("invalid_stored", "valid_exact", "extra_exact", "migrated_bad_stored"):
            keys, num, den = arrays(agg, "chain", ui, metric, 1)
            if den.sum() == 0:
                continue
            groups = np.array([base_of("chain", k) for k in keys])
            for g in sorted(set(groups.tolist())):
                m = groups == g
                if den[m].sum() > 0:
                    brows.append({"base_model": g, "ui": ui, "metric": metric, "k": int(num[m].sum()), "n": int(den[m].sum()), "rate": num[m].sum() / den[m].sum()})
    write(RES / "summary_basemodel.csv", brows)

    krows = []
    for (study, ui, kw), v in sorted(kwagg.items()):
        if v[0] > 0:
            p, lo, hi = wilson(v[1], v[0])
            krows.append({"study": study, "ui": ui, "keyword": kw, "n": int(v[0]), "stored_invalid": int(v[1]), "rate": p, "lo": lo, "hi": hi, "rejected": int(v[2])})
    write(RES / "summary_keyword.csv", krows)

    drift = []
    for ui in ("full", "frozen", "lag3"):
        for step in range(1, 9):
            tot = np.zeros(6)
            tot_inv = np.zeros(6)
            for (s, unit, st, u, i), v in agg.items():
                if s == "chain" and u == ui and st == step:
                    if i == "valid":
                        tot += v
                    elif i == "invalid":
                        tot_inv += v
            if tot[N] == 0:
                continue
            fail = tot[N] - tot[EX]
            p, lo, hi = wilson(fail, tot[N])
            p2, lo2, hi2 = wilson(tot_inv[FA], tot_inv[N])
            drift.append({"ui": ui, "step": step, "valid_n": int(tot[N]), "valid_not_exact": p, "lo": lo, "hi": hi, "valid_rejected": tot[FR] / tot[N],
                          "invalid_stored": p2, "inv_lo": lo2, "inv_hi": hi2})
    write(RES / "summary_drift.csv", drift)
    for ui in ("frozen", "lag3"):
        pts = [d for d in drift if d["ui"] == ui]
        worst = max(pts, key=lambda d: d["valid_not_exact"])
        stats[f"drift_max.{ui}"] = {"step": worst["step"], "rate": worst["valid_not_exact"], "lo": worst["lo"], "hi": worst["hi"]}
    bdrift: dict[tuple, np.ndarray] = defaultdict(lambda: np.zeros(2))
    for (s_, unit, st, u, i), v in agg.items():
        if s_ == "chain" and u in ("frozen", "lag3") and i == "valid" and 1 <= st <= 8:
            bdrift[(base_of("chain", unit), u, st)] += np.array([v[N] - v[EX], v[N]])
    write(RES / "summary_basemodel_drift.csv", [{"base_model": b, "ui": u, "step": st, "valid_n": int(v[1]), "valid_not_exact": v[0] / v[1]}
                                                for (b, u, st), v in sorted(bdrift.items())])
    for ui in ("frozen", "lag3"):
        eight = [v[0] / v[1] for (b, u, st), v in bdrift.items() if u == ui and st == 8]
        stats[f"drift_step8_models.{ui}"] = {"min": float(min(eight)), "max": float(max(eight))}
    for ui in ("frozen", "lag3", "full"):
        units = sorted({u for (s, u, st, uu, i) in agg if s == "chain" and uu == ui})
        steps = list(range(1, 9))
        num = np.zeros((len(units), len(steps)))
        den = np.zeros_like(num)
        ix = {u: j for j, u in enumerate(units)}
        for (s, unit, st, u, i), v in agg.items():
            if s == "chain" and u == ui and i == "valid" and 1 <= st <= 8:
                num[ix[unit], st - 1] += v[N] - v[EX]
                den[ix[unit], st - 1] += v[N]
        sl = slope_ci(np.array(steps), num, den, rng)
        stats[f"drift_slope.{ui}"] = {"slope": sl[0], "lo": sl[1], "hi": sl[2]}

    compat = list(csv.DictReader(open(RES / "raw_compat.csv")))
    for c in compat:
        for k in ("pred_backward", "pred_forward", "back_n", "back_ok", "fwd_n", "fwd_ok", "n_changes", "ui_edits_full", "ui_edits_constrained", "ui_edits_typed"):
            c[k] = int(c[k])
    crow = []
    for study in ("single", "chain"):
        for direction, pk, nk, ok in (("backward", "pred_backward", "back_n", "back_ok"), ("forward", "pred_forward", "fwd_n", "fwd_ok")):
            all_sub = [c for c in compat if c["study"] == study]
            sub = [c for c in all_sub if c[nk] > 0]
            tp = sum(1 for c in sub if c[pk] and c[ok] < c[nk])
            fp = sum(1 for c in sub if c[pk] and c[ok] == c[nk])
            fn = sum(1 for c in sub if not c[pk] and c[ok] < c[nk])
            tn = sum(1 for c in sub if not c[pk] and c[ok] == c[nk])
            tot = tp + fp + fn + tn
            pr = wilson(tp, tp + fp)
            rc = wilson(tp, tp + fn)
            crow.append({"study": study, "direction": direction, "tp": tp, "fp": fp, "fn": fn, "tn": tn, "n": tot,
                         "pairs_total": len(all_sub), "pairs_unobserved_n0": len(all_sub) - len(sub),
                         "pred_pos_n0": int(tp + fp == 0), "obs_pos_n0": int(tp + fn == 0),
                         "precision": pr[0], "prec_lo": pr[1], "prec_hi": pr[2],
                         "recall": rc[0], "rec_lo": rc[1], "rec_hi": rc[2], "accuracy": (tp + tn) / tot if tot else float("nan")})
            stats[f"compat.{study}.{direction}"] = crow[-1]
    write(RES / "summary_compat.csv", crow)

    ops = defaultdict(lambda: {"pairs": 0, "pred_back": 0, "obs_back": 0, "pred_fwd": 0, "obs_fwd": 0, "edits": 0, "changes": 0, "family": "", "n0": 0})
    for c in compat:
        if c["study"] != "single":
            continue
        o = ops[c["op"]]
        o["family"] = c["family"]
        o["pairs"] += 1
        o["pred_back"] += c["pred_backward"]
        o["obs_back"] += c["back_ok"] < c["back_n"]
        o["pred_fwd"] += c["pred_forward"]
        o["obs_fwd"] += c["fwd_ok"] < c["fwd_n"]
        o["edits"] += c["ui_edits_full"]
        o["changes"] += c["n_changes"]
        o["n0"] += int(c["back_n"] == 0 or c["fwd_n"] == 0)
    per_op: dict[str, dict] = {}
    for (s, unit, st, ui, inst), v in agg.items():
        if s != "single" or st != 1:
            continue
        op = unit.split(":")[1]
        d = per_op.setdefault(op, defaultdict(float))
        key = f"{ui}.{inst}"
        d[key + ".N"] += v[N]
        d[key + ".EX"] += v[EX]
        d[key + ".FA"] += v[FA]
        d[key + ".SA"] += v[SA]
        d[key + ".REJ"] += v[REJ]
    orows = []
    for op, o in sorted(ops.items()):
        d = per_op[op]

        def r(k, a, b):
            return d[f"{k}.{a}"] / d[f"{k}.N"] if d[f"{k}.N"] else float("nan")

        orows.append({
            "op": op, "family": o["family"], "pairs": o["pairs"], "pairs_unobserved_n0": o["n0"],
            "pred_backward_breaking": o["pred_back"] / o["pairs"], "obs_backward_breaking": o["obs_back"] / o["pairs"],
            "pred_forward_breaking": o["pred_fwd"] / o["pairs"], "obs_forward_breaking": o["obs_fwd"] / o["pairs"],
            "mean_control_edits": o["edits"] / o["pairs"], "mean_schema_changes": o["changes"] / o["pairs"],
            "frozen_valid_not_exact": 1 - r("frozen.valid", "EX", "N"), "full_valid_not_exact": 1 - r("full.valid", "EX", "N"),
            "frozen_invalid_stored": r("frozen.invalid", "FA", "N"), "full_invalid_stored": r("full.invalid", "FA", "N"),
            "full_migrated_ok_altered": r("full.migrated_ok", "SA", "N"),
            "full_migrated_bad_stored": r("full.migrated_bad", "FA", "N"), "full_migrated_bad_altered": r("full.migrated_bad", "SA", "N"),
            "full_migrated_bad_rejected": r("full.migrated_bad", "REJ", "N"),
            "frozen_migrated_bad_stored": r("frozen.migrated_bad", "FA", "N"),
        })
    write(RES / "summary_ops.csv", orows)

    markup_acc: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    markup_rows = list(csv.DictReader(open(RES / "raw_markup.csv")))
    if (RES / "raw_baseline_markup.csv").exists():
        markup_rows += list(csv.DictReader(open(RES / "raw_baseline_markup.csv")))
    for r in markup_rows:
        step = int(r["step"])
        if r["ui"] in ("frozen", "lag3") and step < 1:
            continue
        v = markup_acc[(r["study"], r["ui"], r["check"])][r["unit"]]
        v[0] += int(r["passed"])
        v[1] += int(r["total"])
    arows = []
    for (study, ui, check), units in sorted(markup_acc.items()):
        num = np.array([v[0] for v in units.values()], float)
        den = np.array([v[1] for v in units.values()], float)
        if den.sum() == 0:
            continue
        p, lo, hi = cluster_ratio_ci(num, den, rng)
        arows.append({"study": study, "ui": ui, "check": check, "passed": int(num.sum()), "total": int(den.sum()), "rate": p, "lo": lo, "hi": hi})
        stats[f"markup.{study}.{ui}.{check}"] = {"rate": p, "lo": lo, "hi": hi, "passed": int(num.sum()), "total": int(den.sum())}
    write(RES / "summary_markup.csv", arows)

    cov = defaultdict(list)
    reasons: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    last_step: dict[tuple, int] = {}
    cov_rows = list(csv.DictReader(open(RES / "raw_coverage.csv")))
    for r in cov_rows:
        key = (r["study"], r["unit"])
        last_step[key] = max(last_step.get(key, 0), int(r["step"]))
    crows2 = []
    for r in cov_rows:
        if r["study"] in ("public", "openapi") and int(r["step"]) == last_step[(r["study"], r["unit"])]:
            crows2.append({"study": r["study"], "unit": r["unit"], "ui": r["ui"], "leaf_coverage": float(r["leaf_coverage"]), "nodes": r["nodes"],
                           "raw_nodes": r["raw_nodes"], "uncovered_leaves": r["uncovered_leaves"], "kw_present": r["kw_present"],
                           "kw_enforced": r["kw_enforced"], "kw_unsupported": r["kw_unsupported"], "kw_other": r["kw_other"],
                           "kw_extension": r["kw_extension"]})
            if r["ui"] == "full":
                for k, n in json.loads(r["raw_reasons"]).items():
                    reasons[r["study"]][k] += n
        if r["ui"] != "text":
            cov[(r["study"], r["ui"])].append(float(r["leaf_coverage"]))
    write(RES / "summary_coverage.csv", crows2)
    for ui in LEVELS_SHOWN:
        sel = [r for r in crows2 if r["study"] == "public" and r["ui"] == ui]
        stats[f"public.kw_level.{ui}"] = {"present": sum(int(r["kw_present"]) for r in sel), "enforced": sum(int(r["kw_enforced"]) for r in sel),
                                          "schemas_enforcing": sum(1 for r in sel if int(r["kw_enforced"]) > 0)}
    for (study, ui), vals in cov.items():
        stats[f"coverage.{study}.{ui}"] = {"mean": float(np.mean(vals)), "min": float(np.min(vals)), "n": len(vals)}
    for study, d in reasons.items():
        stats[f"raw_reasons.{study}"] = dict(sorted(d.items(), key=lambda kv: -kv[1]))
    pub_full = [r for r in crows2 if r["study"] == "public" and r["ui"] == "full"]
    stats["public.full.kw"] = {
        "present": sum(int(r["kw_present"]) for r in pub_full), "enforced": sum(int(r["kw_enforced"]) for r in pub_full),
        "unsupported": sum(int(r["kw_unsupported"]) for r in pub_full), "other": sum(int(r["kw_other"]) for r in pub_full),
        "extension": sum(int(r["kw_extension"]) for r in pub_full),
        "schemas_with_keywords": sum(1 for r in pub_full if int(r["kw_present"]) > 0),
    }

    gen = defaultdict(lambda: np.zeros(4))
    freasons: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    per_schema: dict[tuple, dict] = {}
    for r in csv.DictReader(open(RES / "raw_generation.csv")):
        g = gen[r["study"]]
        g += np.array([int(r["attempts"]), int(r["kept"]), int(r["mutants"]), 1])
        for k, n in json.loads(r["fail_reasons"]).items():
            freasons[r["study"]][k] += n
        if r["study"] in ("public", "openapi"):
            d = per_schema.setdefault((r["study"], r["unit"]), {"versions": 0, "zero_versions": 0, "attempts": 0, "kept": 0, "mutants": 0,
                                                                 "gen_fail": defaultdict(int), "invalid": defaultdict(int)})
            d["versions"] += 1
            d["zero_versions"] += int(int(r["kept"]) == 0)
            d["attempts"] += int(r["attempts"])
            d["kept"] += int(r["kept"])
            d["mutants"] += int(r["mutants"])
            for k, n in json.loads(r["fail_reasons"]).items():
                d["gen_fail"][k] += n
            for k, n in json.loads(r["invalid_reasons"]).items():
                d["invalid"][k] += n
    grows = [{"study": s, "versions": int(g[3]), "attempts": int(g[0]), "kept": int(g[1]), "yield": g[1] / g[0], "mutants": int(g[2])} for s, g in sorted(gen.items())]
    write(RES / "summary_generation.csv", grows)
    yrows = []
    for (study, unit), d in sorted(per_schema.items()):
        if study != "public":
            continue
        causes = {**{f"sampler:{k}": n for k, n in d["gen_fail"].items()}, **{f"oracle:{k}": n for k, n in d["invalid"].items()}}
        top = sorted(causes.items(), key=lambda kv: -kv[1])
        yrows.append({"schema": unit, "versions": d["versions"], "versions_zero_yield": d["zero_versions"], "attempts": d["attempts"], "kept": d["kept"],
                      "yield": d["kept"] / d["attempts"], "mutants": d["mutants"],
                      "top_failure": top[0][0] if top else "", "top_failure_attempts": top[0][1] if top else 0,
                      "failures": ";".join(f"{k}={n}" for k, n in top)})
    write(RES / "summary_public_yield.csv", yrows)
    cause_tot: dict[str, int] = defaultdict(int)
    for y in yrows:
        for kv in filter(None, y["failures"].split(";")):
            name, n = kv.rsplit("=", 1)
            cause_tot[name] += int(n)
    stats["public_yield"] = {"schemas": len(yrows), "contributing": sum(1 for y in yrows if y["kept"] > 0),
                             "zero": [y["schema"] for y in yrows if y["kept"] == 0],
                             "failed_attempts": dict(sorted(cause_tot.items(), key=lambda kv: -kv[1]))}
    for s_, d in freasons.items():
        stats[f"gen_fail.{s_}"] = dict(sorted(d.items(), key=lambda kv: -kv[1])[:8])
    for g in grows:
        stats[f"gen.{g['study']}"] = g

    erows = []
    exer: dict[str, np.ndarray] = defaultdict(lambda: np.zeros(8))
    never: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in csv.DictReader(open(RES / "raw_exercise.csv")):
        v = exer[r["study"]]
        v += np.array([int(r[c]) for c in ("opt_total", "opt_seen", "opt_omitted", "opt_omitted_deep", "kw_types", "kw_types_exercised", "kw_occ", "kw_occ_exercised")])
        for kw in filter(None, r["kw_unexercised"].split(";")):
            never[r["study"]][kw] += 1
    for study, v in sorted(exer.items()):
        row = {"study": study, "opt_total": int(v[0]), "opt_omitted": int(v[2]), "opt_omitted_share": v[2] / v[0] if v[0] else float("nan"),
               "opt_omitted_deep": int(v[3]), "kw_types": int(v[4]), "kw_types_exercised": int(v[5]), "kw_type_share": v[5] / v[4] if v[4] else float("nan"),
               "kw_occ": int(v[6]), "kw_occ_exercised": int(v[7]), "kw_occ_share": v[7] / v[6] if v[6] else float("nan"),
               "most_often_unexercised": ";".join(f"{k}={n}" for k, n in sorted(never[study].items(), key=lambda kv: -kv[1])[:6])}
        erows.append(row)
        stats[f"exercise.{study}"] = row
    write(RES / "summary_exercise.csv", erows)

    tests = []

    def add_test(name, study, ui_a, ui_b, metric, min_step=1):
        ka, na, da = arrays(agg, study, ui_a, metric, min_step)
        kb, nb, db = arrays(agg, study, ui_b, metric, min_step)
        common = sorted(set(ka) & set(kb))
        ia, ib = [ka.index(k) for k in common], [kb.index(k) for k in common]
        na, da, nb, db = na[ia], da[ia], nb[ib], db[ib]
        groups = np.array([base_of(study, k) for k in common])
        res = paired_diff(na, da, nb, db, rng)
        gd = group_diffs(na, da, nb, db, groups)
        same = sum(1 for v in gd.values() if v * res["diff"] > 0)
        tests.append({"test": name, "study": study, "a": ui_a, "b": ui_b, "metric": metric, **res, "models": len(gd), "models_same_sign": same})

    add_test("text-vs-typed invalid stored", "chain", "text", "typed", "invalid_stored")
    add_test("typed-vs-constrained invalid stored", "chain", "typed", "constrained", "invalid_stored")
    add_test("constrained-vs-composed invalid stored", "chain", "constrained", "composed", "invalid_stored")
    add_test("composed-vs-full invalid stored", "chain", "composed", "full", "invalid_stored")
    add_test("typed-vs-full valid exact", "chain", "typed", "full", "valid_exact")
    add_test("composed-vs-full extra exact", "chain", "composed", "full", "extra_exact")
    add_test("frozen-vs-full valid exact", "chain", "frozen", "full", "valid_exact")
    add_test("lag3-vs-full valid exact", "chain", "lag3", "full", "valid_exact")
    add_test("frozen-vs-lag3 valid exact", "chain", "frozen", "lag3", "valid_exact")
    add_test("frozen-vs-full invalid stored", "chain", "frozen", "full", "invalid_stored")
    add_test("lag3-vs-full invalid stored", "chain", "lag3", "full", "invalid_stored")
    add_test("typed-vs-full migrated-bad stored", "chain", "typed", "full", "migrated_bad_stored")
    if any(u == "rjsf" for (_, _, _, u, _) in agg):
        add_test("rjsf-vs-full invalid stored", "chain", "rjsf", "full", "invalid_stored")
        add_test("rjsf-vs-full valid exact", "chain", "rjsf", "full", "valid_exact")
    write(RES / "tests.csv", tests)
    stats["tests"] = {t["test"]: t for t in tests}

    ctr = defaultdict(int)
    for c in compat:
        if c["study"] == "chain":
            ctr[c["family"]] += 1
    stats["chain_families"] = dict(ctr)
    stats["compat_rows"] = {"chain": sum(1 for c in compat if c["study"] == "chain"), "single": sum(1 for c in compat if c["study"] == "single")}
    stats["seed"] = SEED
    (RES / "stats.json").write_text(json.dumps(stats, indent=1, sort_keys=True, default=float) + "\n")
    print(f"wrote {len(stats)} stat groups; {len(tests)} tests")


def write(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
