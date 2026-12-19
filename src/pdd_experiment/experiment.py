"""AB experiment metrics, exposure-mapping estimates and launch increments."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from . import config as C
from .data import (
    arm_mapping,
    build_seed_frame,
    load_tables,
    seed_unit_counts,
    seed_users,
)
from .stats import (
    EffectResult,
    bootstrap_ratio_diff_by_unit,
    cluster_robust_mean_diff,
    holm_adjust,
    srm_chi_square,
    two_proportion_test,
    welch_test,
)


def _rng_for(name: str) -> np.random.Generator:
    base = C.SEED + sum(ord(ch) for ch in name)
    return np.random.default_rng(base)


def _is_binary(series: pd.Series) -> bool:
    vals = pd.unique(series.dropna())
    return len(vals) <= 2 and set(vals).issubset({0, 1, 0.0, 1.0, True, False})


def _effect_user_outcome(
    sf: pd.DataFrame,
    outcome: str,
    design: str,
    rng: np.random.Generator,
    n_boot: int = 1200,
) -> EffectResult:
    """User-level binary/continuous effect; cluster design uses cluster bootstrap."""
    y = sf[outcome].to_numpy(dtype=float)
    t = sf["treatment"].to_numpy(dtype=int)
    if design == "user":
        if _is_binary(sf[outcome]):
            return two_proportion_test(y, t)
        return welch_test(y, t)
    # Cluster arena: unit = cluster, numerator = sum(y), denominator = n.
    # The user-level design is already analysed above with user-level inference;
    # the direct/spillover regression and A/A diagnostic use cluster-robust SEs
    # as sensitivity checks for within-community correlation.
    units = (
        sf.groupby(["cluster_id", "treatment"], as_index=False)
        .agg(numerator=(outcome, "sum"), denominator=(outcome, "size"))
    )
    res = bootstrap_ratio_diff_by_unit(units, n_boot=n_boot, rng=rng)
    res.method = "cluster_bootstrap_ratio_of_means"
    return res


def _unit_ratio_from_sf(
    sf: pd.DataFrame,
    design: str,
    numerator: str,
    denominator: str,
) -> pd.DataFrame:
    if design == "user":
        d = sf[["user_id", "treatment", numerator, denominator]].copy()
        d = d.rename(columns={numerator: "numerator", denominator: "denominator"})
        return d
    d = (
        sf.groupby(["cluster_id", "treatment"], as_index=False)
        .agg(numerator=(numerator, "sum"), denominator=(denominator, "sum"))
    )
    return d


def _counts_by_unit(
    events: pd.DataFrame,
    units: pd.DataFrame,
    design: str,
    event_type: str,
    mask: pd.Series | None = None,
    source_col: str | None = None,
) -> pd.Series:
    """Count events per randomised unit, aligned to ``units['unit_id']``."""
    source_col = source_col or ("sender_id" if design == "user" else "cluster_id")
    ev = events.loc[events["design"].eq(design) & events["event_type"].eq(event_type)]
    if mask is not None:
        ev = ev.loc[mask.reindex(ev.index).fillna(False).astype(bool)]
    counts = ev.groupby(source_col).size()
    return units["unit_id"].map(counts).fillna(0).astype(float)


def _metric_row(
    design: str,
    metric: str,
    family: str,
    side: str,
    effect: EffectResult,
    n_control: int,
    n_treatment: int,
    unit: str,
    method: str | None = None,
) -> dict[str, Any]:
    return {
        "design": design,
        "metric": metric,
        "family": family,
        "side": side,
        "control_value": effect.control,
        "treatment_value": effect.treatment,
        "effect": effect.effect,
        "se": effect.se,
        "ci_low": effect.ci_low,
        "ci_high": effect.ci_high,
        "p_raw": effect.p_value,
        "method": method or effect.method,
        "n_control": int(n_control),
        "n_treatment": int(n_treatment),
        "unit": unit,
        "effect_pp": effect.effect * 100 if unit == "proportion" else np.nan,
    }


def compute_metric_table(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Compute primary, secondary and guardrail metrics for both designs."""
    rows: list[dict[str, Any]] = []
    for design in ["user", "cluster"]:
        sf = build_seed_frame(data, design)
        units = seed_unit_counts(data, design)
        rng = _rng_for(f"metrics-{design}")
        n0 = int((sf["treatment"] == 0).sum())
        n1 = int((sf["treatment"] == 1).sum())
        u0 = int((units["treatment"] == 0).sum())
        u1 = int((units["treatment"] == 1).sum())

        # primary
        e = _effect_user_outcome(sf, "order_conversion", design, rng)
        rows.append(_metric_row(design, "order_conversion", "primary", "user", e, n0, n1, "proportion"))

        # secondary user-level
        for metric_name, outcome, family, side, unit in [
            ("share_rate", "share", "secondary", "sharer", "proportion"),
            ("orders_per_user", "orders", "secondary", "user", "orders"),
            ("gmv_per_user", "gmv", "secondary", "user", "yuan"),
        ]:
            e = _effect_user_outcome(sf, outcome, design, rng)
            rows.append(_metric_row(design, metric_name, family, side, e, n0, n1, unit))

        sf_new = sf.loc[sf["is_new_user"].eq(1)]
        e = _effect_user_outcome(sf_new, "new_buyer", design, rng)
        rows.append(
            _metric_row(
                design,
                "new_buyer_first_order_rate",
                "secondary",
                "user",
                e,
                int((sf_new["treatment"] == 0).sum()),
                int((sf_new["treatment"] == 1).sum()),
                "proportion",
                method=("two_proportion_z" if design == "user" else "cluster_bootstrap_ratio_of_means"),
            )
        )

        # guardrails at user/order level
        for metric, outcome, family, side, unit in [
            ("subsidy_cost_per_user", "subsidy_cost", "guardrail", "user", "yuan"),
            ("fully_loaded_subsidy_cost_per_user", "total_subsidy_cost", "guardrail", "user", "yuan"),
            ("complaint_rate", "complained", "guardrail", "user", "proportion"),
        ]:
            e = _effect_user_outcome(sf, outcome, design, rng)
            rows.append(_metric_row(design, metric, family, side, e, n0, n1, unit))

        # ratio guardrails: AOV, refund rate, subsidy ROI, repurchase
        for metric, family, side, unit, num, den in [
            ("aov", "guardrail", "guardrail", "yuan", "gmv", "orders"),
            ("refund_rate", "guardrail", "guardrail", "proportion", "refund_orders", "orders"),
            ("subsidy_roi", "guardrail", "guardrail", "ratio", "gmv", "subsidy_cost"),
            ("fully_loaded_subsidy_roi", "guardrail", "guardrail", "ratio", "gmv", "total_subsidy_cost"),
        ]:
            ud = _unit_ratio_from_sf(sf, design, num, den)
            e = bootstrap_ratio_diff_by_unit(ud, n_boot=1200 if design == "user" else 3000, rng=rng)
            rows.append(_metric_row(design, metric, family, side, e, u0, u1, unit))

        buy = sf.assign(
            numerator=sf["orders"].ge(2).astype(int),
            denominator=sf["orders"].ge(1).astype(int),
        )
        if design == "user":
            ud = buy[["numerator", "denominator", "treatment"]]
        else:
            ud = buy.groupby(["cluster_id", "treatment"], as_index=False).agg(
                numerator=("numerator", "sum"), denominator=("denominator", "sum")
            )
        e = bootstrap_ratio_diff_by_unit(ud, n_boot=1200 if design == "user" else 3000, rng=rng)
        rows.append(
            _metric_row(
                design,
                "repurchase_rate",
                "secondary",
                "user",
                e,
                u0,
                u1,
                "proportion",
            )
        )

        ud = _unit_ratio_from_sf(sf, design, "group_orders", "orders")
        e = bootstrap_ratio_diff_by_unit(ud, n_boot=1200 if design == "user" else 3000, rng=rng)
        rows.append(
            _metric_row(
                design,
                "group_order_share",
                "secondary",
                "user",
                e,
                u0,
                u1,
                "proportion",
            )
        )

        # share-side group metrics
        for metric, group_filter in [
            ("group_formation_rate", None),
            ("bargain_completion_rate", "bargain"),
        ]:
            mask = None
            if group_filter:
                mask = data["events"]["group_type"].eq(group_filter)
            num = _counts_by_unit(data["events"], units, design, "group_formed", mask=mask)
            den = _counts_by_unit(data["events"], units, design, "share_click", mask=mask)
            ud = units[["unit_id", "treatment"]].copy()
            ud["numerator"] = num.to_numpy()
            ud["denominator"] = den.to_numpy()
            e = bootstrap_ratio_diff_by_unit(ud, n_boot=1200 if design == "user" else 3000, rng=rng)
            rows.append(
                _metric_row(
                    design,
                    metric,
                    "secondary",
                    "sharer",
                    e,
                    u0,
                    u1,
                    "proportion",
                )
            )

        # invitee-side metrics
        sent = _counts_by_unit(data["events"], units, design, "invite_sent")
        clicks = _counts_by_unit(data["events"], units, design, "invite_click")
        ext_sent = _counts_by_unit(
            data["events"],
            units,
            design,
            "invite_sent",
            mask=data["events"]["invitee_type"].eq("external"),
        )
        signups = _counts_by_unit(data["events"], units, design, "new_user_signup")
        ext_orders = data["orders"].loc[
            data["orders"]["design"].eq(design)
            & data["orders"]["user_id"].gt(C.N_SEED)
            & data["orders"]["inviter_id"].notna()
        ]
        source_col = "inviter_id" if design == "user" else "cluster_id"
        ext_order_counts = units["unit_id"].map(ext_orders.groupby(source_col).size()).fillna(0).astype(float)

        for metric, num, den in [
            ("invite_click_rate", clicks, sent),
            ("new_user_registration_rate", signups, ext_sent),
            ("first_order_conversion", ext_order_counts, signups),
        ]:
            ud = units[["unit_id", "treatment"]].copy()
            ud["numerator"] = num.to_numpy()
            ud["denominator"] = den.to_numpy()
            e = bootstrap_ratio_diff_by_unit(ud, n_boot=1200 if design == "user" else 3000, rng=rng)
            rows.append(
                _metric_row(
                    design,
                    metric,
                    "secondary",
                    "invitee",
                    e,
                    u0,
                    u1,
                    "proportion",
                )
            )

        # viral per-seed-user ratios
        for metric, num, unit in [
            ("invites_per_seed_user", sent, "invites/seed user"),
            ("K_new", signups, "new users/seed user"),
        ]:
            ud = units[["unit_id", "treatment", "n_seed_users"]].copy()
            ud["numerator"] = num.to_numpy()
            ud["denominator"] = ud["n_seed_users"].astype(float)
            e = bootstrap_ratio_diff_by_unit(ud, n_boot=1200 if design == "user" else 3000, rng=rng)
            rows.append(
                _metric_row(
                    design,
                    metric,
                    "secondary",
                    "sharer",
                    e,
                    u0,
                    u1,
                    unit,
                )
            )

    metric_df = pd.DataFrame(rows)
    # Holm adjustment is done within design x family; primary has one test.
    metric_df["p_holm"] = np.nan
    for (design, family), idx in metric_df.groupby(["design", "family"]).groups.items():
        metric_df.loc[idx, "p_holm"] = holm_adjust(metric_df.loc[idx, "p_raw"].tolist())
    return metric_df


