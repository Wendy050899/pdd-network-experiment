"""Statistical helpers used by the analysis modules.

The project intentionally keeps inference transparent:

* individually randomised binary / continuous outcomes -> analytic two-sample
  tests (two-proportion z, Welch t)
* cluster randomised or event-ratio outcomes -> unit-level bootstrap, where the
  resampling unit is the actual randomisation unit (user or community)

All bootstrap routines are deterministic given a numpy Generator.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests


@dataclass
class EffectResult:
    control: float
    treatment: float
    effect: float
    se: float
    ci_low: float
    ci_high: float
    p_value: float
    method: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def two_proportion_test(y: np.ndarray, t: np.ndarray) -> EffectResult:
    y = np.asarray(y, dtype=float)
    t = np.asarray(t, dtype=int)
    y1, y0 = y[t == 1], y[t == 0]
    n1, n0 = len(y1), len(y0)
    p1 = float(y1.mean()) if n1 else float("nan")
    p0 = float(y0.mean()) if n0 else float("nan")
    diff = p1 - p0
    se = float(np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)) if n1 and n0 else float("nan")
    if se and se > 0:
        z = diff / se
        p_value = float(2 * stats.norm.sf(abs(z)))
        crit = float(stats.norm.ppf(0.975))
        ci_low, ci_high = diff - crit * se, diff + crit * se
    else:
        p_value = float("nan")
        ci_low = ci_high = float("nan")
    return EffectResult(p0, p1, diff, se, ci_low, ci_high, p_value, "two_proportion_z")


def welch_test(y: np.ndarray, t: np.ndarray) -> EffectResult:
    y = np.asarray(y, dtype=float)
    t = np.asarray(t, dtype=int)
    y1, y0 = y[t == 1], y[t == 0]
    n1, n0 = len(y1), len(y0)
    m1, m0 = float(y1.mean()), float(y0.mean())
    v1, v0 = float(y1.var(ddof=1)), float(y0.var(ddof=1))
    diff = m1 - m0
    se2 = v1 / n1 + v0 / n0
    se = float(np.sqrt(se2))
    if se > 0:
        df = se2**2 / ((v1 / n1) ** 2 / (n1 - 1) + (v0 / n0) ** 2 / (n0 - 1))
        t_stat = diff / se
        p_value = float(2 * stats.t.sf(abs(t_stat), df))
        crit = float(stats.t.ppf(0.975, df))
        ci_low, ci_high = diff - crit * se, diff + crit * se
    else:
        p_value = float("nan")
        ci_low = ci_high = float("nan")
    return EffectResult(m0, m1, diff, se, ci_low, ci_high, p_value, "welch_t")


def cluster_robust_mean_diff(
    y: np.ndarray,
    t: np.ndarray,
    clusters: np.ndarray,
) -> EffectResult:
    """Cluster-robust difference in means for individually randomised outcomes.

    The treatment is at user level but outcomes can be correlated within
    communities.  This is the OLS cluster-sandwich variance for a binary
    treatment coefficient; it is used for the A/A test and as a sensitivity
    check for user-level inference.
    """
    y = np.asarray(y, dtype=float)
    t = np.asarray(t, dtype=float)
    clusters = np.asarray(clusters)
    n = len(y)
    n1, n0 = int((t == 1).sum()), int((t == 0).sum())
    if n1 == 0 or n0 == 0:
        return EffectResult(float("nan"), float("nan"), float("nan"), float("nan"), float("nan"), float("nan"), float("nan"), "cluster_robust_mean_diff")
    mean1, mean0 = float(y[t == 1].mean()), float(y[t == 0].mean())
    diff = mean1 - mean0
    fitted = np.where(t == 1, mean1, mean0)
    resid = y - fitted
    s = t - float(t.mean())
    # Aggregate score contributions within each cluster.
    scores = pd.Series(s * resid).groupby(clusters).sum().to_numpy(dtype=float)
    g = len(scores)
    denom = float((s**2).sum())
    var = float((scores**2).sum()) / (denom**2) if denom > 0 else float("nan")
    if g > 1:
        var *= g / (g - 1)
    se = math.sqrt(var) if var > 0 else float("nan")
    if se > 0:
        z = diff / se
        p_value = float(2 * stats.norm.sf(abs(z)))
        crit = float(stats.norm.ppf(0.975))
        ci_low, ci_high = diff - crit * se, diff + crit * se
    else:
        p_value = float("nan")
        ci_low = ci_high = float("nan")
    return EffectResult(mean0, mean1, diff, se, ci_low, ci_high, p_value, "cluster_robust_mean_diff")


def bootstrap_ratio_diff_by_unit(
    unit_df: pd.DataFrame,
    numerator_col: str = "numerator",
    denominator_col: str = "denominator",
    treatment_col: str = "treatment",
    n_boot: int = 3000,
    rng: np.random.Generator | None = None,
) -> EffectResult:
    """Bootstrap a difference in ratio-of-totals across randomisation units.

    unit_df must contain one row per randomisation unit (user or community).
    Units with zero denominator are allowed and should be included so that the
    estimate reflects the full randomised population.  The bootstrap resamples
    units with replacement within arm.
    """
    rng = rng or np.random.default_rng(20250901)
    d = unit_df[[numerator_col, denominator_col, treatment_col]].copy()
    d[numerator_col] = pd.to_numeric(d[numerator_col], errors="coerce").fillna(0.0)
    d[denominator_col] = pd.to_numeric(d[denominator_col], errors="coerce").fillna(0.0)
    is_t = d[treatment_col].astype(int).to_numpy() == 1
    num0 = d.loc[~is_t, numerator_col].to_numpy(dtype=float)
    den0 = d.loc[~is_t, denominator_col].to_numpy(dtype=float)
    num1 = d.loc[is_t, numerator_col].to_numpy(dtype=float)
    den1 = d.loc[is_t, denominator_col].to_numpy(dtype=float)
    ratio0 = float(num0.sum() / den0.sum()) if den0.sum() > 0 else float("nan")
    ratio1 = float(num1.sum() / den1.sum()) if den1.sum() > 0 else float("nan")
    effect = ratio1 - ratio0
    n0, n1 = len(num0), len(num1)
    diffs = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        i0 = rng.integers(0, n0, n0)
        i1 = rng.integers(0, n1, n1)
        r0 = num0[i0].sum() / den0[i0].sum() if den0[i0].sum() > 0 else np.nan
        r1 = num1[i1].sum() / den1[i1].sum() if den1[i1].sum() > 0 else np.nan
        diffs[b] = r1 - r0
    se = float(np.nanstd(diffs, ddof=1))
    ci_low, ci_high = np.nanpercentile(diffs, [2.5, 97.5])
    if se > 0:
        p_value = float(2 * stats.norm.sf(abs(effect / se)))
    else:
        p_value = float("nan")
    return EffectResult(ratio0, ratio1, effect, se, float(ci_low), float(ci_high), p_value, "unit_bootstrap_ratio")


def bootstrap_cluster_mean_diff(
    cluster_df: pd.DataFrame,
    outcome_col: str,
    treatment_col: str,
    n_boot: int = 3000,
    rng: np.random.Generator | None = None,
) -> EffectResult:
    """Bootstrap a difference in weighted user means at the cluster level."""
    d = cluster_df[[outcome_col, treatment_col]].copy()
    # cluster_df must have one row per cluster with the mean outcome and n.
    # It is a convenience wrapper for ratio-of-totals; denominator is 1.
    d["numerator"] = pd.to_numeric(d[outcome_col], errors="coerce").fillna(0.0)
    d["denominator"] = 1.0
    return bootstrap_ratio_diff_by_unit(
        d.rename(columns={treatment_col: "treatment"}),
        n_boot=n_boot,
        rng=rng,
    )


def srm_chi_square(observed: list[int] | np.ndarray, expected_ratio: float = 0.5) -> dict[str, float]:
    obs = np.asarray(observed, dtype=float)
    total = obs.sum()
    expected = np.array([total * expected_ratio, total * (1 - expected_ratio)])
    chi2 = float(np.sum((obs - expected) ** 2 / expected))
    p_value = float(stats.chi2.sf(chi2, df=1))
    return {
        "observed_control": float(obs[0]),
        "observed_treatment": float(obs[1]),
        "expected_control": float(expected[0]),
        "expected_treatment": float(expected[1]),
        "chi2": chi2,
        "p_value": p_value,
    }


def holm_adjust(p_values: list[float]) -> list[float]:
    arr = np.asarray(p_values, dtype=float)
    mask = ~np.isnan(arr)
    adjusted = np.full(len(arr), np.nan, dtype=float)
    if mask.any():
        adjusted[mask] = multipletests(arr[mask], method="holm")[1]
    return adjusted.tolist()


def wilson_interval(x: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = x / n
    denom = 1 + z**2 / n
    center = (p + z**2 / (2 * n)) / denom
    half = z * np.sqrt((p * (1 - p) + z**2 / (4 * n)) / n) / denom
    return (float(center - half), float(center + half))
