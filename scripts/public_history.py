"""Mine the pinned public snapshots for the mix of schema changes, compare it with the synthetic operator mix, and reweight.

Each pair of consecutive distinct commits of a SchemaStore file (2021 to 2025) is a transition. The rule-based classifier is also replayed on each transition against sampled instances. The changes found by the
rule-based differ are assigned to the operator families of the synthetic corpus. The single-edit results are then weighted
by three mixes: equal weight per operator (the corpus), the family mix of the synthetic chains, and the public mix.
Writes results/summary_history.csv and results/history.json. Run after analyze.py.

The classifier check is also run with the second classifier (schemaui.compat.classify_v2) and against a second ground
truth: a transition is broken in a direction when the 20 sampled records show it or when the witness search
(schemaui.compat.witnesses: targeted candidates, then 60 further records) finds a record valid under the source version
and invalid under the target version. results/summary_history_compat_v2.csv has every classifier x ground truth x
direction for both corpora: the 18 SchemaStore files and the compose-spec history (the second corpus, which takes no
part in the edit mix or the reweighting).
"""

from __future__ import annotations

import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.compat import classify_v2, witnesses  # noqa: E402
from schemaui.corpus import history_rows  # noqa: E402
from schemaui.diff import Change, classify, diff_schemas, normalize  # noqa: E402
from schemaui.experiment import ref_valid  # noqa: E402
from schemaui.instances import valid_instances  # noqa: E402
from schemaui.refs import Model  # noqa: E402
from schemaui.stats import wilson  # noqa: E402

RES = ROOT / "results"
FAMILIES = ["tightening", "loosening", "structural", "composition", "annotation", "additive", "refactor", "unsupported"]
SEED = 20261223


def family_of(c: Change) -> str:
    if c.annotation:
        return "annotation"
    if c.kind.startswith("other:"):
        return "unsupported"
    if c.kind == "property-added":
        return "additive"
    if c.kind.startswith(("oneOf", "anyOf")):
        return "composition"
    if c.backward and c.forward:
        return "structural"
    if c.backward:
        return "tightening"
    if c.forward:
        return "loosening"
    return "refactor"


N_HIST = 20


def _schema_transitions(entry: dict) -> list[dict]:
    """Transitions between consecutive distinct commits of one SchemaStore file, with the differ's families and a sampled compatibility check."""
    rows = history_rows(ROOT, entry)
    name = entry["file"][:-5]
    versions: list[tuple[str, str, Model]] = []
    last = None
    for r in rows:
        if r["sha256"] == last:
            continue
        last = r["sha256"]
        versions.append((r["commit"], r["date"], Model(name, json.loads(r["text"]), "#", f"{name}@{r['commit']}")))
    out = []
    for k in range(1, len(versions)):
        (_, _, old), (commit, date, new) = versions[k - 1], versions[k]
        changes = diff_schemas(normalize(old.doc, old.root_schema()), normalize(new.doc, new.root_schema()))
        fam = Counter(family_of(c) for c in changes)
        row = {"schema": name, "step": k, "commit": commit, "date": date, "changes": sum(fam.values()), **{f: fam.get(f, 0) for f in FAMILIES}}
        pred = classify(old, new)
        vo, _ = valid_instances(old, N_HIST, f"hist:{name}:{k}:old")
        vn, _ = valid_instances(new, N_HIST, f"hist:{name}:{k}:new")
        back = [ref_valid(new, x) for x in vo]
        fwd = [ref_valid(old, x) for x in vn]
        back, fwd = [x for x in back if x >= 0], [x for x in fwd if x >= 0]
        row.update({"pred_backward": int(pred["backward_breaking"]), "pred_forward": int(pred["forward_breaking"]),
                    "back_n": len(back), "back_broken": len(back) - sum(back), "fwd_n": len(fwd), "fwd_broken": len(fwd) - sum(fwd)})
        pred2 = classify_v2(old, new)
        w = witnesses(old, new, vo, vn, f"{name}:{k}")
        row.update({"pred2_backward": int(pred2["backward_breaking"]), "pred2_forward": int(pred2["forward_breaking"]),
                    "wit_backward": w["backward"]["found"], "wit_forward": w["forward"]["found"],
                    "wit_backward_how": w["backward"]["how"], "wit_forward_how": w["forward"]["how"],
                    "wit_backward_kind": w["backward"]["kind"], "wit_forward_kind": w["forward"]["kind"],
                    "wit_backward_checked": w["backward"]["checked"], "wit_forward_checked": w["forward"]["checked"]})
        out.append(row)
    return out