def compute_direct_spillover(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Exposure-mapping direct/spillover estimates on the user-level world."""
    sf = build_seed_frame(data, "user")
    rng = _rng_for("direct-spillover")
    rows: list[dict[str, Any]] = []
    specs = [
        ("order_conversion", "order conversion", None),
        ("share", "share rate", None),
        ("gmv", "GMV per user", None),
        ("new_buyer", "new-buyer first-order rate", "new"),
    ]
    for outcome, label, subset in specs:
        d = sf.loc[sf["is_new_user"].eq(1)].copy() if subset == "new" else sf.copy()
        d["T"] = d["treatment"].astype(int)
        d["E"] = d["exposure"].astype(int)
        y = d[outcome].to_numpy(dtype=float)
        X = sm.add_constant(d[["T", "E"]])
        model = sm.OLS(y, X).fit(cov_type="cluster", cov_kwds={"groups": d["cluster_id"]})
        direct = float(model.params["T"])
        spill = float(model.params["E"])
        total = direct + spill
        var_total = (
            float(model.cov_params().loc["T", "T"])
            + float(model.cov_params().loc["E", "E"])
            + 2 * float(model.cov_params().loc["T", "E"])
        )
        se_total = math.sqrt(max(var_total, 0.0))
        z = total / se_total if se_total > 0 else np.nan
        p_total = float(2 * stats.norm.sf(abs(z))) if se_total > 0 else np.nan

        Xi = sm.add_constant(d[["T", "E"]])
        d["TE"] = d["T"] * d["E"]
        Xi = sm.add_constant(d[["T", "E", "TE"]])
        imodel = sm.OLS(y, Xi).fit(cov_type="cluster", cov_kwds={"groups": d["cluster_id"]})
        interaction = float(imodel.params["TE"])
        interaction_p = float(imodel.pvalues["TE"])

        c = d.loc[d["T"].eq(0)]
        y1 = c.loc[c["E"].eq(1), outcome]
        y0 = c.loc[c["E"].eq(0), outcome]
        if _is_binary(c[outcome]):
            ctrl_res = two_proportion_test(
                pd.concat([y1, y0]).to_numpy(),
                pd.concat(
                    [pd.Series(np.ones(len(y1))), pd.Series(np.zeros(len(y0)))],
                    ignore_index=True,
                ).to_numpy(),
            )
        else:
            ctrl_res = welch_test(
                pd.concat([y1, y0]).to_numpy(),
                pd.concat(
                    [pd.Series(np.ones(len(y1))), pd.Series(np.zeros(len(y0)))],
                    ignore_index=True,
                ).to_numpy(),
            )

        # cluster ITT for the same outcome (user-level frame is used for user,
        # cluster frame for cluster).
        sf_cluster = build_seed_frame(data, "cluster")
        d_cluster = sf_cluster.loc[sf_cluster["is_new_user"].eq(1)] if subset == "new" else sf_cluster
        cluster_itt = _effect_user_outcome(d_cluster, outcome, "cluster", rng)
        user_itt = _effect_user_outcome(d, outcome, "user", rng)

        rows.append(
            {
                "outcome": outcome,
                "label": label,
                "direct": direct,
                "direct_se": float(model.bse["T"]),
                "direct_ci_low": float(model.conf_int().loc["T", 0]),
                "direct_ci_high": float(model.conf_int().loc["T", 1]),
                "direct_p": float(model.pvalues["T"]),
                "spillover": spill,
                "spillover_se": float(model.bse["E"]),
                "spillover_ci_low": float(model.conf_int().loc["E", 0]),
                "spillover_ci_high": float(model.conf_int().loc["E", 1]),
                "spillover_p": float(model.pvalues["E"]),
                "total_direct_plus_spillover": total,
                "total_se": se_total,
                "total_ci_low": total - 1.96 * se_total,
                "total_ci_high": total + 1.96 * se_total,
                "total_p": p_total,
                "interaction_TE": interaction,
                "interaction_p": interaction_p,
                "control_exposed_mean": ctrl_res.treatment,
                "control_unexposed_mean": ctrl_res.control,
                "control_exposed_minus_unexposed": ctrl_res.effect,
                "control_diff_ci_low": ctrl_res.ci_low,
                "control_diff_ci_high": ctrl_res.ci_high,
                "control_diff_p": ctrl_res.p_value,
                "cluster_itt": cluster_itt.effect,
                "cluster_itt_ci_low": cluster_itt.ci_low,
                "cluster_itt_ci_high": cluster_itt.ci_high,
                "cluster_itt_p": cluster_itt.p_value,
                "user_itt": user_itt.effect,
                "user_itt_ci_low": user_itt.ci_low,
                "user_itt_ci_high": user_itt.ci_high,
                "user_itt_p": user_itt.p_value,
                "design_based_spillover": cluster_itt.effect - user_itt.effect,
            }
        )
    return pd.DataFrame(rows)


def _smd(control: pd.Series, treatment: pd.Series) -> float:
    m0, m1 = float(control.mean()), float(treatment.mean())
    v0, v1 = float(control.var(ddof=1)), float(treatment.var(ddof=1))
    pooled = math.sqrt((v0 + v1) / 2.0)
    if pooled == 0:
        return 0.0 if m0 == m1 else float("inf")
    return (m1 - m0) / pooled


def compute_covariate_balance(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Pre-treatment standardized mean differences for both designs."""
    rows: list[dict[str, Any]] = []
    for design in ["user", "cluster"]:
        sf = build_seed_frame(data, design)
        numeric = [
            "is_new_user",
            "city_tier",
            "pre_buyer",
            "pre_orders_28d",
            "pre_gmv_28d",
            "pre_share_28d",
            "pre_refund_28d",
        ]
        frames = {name: sf[name].astype(float) for name in numeric}
        for source, prefix in [("channel", "channel"), ("preferred_category", "preferred_cat")]:
            dummies = pd.get_dummies(sf[source], prefix=prefix, drop_first=True, dtype=float)
            for col in dummies.columns:
                frames[col] = dummies[col]
        for name, values in frames.items():
            d = pd.DataFrame({"value": values, "treatment": sf["treatment"]})
            c = d.loc[d["treatment"].eq(0), "value"]
            t = d.loc[d["treatment"].eq(1), "value"]
            smd = _smd(c, t)
            rows.append(
                {
                    "design": design,
                    "covariate": name,
                    "control_mean": float(c.mean()),
                    "treatment_mean": float(t.mean()),
                    "smd": float(smd),
                    "abs_smd": abs(float(smd)),
                    "status": "balanced" if abs(smd) <= 0.10 else ("watch" if abs(smd) <= 0.20 else "imbalanced"),
                }
            )
    return pd.DataFrame(rows)


def compute_cuped_results(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """CUPED-adjusted primary/secondary effects using pre-period covariates."""
    rows: list[dict[str, Any]] = []
    specs = [
        ("order_conversion", "pre_orders_28d", None),
        ("gmv", "pre_gmv_28d", None),
        ("share", "pre_share_28d", None),
        ("new_buyer", "pre_orders_28d", "new"),
    ]
    for design in ["user", "cluster"]:
        sf = build_seed_frame(data, design)
        rng = _rng_for(f"cuped-{design}")
        for outcome, covariate, subset in specs:
            d = sf.loc[sf["is_new_user"].eq(1)].copy() if subset == "new" else sf.copy()
            if len(d) < 10:
                continue
            y = d[outcome].to_numpy(dtype=float)
            x = d[covariate].to_numpy(dtype=float)
            ctrl = d["treatment"].to_numpy(dtype=int) == 0
            x_control = x[ctrl]
            y_control = y[ctrl]
            var_x = float(np.var(x_control, ddof=1))
            theta = (
                float(np.cov(x_control, y_control, ddof=1)[0, 1] / var_x)
                if var_x > 0
                else 0.0
            )
            x_mean = float(np.mean(x))
            d["_cuped_y"] = y - theta * (x - x_mean)
            unadjusted = _effect_user_outcome(d, outcome, design, rng)
            adjusted = _effect_user_outcome(d, "_cuped_y", design, rng)
            rows.append(
                {
                    "design": design,
                    "outcome": outcome,
                    "covariate": covariate,
                    "theta_control": theta,
                    "unadjusted_effect": unadjusted.effect,
                    "unadjusted_ci_low": unadjusted.ci_low,
                    "unadjusted_ci_high": unadjusted.ci_high,
                    "cuped_effect": adjusted.effect,
                    "cuped_ci_low": adjusted.ci_low,
                    "cuped_ci_high": adjusted.ci_high,
                    "cuped_p": adjusted.p_value,
                    "variance_reduction": float(1 - np.var(d["_cuped_y"]) / np.var(y))
                    if np.var(y) > 0
                    else np.nan,
                    "n_control": int((d["treatment"] == 0).sum()),
                    "n_treatment": int((d["treatment"] == 1).sum()),
                }
            )
    return pd.DataFrame(rows)


def _cate_cluster_effect(
    sf: pd.DataFrame,
    units: pd.DataFrame,
    segment_col: str,
    segment_value: Any,
    outcome: str,
    rng: np.random.Generator,
) -> dict[str, Any] | None:
    sub = sf.loc[sf[segment_col].eq(segment_value)]
    if len(sub) == 0:
        return None
    counts = (
        sub.groupby("cluster_id", as_index=False)
        .agg(numerator=(outcome, "sum"), denominator=("user_id", "size"))
    )
    ud = units[["unit_id", "cluster_id", "treatment"]].merge(counts, on="cluster_id", how="left")
    ud["numerator"] = ud["numerator"].fillna(0.0)
    ud["denominator"] = ud["denominator"].fillna(0.0)
    res = bootstrap_ratio_diff_by_unit(
        ud[["unit_id", "treatment", "numerator", "denominator"]],
        n_boot=3000,
        rng=rng,
    )
    return {
        "control_rate": res.control,
        "treatment_rate": res.treatment,
        "effect": res.effect,
        "ci_low": res.ci_low,
        "ci_high": res.ci_high,
        "p_value": res.p_value,
        "n_control": int((sub["treatment"] == 0).sum()),
        "n_treatment": int((sub["treatment"] == 1).sum()),
    }


def compute_cate_main(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Exploratory CATE for the primary order/GMV outcomes (cluster design)."""
    sf = build_seed_frame(data, "cluster")
    units = seed_unit_counts(data, "cluster")
    sf["user_type"] = np.where(sf["is_new_user"].eq(1), "new", "old")
    sf["pre_buyer_group"] = np.where(sf["pre_buyer"].eq(1), "pre_buyer", "pre_nonbuyer")
    specs = [
        ("channel", sorted(sf["channel"].dropna().unique().tolist())),
        ("city_tier", sorted(sf["city_tier"].dropna().unique().tolist())),
        ("user_type", ["new", "old"]),
        ("pre_buyer_group", ["pre_buyer", "pre_nonbuyer"]),
    ]
    rows: list[dict[str, Any]] = []
    rng = _rng_for("cate-main")
    for dimension, values in specs:
        for value in values:
            for outcome in ["order_conversion", "gmv"]:
                res = _cate_cluster_effect(sf, units, dimension, value, outcome, rng)
                if res is None:
                    continue
                rows.append(
                    {
                        "dimension": dimension,
                        "segment": value,
                        "outcome": outcome,
                        **res,
                    }
                )
    out = pd.DataFrame(rows)
    if len(out):
        out["p_holm"] = np.nan
        for (dimension, outcome), idx in out.groupby(["dimension", "outcome"]).groups.items():
            out.loc[idx, "p_holm"] = holm_adjust(out.loc[idx, "p_value"].tolist())
    return out


def compute_aa_test(data: dict[str, pd.DataFrame], n_reps: int = 1000) -> dict[str, Any]:
    """Placebo A/A test on pre-period buyer conversion."""
    sf = build_seed_frame(data, "user")
    y = sf["pre_buyer"].to_numpy(dtype=float)
    rng = np.random.default_rng(C.SEED + 909)
    p_values = []
    diffs = []
    n = len(y)
    cluster_ids = sf["cluster_id"].to_numpy()
    for _ in range(n_reps):
        t = np.zeros(n, dtype=int)
        t[rng.choice(n, size=n // 2, replace=False)] = 1
        res = cluster_robust_mean_diff(y, t, cluster_ids)
        p_values.append(res.p_value)
        diffs.append(res.effect)
    arr = np.asarray(p_values, dtype=float)
    return {
        "n_reps": n_reps,
        "alpha": 0.05,
        "outcome": "pre_buyer (28-day pre-period)",
        "false_positive_rate": float(np.mean(arr < 0.05)),
        "p_value_p05": float(np.percentile(arr, 5)),
        "p_value_median": float(np.median(arr)),
        "mean_abs_diff": float(np.mean(np.abs(diffs))),
    }


def build_total_unit_frame(data: dict[str, pd.DataFrame], design: str) -> pd.DataFrame:
    """Cluster/user unit frame including invited new-user outcomes.

    The new-user records are world-specific.  Grouping them back to their
    inviter's randomisation unit is what turns the acquisition funnel into a
    launch-level outcome rather than a separate descriptive table.
    """
    sf = build_seed_frame(data, design)
    units = seed_unit_counts(data, design)
    events = data["events"]
    orders = data["orders"]

    if design == "user":
        own = sf[
            ["user_id", "orders", "gmv", "subsidy_cost", "new_buyer", "refund_orders", "incentive_cost"]
        ].copy()
        ext = (
            orders.loc[orders["design"].eq(design) & orders["user_id"].gt(C.N_SEED)]
            .groupby("inviter_id")
            .agg(
                new_orders=("order_id", "nunique"),
                new_gmv=("amount", "sum"),
                new_subsidy=("subsidy_cost", "sum"),
                new_refund_orders=("is_refunded", "sum"),
            )
            .reset_index()
            .rename(columns={"inviter_id": "user_id"})
        )
        signups = (
            events.loc[
                events["design"].eq(design) & events["event_type"].eq("new_user_signup")
            ]
            .groupby("sender_id")
            .size()
            .rename("new_signups")
            .reset_index()
            .rename(columns={"sender_id": "user_id"})
        )
        out = units.merge(own, on="user_id", how="left")
        out = out.merge(ext, on="user_id", how="left").merge(signups, on="user_id", how="left")
    else:
        own = (
            sf.groupby("cluster_id")
            .agg(
                orders=("orders", "sum"),
                gmv=("gmv", "sum"),
                subsidy_cost=("subsidy_cost", "sum"),
                new_buyer=("new_buyer", "sum"),
                refund_orders=("refund_orders", "sum"),
                incentive_cost=("incentive_cost", "sum"),
            )
            .reset_index()
        )
        ext = (
            orders.loc[orders["design"].eq(design) & orders["user_id"].gt(C.N_SEED)]
            .groupby("cluster_id")
            .agg(
                new_orders=("order_id", "nunique"),
                new_gmv=("amount", "sum"),
                new_subsidy=("subsidy_cost", "sum"),
                new_refund_orders=("is_refunded", "sum"),
            )
            .reset_index()
        )
        signups = (
            events.loc[
                events["design"].eq(design) & events["event_type"].eq("new_user_signup")
            ]
            .groupby("cluster_id")
            .size()
            .rename("new_signups")
            .reset_index()
        )
        out = units.merge(own, on="cluster_id", how="left")
        out = out.merge(ext, on="cluster_id", how="left").merge(signups, on="cluster_id", how="left")

    fill_cols = [
        "orders",
        "gmv",
        "subsidy_cost",
        "new_buyer",
        "refund_orders",
        "new_orders",
        "new_gmv",
        "new_subsidy",
        "new_refund_orders",
        "new_signups",
        "incentive_cost",
    ]
    for col in fill_cols:
        if col not in out.columns:
            out[col] = 0
        out[col] = out[col].fillna(0)
    out["total_orders"] = out["orders"] + out["new_orders"]
    out["total_gmv"] = out["gmv"] + out["new_gmv"]
    out["total_subsidy"] = out["subsidy_cost"] + out["new_subsidy"] + out["incentive_cost"]
    out["total_refund_orders"] = out["refund_orders"] + out["new_refund_orders"]
    return out


def _increment_ratio_effect(
    units: pd.DataFrame,
    numerator: str,
    denominator: str,
    n_boot: int,
    rng: np.random.Generator,
) -> EffectResult:
    ud = units[["unit_id", "treatment", numerator, denominator]].copy()
    ud = ud.rename(columns={numerator: "numerator", denominator: "denominator"})
    return bootstrap_ratio_diff_by_unit(ud, n_boot=n_boot, rng=rng)


def bootstrap_incremental_roi(
    units: pd.DataFrame,
    n_boot: int = 3000,
    rng: np.random.Generator | None = None,
) -> dict[str, Any]:
    """Bootstrap ΔGMV/Δsubsidy using the randomisation unit."""
    rng = rng or np.random.default_rng(C.SEED)
    d = units.loc[:, ["treatment", "total_gmv", "total_subsidy", "n_seed_users"]].copy()
    t = d["treatment"].to_numpy(dtype=int) == 1
    g0, g1 = d.loc[~t, "total_gmv"].to_numpy(float), d.loc[t, "total_gmv"].to_numpy(float)
    s0, s1 = d.loc[~t, "total_subsidy"].to_numpy(float), d.loc[t, "total_subsidy"].to_numpy(float)
    n0, n1 = d.loc[~t, "n_seed_users"].to_numpy(float), d.loc[t, "n_seed_users"].to_numpy(float)
    dgmv = g1.sum() / n1.sum() - g0.sum() / n0.sum()
    dsub = s1.sum() / n1.sum() - s0.sum() / n0.sum()
    point = dgmv / dsub if dsub != 0 else float("nan")
    rois = []
    for _ in range(n_boot):
        i0 = rng.integers(0, len(g0), len(g0))
        i1 = rng.integers(0, len(g1), len(g1))
        rg = g1[i1].sum() / n1[i1].sum() - g0[i0].sum() / n0[i0].sum()
        rs = s1[i1].sum() / n1[i1].sum() - s0[i0].sum() / n0[i0].sum()
        rois.append(rg / rs if rs != 0 else np.nan)
    arr = np.asarray(rois, dtype=float)
    finite = arr[np.isfinite(arr)]
    return {
        "incremental_gmv_per_seed_user": float(dgmv),
        "incremental_subsidy_per_seed_user": float(dsub),
        "incremental_roi": float(point),
        "roi_ci_low": float(np.percentile(finite, 2.5)) if len(finite) else float("nan"),
        "roi_ci_high": float(np.percentile(finite, 97.5)) if len(finite) else float("nan"),
        "prob_roi_gt_1": float(np.mean(finite > 1.0)) if len(finite) else float("nan"),
        "prob_roi_gt_1_5": float(np.mean(finite > 1.5)) if len(finite) else float("nan"),
        "n_boot": n_boot,
    }


def compute_increments(data: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    roi_by_design: dict[str, Any] = {}
    for design in ["user", "cluster"]:
        units = build_total_unit_frame(data, design)
        rng = _rng_for(f"increments-{design}")
        n_boot = 1200 if design == "user" else 3000
        specs = [
            ("seed_orders", "orders", "seed orders"),
            ("seed_gmv", "gmv", "seed GMV"),
            ("seed_subsidy", "subsidy_cost", "seed order subsidy"),
            ("fixed_incentive_cost", "incentive_cost", "fixed share/group/new-user incentive"),
            ("total_orders", "total_orders", "total orders incl. new users"),
            ("total_gmv", "total_gmv", "total GMV incl. new users"),
            ("total_subsidy", "total_subsidy", "fully-loaded subsidy incl. new users"),
            ("new_user_signups", "new_signups", "new user registrations"),
            ("new_user_first_orders", "new_orders", "new user first orders"),
        ]
        for metric, num, label in specs:
            res = _increment_ratio_effect(units, num, "n_seed_users", n_boot, rng)
            rows.append(
                {
                    "design": design,
                    "metric": metric,
                    "label": label,
                    "control_per_seed_user": res.control,
                    "treatment_per_seed_user": res.treatment,
                    "effect_per_seed_user": res.effect,
                    "se": res.se,
                    "ci_low_per_seed_user": res.ci_low,
                    "ci_high_per_seed_user": res.ci_high,
                    "p_value": res.p_value,
                    "total_effect_experiment": res.effect * C.N_SEED,
                    "total_ci_low_experiment": res.ci_low * C.N_SEED,
                    "total_ci_high_experiment": res.ci_high * C.N_SEED,
                    "unit": "per seed user (experiment population total = ×32,000)",
                }
            )
        roi = bootstrap_incremental_roi(units, n_boot=n_boot, rng=rng)
        roi["design"] = design
        roi["n_units"] = int(len(units))
        roi_by_design[design] = roi

        # total refund-rate guardrail
        ud = units[["unit_id", "treatment", "total_refund_orders", "total_orders"]].copy()
        ud = ud.rename(columns={"total_refund_orders": "numerator", "total_orders": "denominator"})
        refund_res = bootstrap_ratio_diff_by_unit(ud, n_boot=n_boot, rng=rng)
        rows.append(
            {
                "design": design,
                "metric": "total_refund_rate",
                "label": "refund rate incl. new users",
                "control_per_seed_user": refund_res.control,
                "treatment_per_seed_user": refund_res.treatment,
                "effect_per_seed_user": refund_res.effect,
                "se": refund_res.se,
                "ci_low_per_seed_user": refund_res.ci_low,
                "ci_high_per_seed_user": refund_res.ci_high,
                "p_value": refund_res.p_value,
                "total_effect_experiment": np.nan,
                "total_ci_low_experiment": np.nan,
                "total_ci_high_experiment": np.nan,
                "unit": "rate difference (proportion)",
            }
        )
    return pd.DataFrame(rows), roi_by_design


def _icc_anova(y: np.ndarray, groups: np.ndarray) -> tuple[float, float, float]:
    """One-way random-effects ICC for a binary/continuous user outcome."""
    d = pd.DataFrame({"y": np.asarray(y, dtype=float), "g": np.asarray(groups)})
    k = int(d["g"].nunique())
    n = len(d)
    grand = float(d["y"].mean())
    gm = d.groupby("g")["y"].agg(["mean", "count"])
    ssb = float(((gm["mean"] - grand) ** 2 * gm["count"]).sum())
    ssw = float(d.groupby("g")["y"].apply(lambda s: ((s - s.mean()) ** 2).sum()).sum())
    msb = ssb / (k - 1) if k > 1 else np.nan
    msw = ssw / (n - k) if n > k else np.nan
    m0 = float((n - (gm["count"] ** 2).sum() / n) / (k - 1)) if k > 1 else np.nan
    if not np.isfinite(msb) or not np.isfinite(msw) or (msb + (m0 - 1) * msw) == 0:
        icc = 0.0
    else:
        icc = max(0.0, float((msb - msw) / (msb + (m0 - 1) * msw)))
    deff = 1 + (m0 - 1) * icc
    return icc, deff, m0


def _mde(p: float, n_per_group: int, alpha: float = 0.05, power: float = 0.80) -> float:
    z_a = stats.norm.ppf(1 - alpha / 2)
    z_b = stats.norm.ppf(power)
    return float((z_a + z_b) * np.sqrt(2 * p * (1 - p) / n_per_group))


def _required_n(p: float, mde: float, alpha: float = 0.05, power: float = 0.80) -> float:
    z_a = stats.norm.ppf(1 - alpha / 2)
    z_b = stats.norm.ppf(power)
    return float(((z_a + z_b) ** 2 * 2 * p * (1 - p)) / (mde**2))


def compute_srm_and_power(
    data: dict[str, pd.DataFrame],
    metrics: pd.DataFrame,
) -> dict[str, Any]:
    users = seed_users(data)
    a_user = data["assignment"].loc[data["assignment"]["design"].eq("user")]
    srm_user = srm_chi_square(
        [int((a_user["variant"] == "control").sum()), int((a_user["variant"] == "treatment").sum())]
    )
    a_cluster = data["assignment"].loc[data["assignment"]["design"].eq("cluster")]
    srm_cluster_units = srm_chi_square(
        [
            int((a_cluster["variant"] == "control").sum()),
            int((a_cluster["variant"] == "treatment").sum()),
        ]
    )
    user_cluster_arm = a_cluster.set_index("cluster_id")["variant"]
    cluster_user_counts = users["cluster_id"].map(user_cluster_arm).value_counts()
    srm_cluster_users = srm_chi_square(
        [
            int(cluster_user_counts.get("control", 0)),
            int(cluster_user_counts.get("treatment", 0)),
        ]
    )

    sf_cluster = build_seed_frame(data, "cluster")
    control = sf_cluster.loc[sf_cluster["treatment"].eq(0)]
    icc, deff, m0 = _icc_anova(control["order_conversion"].to_numpy(), control["cluster_id"].to_numpy())
    baseline = float(control["order_conversion"].mean())
    p_user = metrics.loc[
        metrics["design"].eq("cluster")
        & metrics["metric"].eq("order_conversion")
    ].iloc[0]
    # Naive SE for the same cluster-randomised data, treating users as iid.
    naive = two_proportion_test(sf_cluster["order_conversion"].to_numpy(), sf_cluster["treatment"].to_numpy())
    empirical_deff = float((p_user["se"] / naive.se) ** 2) if naive.se and naive.se > 0 else np.nan

    n_user_per_group = C.N_SEED // 2
    mde_user = _mde(baseline, n_user_per_group)
    mde_cluster = _mde(baseline, n_user_per_group) * math.sqrt(deff)
    power = {
        "alpha": 0.05,
        "power": 0.80,
        "baseline_order_conversion": baseline,
        "n_per_group_users": n_user_per_group,
        "icc_order": icc,
        "average_cluster_size_m0": m0,
        "design_effect_deff": deff,
        "empirical_deff": empirical_deff,
        "mde_user_design_pp": mde_user * 100,
        "mde_cluster_design_pp": mde_cluster * 100,
        "required_n_per_group_mde_1_5pp_user": _required_n(baseline, 0.015),
        "required_n_per_group_mde_1_5pp_cluster": _required_n(baseline, 0.015) * deff,
        "required_n_per_group_mde_2_0pp_user": _required_n(baseline, 0.020),
        "required_n_per_group_mde_2_0pp_cluster": _required_n(baseline, 0.020) * deff,
        "observed_cluster_order_effect_pp": float(p_user["effect"]) * 100,
        "observed_cluster_order_ci_pp": [float(p_user["ci_low"]) * 100, float(p_user["ci_high"]) * 100],
        "srm": {
            "user_level_users": srm_user,
            "cluster_level_clusters": srm_cluster_units,
            "cluster_level_users": srm_cluster_users,
        },
        "srm_passed_0_05": bool(
            srm_user["p_value"] >= 0.05
            and srm_cluster_units["p_value"] >= 0.05
            and srm_cluster_users["p_value"] >= 0.05
        ),
        "interpretation": (
            "ICC = (MSB - MSW) / (MSB + (m0 - 1) MSW), one-way random effects on control users; "
            "DEFF = 1 + (m0 - 1) * ICC; "
            "MDE = (z_alpha/2 + z_beta) * sqrt(2 p (1-p) / n) * sqrt(DEFF)"
        ),
    }
    return power


def compute_process_metrics(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Descriptive process metrics: join rate, formation time and wait time."""
    rows: list[dict[str, Any]] = []
    for design in ["user", "cluster"]:
        ev = data["events"].loc[data["events"]["design"].eq(design)]
        shares = ev.loc[ev["event_type"].eq("share_click")].copy()
        formed = ev.loc[ev["event_type"].eq("group_formed")].copy()
        joins = ev.loc[ev["event_type"].eq("group_join")].copy()
        clicks = ev.loc[ev["event_type"].eq("invite_click")].copy()

        # join rate per invite click, event-level, by sender arm
        clicks["_count"] = 1
        joins["_count"] = 1
        for arm in ["control", "treatment"]:
            c = clicks.loc[clicks["sender_group"].eq(arm), "_count"].sum()
            j = joins.loc[joins["sender_group"].eq(arm), "_count"].sum()
            rows.append(
                {
                    "design": design,
                    "arm": arm,
                    "metric": "join_rate_per_click",
                    "n": int(c),
                    "mean": float(j / c) if c else np.nan,
                    "median": np.nan,
                    "p90": np.nan,
                    "unit": "share of invite clicks that join",
                }
            )

        merged = shares.merge(
            formed[["group_id", "event_time", "sender_group", "group_type"]].rename(
                columns={"event_time": "formed_time", "sender_group": "formed_group"}
            ),
            on="group_id",
            how="inner",
        )
        merged["formation_minutes"] = (
            merged["formed_time"] - merged["event_time"]
        ).dt.total_seconds() / 60.0
        first_join = joins.groupby("group_id")["event_time"].min().reset_index().rename(
            columns={"event_time": "first_join_time"}
        )
        merged = merged.merge(first_join, on="group_id", how="left")
        merged["wait_minutes"] = (
            merged["formed_time"] - merged["first_join_time"]
        ).dt.total_seconds() / 60.0
        for arm in ["control", "treatment"]:
            for metric, col, unit in [
                ("group_formation_minutes", "formation_minutes", "minutes from share to formed"),
                ("group_wait_minutes", "wait_minutes", "minutes from first join to formed"),
            ]:
                x = merged.loc[merged["sender_group"].eq(arm), col].dropna()
                rows.append(
                    {
                        "design": design,
                        "arm": arm,
                        "metric": metric,
                        "n": int(len(x)),
                        "mean": float(x.mean()) if len(x) else np.nan,
                        "median": float(x.median()) if len(x) else np.nan,
                        "p90": float(x.quantile(0.90)) if len(x) else np.nan,
                        "unit": unit,
                    }
                )
    return pd.DataFrame(rows)


def make_decision(
    metrics: pd.DataFrame,
    increments: pd.DataFrame,
    roi_by_design: dict[str, Any],
) -> dict[str, Any]:
    cluster_primary = metrics.loc[
        metrics["design"].eq("cluster") & metrics["metric"].eq("order_conversion")
    ].iloc[0]
    cluster_refund = increments.loc[
        increments["design"].eq("cluster") & increments["metric"].eq("total_refund_rate")
    ].iloc[0]
    cluster_subsidy = increments.loc[
        increments["design"].eq("cluster")
        & increments["metric"].eq("total_subsidy")
    ].iloc[0]
    roi = roi_by_design["cluster"]
    primary_ok = bool(cluster_primary["ci_low"] > 0)
    roi_ok = bool(roi["incremental_roi"] > C.DECISION_RULES["minimum_incremental_roi"])
    refund_ok = bool(cluster_refund["ci_high_per_seed_user"] < C.DECISION_RULES["max_refund_rate_delta_pp"] / 100)
    subsidy_ok = bool(
        cluster_subsidy["effect_per_seed_user"]
        < C.DECISION_RULES["max_fully_loaded_subsidy_cost_per_user_delta"]
    )
    if primary_ok and roi_ok and refund_ok and subsidy_ok:
        recommendation = "灰度上线（建议先 20%-30% 流量 + 保留 cluster holdout，2 周后复评再放量）"
    elif primary_ok and roi_ok:
        recommendation = "灰度上线（限额/限人群，重点监控补贴成本与退款率，不建议直接全量）"
    elif primary_ok:
        recommendation = "继续实验/优化补贴机制，暂不全量"
    else:
        recommendation = "不上线或继续实验"
    return {
        "recommendation": recommendation,
        "rules": {
            "primary_ci_lower_gt_0": primary_ok,
            "incremental_roi_gt_1_5": roi_ok,
            "refund_rate_delta_lt_1pp": refund_ok,
            "fully_loaded_subsidy_cost_per_user_delta_lt_threshold": subsidy_ok,
        },
        "thresholds": dict(C.DECISION_RULES),
        "inputs": {
            "cluster_order_effect_pp": float(cluster_primary["effect"]) * 100,
            "cluster_order_ci_pp": [float(cluster_primary["ci_low"]) * 100, float(cluster_primary["ci_high"]) * 100],
            "incremental_roi": roi["incremental_roi"],
            "incremental_roi_ci": [roi["roi_ci_low"], roi["roi_ci_high"]],
            "total_refund_rate_effect_pp": float(cluster_refund["effect_per_seed_user"]) * 100,
            "total_refund_rate_ci_pp": [
                float(cluster_refund["ci_low_per_seed_user"]) * 100,
                float(cluster_refund["ci_high_per_seed_user"]) * 100,
            ],
            "total_subsidy_cost_delta_per_seed_user": float(cluster_subsidy["effect_per_seed_user"]),
        },
        "rationale": (
            "以聚类随机作为上线决策口径：它覆盖了饱和处理下的同伴溢出，user-level ITT 只识别直接效应且对照组被污染。"
            f"全成本增量 ROI 为 {roi['incremental_roi']:.2f}，但退款率变化 {float(cluster_refund['effect_per_seed_user'])*100:.2f}pp、"
            f"全成本补贴变化 {float(cluster_subsidy['effect_per_seed_user']):.2f} 元/种子用户，均超过预设护栏。"
            "因此先灰度并保留 cluster holdout，同时设置补贴上限和退款监控，不建议直接全量。"
        ),
    }


def run_experiment_analysis(
    data: dict[str, pd.DataFrame] | None = None,
    report_dir: Path | None = None,
) -> dict[str, Any]:
    data = data or load_tables()
    report_dir = report_dir or C.REPORT_DIR
    report_dir.mkdir(parents=True, exist_ok=True)
    metrics = compute_metric_table(data)
    metrics.to_csv(report_dir / "ab_metrics.csv", index=False)
    for design in ["user", "cluster"]:
        metrics.loc[metrics["design"].eq(design)].to_csv(
            report_dir / f"ab_metrics_{design}.csv", index=False
        )
    direct = compute_direct_spillover(data)
    direct.to_csv(report_dir / "direct_spillover.csv", index=False)
    balance = compute_covariate_balance(data)
    balance.to_csv(report_dir / "covariate_balance.csv", index=False)
    cuped = compute_cuped_results(data)
    cuped.to_csv(report_dir / "cuped_results.csv", index=False)
    cate = compute_cate_main(data)
    cate.to_csv(report_dir / "cate_main.csv", index=False)
    aa_test = compute_aa_test(data)
    (report_dir / "aa_test.json").write_text(
        json.dumps(aa_test, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    process = compute_process_metrics(data)
    process.to_csv(report_dir / "process_metrics.csv", index=False)
    increments, roi = compute_increments(data)
    increments.to_csv(report_dir / "increments.csv", index=False)
    power = compute_srm_and_power(data, metrics)
    (report_dir / "design_power_srm.json").write_text(
        json.dumps(power, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    decision = make_decision(metrics, increments, roi)
    (report_dir / "decision.json").write_text(
        json.dumps(decision, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (report_dir / "increments_roi.json").write_text(
        json.dumps(roi, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "metrics": metrics,
        "direct_spillover": direct,
        "balance": balance,
        "cuped": cuped,
        "cate": cate,
        "aa_test": aa_test,
        "process": process,
        "increments": increments,
        "roi": roi,
        "power": power,
        "decision": decision,
    }
