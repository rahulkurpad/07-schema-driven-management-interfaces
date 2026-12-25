"""Draw the paper figures from results/summary_*.csv. Output: results/figures/*.pdf and *.png."""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
OUT = RES / "figures"
LEVELS = ["text", "typed", "constrained", "composed", "full"]
COL = {"text": "#999999", "typed": "#56B4E9", "constrained": "#0072B2", "composed": "#E69F00", "full": "#009E73", "frozen": "#D55E00", "lag3": "#CC79A7", "rjsf": "#444444"}
plt.rcParams.update({"pdf.fonttype": 42, "font.size": 8, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})


def rows(name: str) -> list[dict]:
    with open(RES / name) as f:
        return list(csv.DictReader(f))


def save(fig, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight", metadata={"CreationDate": None, "ModDate": None})
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight", dpi=200, metadata={"Software": None})
    plt.close(fig)


def fig_levels() -> None:
    """Three outcome rates for every form, on the synthetic chains (solid) and on the public SchemaStore histories (hatched)."""
    data = {(r["study"], r["ui"], r["metric"]): r for r in rows("summary_correctness.csv")}
    uis = ["text", "typed", "constrained", "composed", "full", "frozen", "lag3", "rjsf"]
    names = {"text": "text-only", "typed": "typed", "constrained": "constr.", "composed": "composed", "full": "full", "frozen": "frozen", "lag3": "every 3", "rjsf": "rjsf"}
    panels = [("invalid_stored", "Invalid input stored", False), ("valid_exact", "Valid input not handled exactly", True), ("migrated_bad_stored", "Stale record stored", False)]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.5), sharey=True)
    for ax, (m, title, invert) in zip(axes, panels):
        for k, study in enumerate(("chain", "public")):
            for i, ui in enumerate(uis):
                r = data.get((study, ui, m))
                if r is None:
                    continue
                v, lo, hi = float(r["rate"]), float(r["lo"]), float(r["hi"])
                if invert:
                    v, lo, hi = 1 - v, 1 - hi, 1 - lo
                ax.bar(i + (k - 0.5) * 0.4, v, width=0.38, color=COL[ui], hatch="" if k == 0 else "///", edgecolor="white", linewidth=0, yerr=[[max(v - lo, 0)], [max(hi - v, 0)]], capsize=1.5, error_kw={"linewidth": 0.6})
        ax.set_xticks(range(len(uis)))
        ax.set_xticklabels([names[u] for u in uis], rotation=55, ha="right")
        ax.set_title(title, fontsize=8)
        ax.set_ylim(0, 1.0)
    axes[0].set_ylabel("Share of instances")
    from matplotlib.patches import Patch
    fig.legend([Patch(facecolor="#777777"), Patch(facecolor="#777777", edgecolor="white", hatch="///")], ["synthetic chains", "public histories"],
               loc="lower center", ncol=2, frameon=False, bbox_to_anchor=(0.5, 1.0), fontsize=7)
    fig.tight_layout()
    save(fig, "fig_levels")


def fig_mix() -> None:
    """Share of changes by operator family: synthetic chain steps against real SchemaStore commits (per-transition mean)."""
    r = rows("summary_history.csv")
    fams = [x["family"] for x in r]
    y = np.arange(len(fams))
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    ax.barh(y - 0.2, [100 * float(x["synthetic_step_share"]) for x in r], height=0.38, color="#0072B2", label="synthetic chain steps")
    ax.barh(y + 0.2, [100 * float(x["public_mean_share"]) for x in r], height=0.38, color="#E69F00", label="real commits (mean per transition)")
    ax.set_yticks(y)
    ax.set_yticklabels(fams)
    ax.invert_yaxis()
    ax.set_xlabel("Share of changes (%)")
    ax.legend(frameon=False, fontsize=6, loc="lower left", bbox_to_anchor=(-0.3, 1.0), ncol=1)
    fig.tight_layout()
    save(fig, "fig_mix")