def transitions(corpus: str = "schemastore") -> list[dict]:
    prov = json.loads((ROOT / "data/public/provenance.json").read_text())
    entries = sorted(prov[corpus], key=lambda e: e["file"])
    with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as ex:
        return [dict(t, corpus=corpus) for res in ex.map(_schema_transitions, entries) for t in res]


def compat_v2_table(tr: list[dict], corpus: str) -> list[dict]:
    """Both classifiers against both ground truths (sampled; sampled or witness), per direction."""
    rows = []
    for direction, n in (("backward", "back_n"), ("forward", "fwd_n")):
        d = direction
        obs = [t for t in tr if t[n] > 0]
        for clf, pk in (("rules", f"pred_{d}"), ("rules_v2", f"pred2_{d}")):
            for truth in ("sampled", "sampled_or_witness"):
                def broken(t):
                    return t[("back" if d == "backward" else "fwd") + "_broken"] > 0 or (truth != "sampled" and t[f"wit_{d}"] == 1)
                tp = sum(1 for t in obs if t[pk] and broken(t))
                fp = sum(1 for t in obs if t[pk] and not broken(t))
                fn = sum(1 for t in obs if not t[pk] and broken(t))
                tn = sum(1 for t in obs if not t[pk] and not broken(t))
                pp, plo, phi = wilson(tp, tp + fp)
                rp, rlo, rhi = wilson(tp, tp + fn)
                rows.append({"corpus": corpus, "direction": d, "classifier": clf, "truth": truth, "transitions": len(tr), "observed": len(obs),
                             "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": pp, "prec_lo": plo, "prec_hi": phi,
                             "recall": rp, "rec_lo": rlo, "rec_hi": rhi,
                             "witness_targeted": sum(1 for t in obs if t[f"wit_{d}_how"] == "targeted"),
                             "witness_extended": sum(1 for t in obs if t[f"wit_{d}_how"] == "extended sample"),
                             "witness_only": sum(1 for t in obs if t[f"wit_{d}"] and not t[("back" if d == "backward" else "fwd") + "_broken"])})
    return rows


def compat_table(tr: list[dict]) -> list[dict]:
    rows = []
    for direction, pred, n, broken in (("backward", "pred_backward", "back_n", "back_broken"), ("forward", "pred_forward", "fwd_n", "fwd_broken")):
        obs = [t for t in tr if t[n] > 0]
        tp = sum(1 for t in obs if t[pred] and t[broken] > 0)
        fp = sum(1 for t in obs if t[pred] and t[broken] == 0)
        fn = sum(1 for t in obs if not t[pred] and t[broken] > 0)
        tn = sum(1 for t in obs if not t[pred] and t[broken] == 0)
        pp, plo, phi = wilson(tp, tp + fp)
        rp, rlo, rhi = wilson(tp, tp + fn)
        rows.append({"direction": direction, "transitions": len(tr), "observed": len(obs), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
                     "precision": pp, "prec_lo": plo, "prec_hi": phi, "recall": rp, "rec_lo": rlo, "rec_hi": rhi})
    return rows


def weighted(table: dict[str, float], weights: dict[str, float]) -> float:
    tot = sum(w for f, w in weights.items() if f in table)
    return sum(table[f] * w for f, w in weights.items() if f in table) / tot if tot else float("nan")


