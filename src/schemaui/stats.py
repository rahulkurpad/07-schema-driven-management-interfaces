"""Small statistics helpers: Wilson intervals and cluster bootstrap intervals."""

from __future__ import annotations

import math

import numpy as np

Z95 = 1.959963984540054


def wilson(k: float, n: float, z: float = Z95) -> tuple[float, float, float]:
    """Return (proportion, lower, upper) for k successes in n trials."""
    if n <= 0:
        return (math.nan, math.nan, math.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (p, max(0.0, c - h), min(1.0, c + h))


def cluster_ratio_ci(num: np.ndarray, den: np.ndarray, rng: np.random.Generator, b: int = 2000) -> tuple[float, float, float]:
    """Ratio of sums with a percentile bootstrap interval that resamples whole clusters."""
    num = np.asarray(num, float)
    den = np.asarray(den, float)
    if den.sum() == 0:
        return (math.nan, math.nan, math.nan)
    point = num.sum() / den.sum()
    idx = rng.integers(0, len(num), size=(b, len(num)))
    d = den[idx].sum(axis=1)
    est = np.where(d > 0, num[idx].sum(axis=1) / np.where(d > 0, d, 1), np.nan)
    lo, hi = np.nanpercentile(est, [2.5, 97.5])
    return (float(point), float(lo), float(hi))


def paired_diff(num_a, den_a, num_b, den_b, rng: np.random.Generator, b: int = 2000) -> dict:
    """Cluster-paired difference of ratios A minus B with a percentile bootstrap interval over clusters."""
    na, da, nb, db = (np.asarray(x, float) for x in (num_a, den_a, num_b, den_b))
    ok = (da > 0) & (db > 0)
    na, da, nb, db = na[ok], da[ok], nb[ok], db[ok]
    if len(na) == 0:
        return {"diff": math.nan, "lo": math.nan, "hi": math.nan, "clusters": 0}
    point = na.sum() / da.sum() - nb.sum() / db.sum()
    idx = rng.integers(0, len(na), size=(b, len(na)))
    est = na[idx].sum(axis=1) / da[idx].sum(axis=1) - nb[idx].sum(axis=1) / db[idx].sum(axis=1)
    lo, hi = np.percentile(est, [2.5, 97.5])
    return {"diff": float(point), "lo": float(lo), "hi": float(hi), "clusters": int(len(na))}


def slope_ci(x: np.ndarray, num: np.ndarray, den: np.ndarray, rng: np.random.Generator, b: int = 2000) -> tuple[float, float, float]:
    """Least-squares slope of rate on x. num and den are shaped (clusters, len(x)). Resamples clusters."""
    x = np.asarray(x, float)

    def slope(nm, dn):
        rate = nm.sum(axis=0) / np.maximum(dn.sum(axis=0), 1)
        return float(np.polyfit(x, rate, 1)[0])

    point = slope(num, den)
    idx = rng.integers(0, num.shape[0], size=(b, num.shape[0]))
    est = [slope(num[i], den[i]) for i in idx]
    lo, hi = np.percentile(est, [2.5, 97.5])
    return (point, float(lo), float(hi))


def group_diffs(na, da, nb, db, groups) -> dict[str, float]:
    """Per-group difference of ratios of sums (A minus B)."""
    na, da, nb, db = (np.asarray(x, float) for x in (na, da, nb, db))
    groups = np.asarray(groups)
    out = {}
    for g in sorted(set(groups.tolist())):
        m = (groups == g) & (da > 0) & (db > 0)
        if m.any():
            out[g] = float(na[m].sum() / da[m].sum() - nb[m].sum() / db[m].sum())
    return out