def fig_agree() -> None:
    """Disagreements between the Python reference validator and Ajv on public schemas, by instance kind."""
    r = [x for x in rows("validator_agreement.csv") if x["study"] == "public" and x["inst"] != "migrated"]
    fig, ax = plt.subplots(figsize=(3.4, 1.8))
    labels = [x["inst"].replace("_", " ") for x in r]
    ok = [float(x["both_valid"]) + float(x["both_invalid"]) for x in r]
    bad = [float(x["ref_valid_ajv_invalid"]) + float(x["ref_invalid_ajv_valid"]) for x in r]
    tot = [a + b for a, b in zip(ok, bad)]
    ax.barh(range(len(r)), [100 * a / t for a, t in zip(ok, tot)], color="#009E73", label="agree")
    ax.barh(range(len(r)), [100 * b / t for b, t in zip(bad, tot)], left=[100 * a / t for a, t in zip(ok, tot)], color="#D55E00", label="oracle valid, Ajv invalid")
    ax.set_yticks(range(len(r)))
    ax.set_yticklabels(labels)
    ax.set_xlim(80, 100)
    ax.set_xlabel("Instances (%)")
    ax.legend(frameon=False, fontsize=6, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=2)
    fig.tight_layout()
    save(fig, "fig_agree")


def fig_drift() -> None:
    d = rows("summary_drift.csv")
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    for ui, label in (("frozen", "frozen at v0"), ("lag3", "refreshed every 3"), ("full", "regenerated")):
        pts = [r for r in d if r["ui"] == ui]
        x = [int(r["step"]) for r in pts]
        y = np.array([float(r["valid_not_exact"]) for r in pts])
        lo = np.array([float(r["lo"]) for r in pts])
        hi = np.array([float(r["hi"]) for r in pts])
        ax.plot(x, y, marker="o", ms=3, color=COL[ui], label=label)
        ax.fill_between(x, lo, hi, color=COL[ui], alpha=0.2, linewidth=0)
    ax.set_xlabel("Schema versions after v0")
    ax.set_ylabel("Valid records not handled exactly")
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()
    save(fig, "fig_drift")


def fig_ops() -> None:
    r = rows("summary_ops.csv")
    r.sort(key=lambda x: float(x["frozen_valid_not_exact"]))
    fig, ax = plt.subplots(figsize=(3.4, 4.4))
    y = np.arange(len(r))
    ax.barh(y - 0.2, [float(x["frozen_valid_not_exact"]) for x in r], height=0.4, color=COL["frozen"], label="valid not exact")
    ax.barh(y + 0.2, [float(x["frozen_invalid_stored"]) for x in r], height=0.4, color=COL["lag3"], label="invalid stored")
    ax.set_yticks(y)
    ax.set_yticklabels([x["op"].replace("_", " ") for x in r])
    ax.set_xlabel("Frozen interface, one change applied")
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    save(fig, "fig_ops")