def main() -> None:
    tr = transitions()
    ct = compat_table(tr)
    with open(RES / "summary_history_compat.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ct[0]))
        w.writeheader()
        w.writerows(ct)
    trc = transitions("compose")
    v2 = compat_v2_table(tr, "schemastore") + compat_v2_table(trc, "compose")
    with open(RES / "summary_history_compat_v2.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(v2[0]))
        w.writeheader()
        w.writerows(v2)
    compose_fam = Counter()
    for t in trc:
        for fam in FAMILIES:
            compose_fam[fam] += t[fam]
    stats = json.loads((RES / "stats.json").read_text())
    ops = list(csv.DictReader(open(RES / "summary_ops.csv")))
    by_fam: dict[str, list[dict]] = defaultdict(list)
    for o in ops:
        by_fam[o["family"]].append(o)
    mean_not_exact = {f: float(np.mean([float(o["frozen_valid_not_exact"]) for o in v])) for f, v in by_fam.items()}
    mean_stored = {f: float(np.mean([float(o["frozen_invalid_stored"]) for o in v])) for f, v in by_fam.items()}
    with_changes = [t for t in tr if t["changes"] > 0]
    pooled = {f: sum(t[f] for t in with_changes) for f in FAMILIES}
    pooled_total = sum(pooled.values())
    any_share = {f: sum(1 for t in with_changes if t[f] > 0) / len(with_changes) for f in FAMILIES}
    mean_share = {f: float(np.mean([t[f] / t["changes"] for t in with_changes])) for f in FAMILIES}
    chain_fam = stats["chain_families"]
    chain_total = sum(chain_fam.values())
    synth_share = {f: chain_fam.get(f, 0) / chain_total for f in FAMILIES}
    ops_per_fam = {f: len(by_fam.get(f, [])) for f in FAMILIES}
    uniform = {f: ops_per_fam[f] / sum(ops_per_fam.values()) for f in FAMILIES}
    rows = [{"family": f, "operators": ops_per_fam[f], "public_changes": pooled[f], "public_pooled_share": pooled[f] / pooled_total,
             "public_transitions_with": sum(1 for t in with_changes if t[f] > 0), "public_mean_share": mean_share[f],
             "synthetic_chain_steps": chain_fam.get(f, 0), "synthetic_step_share": synth_share[f],
             "frozen_valid_not_exact_mean": mean_not_exact.get(f, float("nan")), "frozen_invalid_stored_mean": mean_stored.get(f, float("nan"))}
            for f in FAMILIES]
    with open(RES / "summary_history.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    rng = np.random.default_rng(SEED)

    def boot(table: dict[str, float]) -> tuple[float, float, float]:
        point = weighted(table, mean_share)
        est = []
        for _ in range(2000):
            idx = rng.integers(0, len(with_changes), size=len(with_changes))
            share = {f: float(np.mean([with_changes[i][f] / with_changes[i]["changes"] for i in idx])) for f in FAMILIES}
            est.append(weighted(table, share))
        lo, hi = np.percentile(est, [2.5, 97.5])
        return point, float(lo), float(hi)

    ne = boot(mean_not_exact)
    st = boot(mean_stored)
    out = {
        "compat": ct, "transitions": len(tr), "transitions_with_changes": len(with_changes), "schemas": len({t["schema"] for t in tr}),
        "public_changes": pooled_total, "public_pooled_share": {f: pooled[f] / pooled_total for f in FAMILIES},
        "public_mean_share": mean_share, "public_transitions_any_share": any_share, "synthetic_step_share": synth_share,
        "frozen_not_exact": {"uniform_operators": weighted(mean_not_exact, uniform), "synthetic_chain_mix": weighted(mean_not_exact, synth_share),
                             "public_mix": ne[0], "public_mix_lo": ne[1], "public_mix_hi": ne[2]},
        "frozen_invalid_stored": {"uniform_operators": weighted(mean_stored, uniform), "synthetic_chain_mix": weighted(mean_stored, synth_share),
                                  "public_mix": st[0], "public_mix_lo": st[1], "public_mix_hi": st[2]},
        "families_without_public_changes": [f for f in FAMILIES if pooled[f] == 0],
        "transitions_table": [{k: v for k, v in t.items()} for t in tr],
        "compat_v2": v2,
        "compose": {"transitions": len(trc), "transitions_with_changes": sum(1 for t in trc if t["changes"] > 0),
                    "compat": compat_table(trc), "changes_by_family": dict(compose_fam),
                    "transitions_table": [{k: v for k, v in t.items()} for t in trc]},
    }
    (RES / "history.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "transitions_table"}, indent=1)[:1800])


if __name__ == "__main__":
    main()