def fig_markup() -> None:
    data = {(r["study"], r["ui"], r["check"]): float(r["rate"]) for r in rows("summary_markup.csv")}
    checks = ["present", "widget", "required", "constraints"]
    uis = ["text", "typed", "constrained", "full", "frozen", "lag3", "rjsf"]
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    w = 0.12
    for j, ui in enumerate(uis):
        vals = [data.get(("chain", ui, c), np.nan) for c in checks]
        ax.bar(np.arange(len(checks)) + (j - 3) * w, vals, width=w, color=COL[ui], label=ui, linewidth=0)
    ax.set_xticks(range(len(checks)))
    ax.set_xticklabels(["control\npresent", "widget\nmatches", "required\nexposed", "constraints\nexposed"])
    ax.set_ylabel("Share exposed, vs reference model")
    ax.legend(frameon=False, ncol=4, fontsize=6, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout()
    save(fig, "fig_markup")


def fig_public() -> None:
    r = [x for x in rows("summary_coverage.csv") if x["study"] == "public"]
    names = sorted({x["unit"] for x in r})
    fig, ax = plt.subplots(figsize=(3.4, 2.6))
    x = np.arange(len(names))
    for j, ui in enumerate(["typed", "composed", "full"]):
        vals = [float(next(y["leaf_coverage"] for y in r if y["unit"] == n and y["ui"] == ui)) for n in names]
        ax.bar(x + (j - 1) * 0.27, vals, width=0.27, color=COL[ui], label=ui, linewidth=0)
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=60, ha="right")
    ax.set_ylabel("Leaf positions with a control")
    ax.legend(frameon=False, fontsize=6, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout()
    save(fig, "fig_public")


def fig_transitions() -> None:
    """Transition replay: outcome shares of records valid under both versions (left) and of stale and new-only records (right)."""
    r = rows("transition_summary.csv")
    groups = [(g, m) for g in ("rjsf", "jsoneditor") for m in ("load", "typed")]
    cells = [("own", "old", "old rec., old form"), ("cross", "backward", "old rec., new form"), ("own", "new", "new rec., new form"), ("cross", "forward", "new rec., old form")]
    valid_parts = [("exact", "exact", "#009E73"), ("altered", "altered", "#E69F00"), ("rejected_valid", "rejected valid", "#D55E00"),
                   ("not_entered", "not entered", "#999999"), ("failed", "runtime failure or timeout", "#444444")]
    inv_parts = [("rejected_invalid", "rejected", "#009E73"), ("altered_to_valid", "altered to valid", "#E69F00"),
                 ("stored_invalid", "stored invalid", "#D55E00"), ("not_entered", "not entered", "#999999"),
                 ("failed", "runtime failure or timeout", "#444444")]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.3), gridspec_kw={"width_ratios": [1.6, 1]})
    labels, yv, yi, li = [], [], [], []
    for gi, (g, m) in enumerate(groups):
        name = {"rjsf": "rjsf", "jsoneditor": "JSON Editor"}[g] + ", " + m
        for ci, (rel, d, lab) in enumerate(cells):
            sub = [x for x in r if x["generator"] == g and x["mode"] == m and x["relation"] == rel and x["direction"] == d]
            both = [x for x in sub if x["validity"] == "both"]
            tot = {k: sum(int(x[k]) for x in both) for k in ("exact", "altered", "rejected_valid", "not_entered", "runtime_failure", "timeout", "replays")}
            tot["failed"] = tot["runtime_failure"] + tot["timeout"]
            y = gi * 5 + ci
            left = 0.0
            for k, _, col in valid_parts:
                v = tot[k] / tot["replays"] if tot["replays"] else 0
                axes[0].barh(y, v, left=left, color=col, height=0.8, linewidth=0)
                left += v
            labels.append(f"{name}: {lab}" if ci == 0 else lab)
            yv.append(y)
            if rel == "cross":
                bad = [x for x in sub if x["validity"] != "both"]
                t2 = {k: sum(int(x[k]) for x in bad) for k in ("rejected_invalid", "altered_to_valid", "stored_invalid", "runtime_failure", "timeout", "replays", "rejected_valid", "exact", "altered", "not_entered")}
                t2["failed"] = t2["runtime_failure"] + t2["timeout"]
                left = 0.0
                for k, _, col in inv_parts:
                    v = t2[k] / t2["replays"] if t2["replays"] else 0
                    axes[1].barh(y, v, left=left, color=col, height=0.8, linewidth=0)
                    left += v
                yi.append(y)
                li.append(f"{name}: {'stale, new form' if d == 'backward' else 'new-only, old form'} (n={t2['replays']})")
    axes[0].set_yticks(yv)
    axes[0].set_yticklabels(labels, fontsize=6)
    axes[0].invert_yaxis()
    axes[0].set_xlim(0, 1)
    axes[0].set_title("Records valid under both versions", fontsize=8)
    axes[1].set_yticks(yi)
    axes[1].set_yticklabels(li, fontsize=6)
    axes[1].invert_yaxis()
    axes[1].set_xlim(0, 1)
    axes[1].set_title("Records invalid under the form's version", fontsize=8)
    from matplotlib.patches import Patch
    axes[0].legend([Patch(color=c) for _, _, c in valid_parts], [n for _, n, _ in valid_parts], fontsize=6, frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.06))
    axes[1].legend([Patch(color=c) for _, _, c in inv_parts], [n for _, n, _ in inv_parts], fontsize=6, frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.06))
    fig.tight_layout()
    save(fig, "fig_transitions")


if __name__ == "__main__":
    for f in (fig_levels, fig_mix, fig_agree, fig_drift, fig_ops, fig_markup, fig_public, fig_transitions):
        f()
    print("figures written to", OUT)
