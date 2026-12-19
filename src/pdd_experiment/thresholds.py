"""Metric threshold calibration and alert-rule configuration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import config as C
from .data import load_tables


def _daily_overall(ops: pd.DataFrame) -> pd.DataFrame:
    ops = ops.copy()
    ops["promo_name"] = ops["promo_name"].fillna("")
    d = (
        ops.groupby(["date", "is_promo"], as_index=False)
        .agg(
            groups_created=("groups_created", "sum"),
            groups_formed=("groups_formed", "sum"),
            paid_orders=("paid_orders", "sum"),
            gmv=("gmv", "sum"),
            subsidy_cost=("subsidy_cost", "sum"),
            refund_orders=("refund_orders", "sum"),
            complaints=("complaints", "sum"),
            promo_name=("promo_name", "max"),
        )
        .sort_values("date")
    )
    d["group_formation_rate"] = d["groups_formed"] / d["groups_created"]
    d["paid_conversion"] = d["paid_orders"] / d["groups_formed"]
    d["refund_rate"] = d["refund_orders"] / d["paid_orders"]
    d["complaint_rate_per_10k"] = d["complaints"] * 10000.0 / d["paid_orders"]
    d["aov"] = d["gmv"] / d["paid_orders"]
    d["subsidy_roi"] = d["gmv"] / d["subsidy_cost"]
    d["subsidy_per_paid_order"] = d["subsidy_cost"] / d["paid_orders"]
    d["weekday"] = d["date"].dt.day_name()
    return d


def _binomial_limits(p: float, n: float, z: float = 3.0) -> tuple[float, float]:
    se = np.sqrt(p * (1 - p) / n) if n > 0 else np.nan
    return (p - z * se, p + z * se)


def compute_thresholds(ops: pd.DataFrame) -> dict[str, Any]:
    daily = _daily_overall(ops)
    baseline_mask = (
        daily["is_promo"].eq(0)
        & ~daily["date"].between(pd.Timestamp("2025-08-22"), pd.Timestamp("2025-08-28"))
    )
    base = daily.loc[baseline_mask]
    promo = daily.loc[daily["is_promo"].eq(1)]
    incident = daily.loc[daily["date"].between(pd.Timestamp("2025-08-22"), pd.Timestamp("2025-08-28"))]

    specs = [
        {
            "metric": "group_formation_rate",
            "label": "成团率",
            "type": "core",
            "direction": "lower",
            "min_n": 500,
            "denominator": "groups_created",
            "numerator": "groups_formed",
        },
        {
            "metric": "paid_conversion",
            "label": "成团后支付转化率",
            "type": "core",
            "direction": "lower",
            "min_n": 300,
            "denominator": "groups_formed",
            "numerator": "paid_orders",
        },
        {
            "metric": "refund_rate",
            "label": "退款率",
            "type": "guardrail",
            "direction": "higher",
            "min_n": 200,
            "denominator": "paid_orders",
            "numerator": "refund_orders",
        },
        {
            "metric": "complaint_rate_per_10k",
            "label": "投诉率(每万单)",
            "type": "guardrail",
            "direction": "higher",
            "min_n": 200,
            "denominator": "paid_orders",
            "numerator": "complaints",
        },
        {
            "metric": "aov",
            "label": "客单价",
            "type": "guardrail",
            "direction": "lower",
            "min_n": 200,
            "denominator": "paid_orders",
            "numerator": "gmv",
        },
        {
            "metric": "subsidy_roi",
            "label": "补贴ROI(总GMV/总补贴)",
            "type": "guardrail",
            "direction": "lower",
            "min_n": 200,
            "denominator": "subsidy_cost",
            "numerator": "gmv",
        },
        {
            "metric": "subsidy_per_paid_order",
            "label": "单均补贴",
            "type": "guardrail",
            "direction": "higher",
            "min_n": 200,
            "denominator": "paid_orders",
            "numerator": "subsidy_cost",
        },
    ]

    metrics = []
    for spec in specs:
        series = base[spec["metric"]].astype(float)
        mean = float(series.mean())
        std = float(series.std(ddof=1))
        p05 = float(series.quantile(0.05))
        p95 = float(series.quantile(0.95))
        lower_3s = mean - 3 * std
        upper_3s = mean + 3 * std
        # The daily series is overdispersed relative to a pure binomial (weekday,
        # promo and common shocks), so the empirical 3-sigma band is the
        # operational limit.  The sampling-only binomial band is reported as a
        # reference, not used for the primary alert.
        sample_lo = sample_hi = None
        if (
            spec["numerator"] in base.columns
            and spec["denominator"] in base.columns
            and spec["metric"] in {"group_formation_rate", "paid_conversion", "refund_rate"}
        ):
            p_hat = float(base[spec["numerator"]].sum() / base[spec["denominator"]].sum())
            n_bar = float(base[spec["denominator"]].mean())
            sample_lo, sample_hi = _binomial_limits(p_hat, n_bar, 3.0)
        critical = float(lower_3s if spec["direction"] == "lower" else upper_3s)
        warning = float(p05 if spec["direction"] == "lower" else p95)
        metrics.append(
            {
                **spec,
                "baseline_days": int(len(series)),
                "baseline_mean": mean,
                "baseline_std": std,
                "p05": p05,
                "p95": p95,
                "lower_3sigma": lower_3s,
                "upper_3sigma": upper_3s,
                "sampling_only_lower_3sigma": sample_lo,
                "sampling_only_upper_3sigma": sample_hi,
                "warning_threshold": warning,
                "critical_threshold": critical,
                "consecutive_days": 2,
                "promo_policy": "exclude_promo_from_baseline; use separate promo thresholds",
                "seasonality_policy": "same-weekday or weekday-adjusted baseline",
                "small_sample_policy": "require denominator >= min_n; else shrink to parent",
            }
        )

    weekday = (
        base.groupby("weekday", as_index=False)
        .agg(
            days=("group_formation_rate", "size"),
            group_formation_rate=("group_formation_rate", "mean"),
            group_formation_rate_std=("group_formation_rate", "std"),
            paid_conversion=("paid_conversion", "mean"),
            groups_created=("groups_created", "mean"),
        )
        .round(6)
    )

    promo_summary = (
        promo.assign(kind="promo")
        .pipe(lambda x: x)
        .groupby("kind", as_index=False)
        .agg(
            days=("group_formation_rate", "size"),
            avg_volume=("groups_created", "mean"),
            avg_formation=("group_formation_rate", "mean"),
            avg_refund=("refund_rate", "mean"),
            avg_subsidy_roi=("subsidy_roi", "mean"),
        )
    )
    normal_summary = (
        base.assign(kind="normal")
        .groupby("kind", as_index=False)
        .agg(
            days=("group_formation_rate", "size"),
            avg_volume=("groups_created", "mean"),
            avg_formation=("group_formation_rate", "mean"),
            avg_refund=("refund_rate", "mean"),
            avg_subsidy_roi=("subsidy_roi", "mean"),
        )
    )
    promo_vs_normal = pd.concat([normal_summary, promo_summary], ignore_index=True)

    # Small-sample illusion: 240 channel x city x category x user-type cells.
    cells = (
        ops.groupby(["channel", "city_tier", "category", "user_type"], as_index=False)
        .agg(days=("date", "nunique"), groups_created=("groups_created", "sum"), groups_formed=("groups_formed", "sum"))
    )
    cells["avg_daily_groups"] = cells["groups_created"] / cells["days"]
    small = cells.loc[cells["avg_daily_groups"] < 30].sort_values("avg_daily_groups")
    example = small.iloc[0].to_dict() if len(small) else {}
    if example:
        n = float(example["avg_daily_groups"])
        p = float(example["groups_formed"] / example["groups_created"])
        example.update(
            {
                "baseline_rate": p,
                "normal_3sigma_lower": p - 3 * np.sqrt(p * (1 - p) / n),
                "normal_3sigma_upper": p + 3 * np.sqrt(p * (1 - p) / n),
            }
        )
    small_sample = {
        "n_cells": int(len(cells)),
        "cells_avg_daily_groups_lt_30": int(len(small)),
        "expected_false_alerts_per_day_under_3sigma_null": round(len(cells) * 0.0027, 3),
        "expected_false_alerts_over_180_days": round(len(cells) * 0.0027 * 180, 1),
        "example_low_volume_cell": example,
        "mitigation": [
            "require denominator >= min_n before alerting",
            "shrink low-volume cells toward the parent dimension (empirical Bayes)",
            "use FDR/BH across segment scans",
            "require 2 consecutive days or a rolling-window test",
        ],
    }

    affected = (
        ops.loc[
            ops["channel"].eq("paid_ads")
            & ops["category"].eq("生鲜")
            & ops["city_tier"].isin([3, 4])
        ]
        .groupby("date", as_index=False)
        .agg(groups_created=("groups_created", "sum"), groups_formed=("groups_formed", "sum"))
    )
    affected["rate"] = affected["groups_formed"] / affected["groups_created"]
    aff_base = affected.loc[
        affected["date"].between(pd.Timestamp("2025-08-04"), pd.Timestamp("2025-08-17")),
        "rate",
    ]
    aff_inc = affected.loc[
        affected["date"].between(pd.Timestamp("2025-08-22"), pd.Timestamp("2025-08-28")),
        "rate",
    ]
    aff_mean = float(aff_base.mean())
    aff_sd = float(aff_base.std(ddof=1))
    aff_critical = aff_mean - 3 * aff_sd
    segment_example = {
        "slice": "paid_ads / 生鲜 / tier3-4",
        "baseline_mean": aff_mean,
        "baseline_std": aff_sd,
        "critical_lower_3sigma": aff_critical,
        "incident_mean": float(aff_inc.mean()),
        "incident_days": int(len(aff_inc)),
        "incident_breach_days": int((aff_inc < aff_critical).sum()),
        "note": "overall daily metric may not breach, but the affected slice does; segment monitoring is required",
    }

    by_metric = {m["metric"]: m for m in metrics}
    # Example breach detection on the incident window.
    incident_alerts = []
    for metric, cfg in by_metric.items():
        for _, row in incident.iterrows():
            val = float(row[metric])
            if cfg["direction"] == "lower" and val < cfg["critical_threshold"]:
                incident_alerts.append(
                    {
                        "date": row["date"].strftime("%Y-%m-%d"),
                        "metric": metric,
                        "value": val,
                        "critical_threshold": cfg["critical_threshold"],
                        "is_promo": int(row["is_promo"]),
                    }
                )
            if cfg["direction"] == "higher" and val > cfg["critical_threshold"]:
                incident_alerts.append(
                    {
                        "date": row["date"].strftime("%Y-%m-%d"),
                        "metric": metric,
                        "value": val,
                        "critical_threshold": cfg["critical_threshold"],
                        "is_promo": int(row["is_promo"]),
                    }
                )

    config = {
        "as_of": "2025-08-28",
        "baseline": {
            "start": "2025-03-02",
            "end": "2025-08-28",
            "excluded_promo_days": sorted(str(x) for x in C.OPS_PROMO_DATES),
            "excluded_incident_days": "2025-08-22..2025-08-28",
            "n_days": int(len(base)),
        },
        "metrics": metrics,
        "trigger_rules": {
            "P1_core": "core metric breaches critical threshold for 2 consecutive days (or 1 day beyond 4σ with n>=min_n)",
            "P2_guardrail": "guardrail metric breaches critical threshold for 2 consecutive days",
            "P3_segment": "segment breach after min_n + BH-FDR + parent shrinkage; require 2-day persistence",
            "commercial": "suppress alerts on promo days unless using promo-specific thresholds",
        },
        "promo_vs_normal": promo_vs_normal.round(6).to_dict("records"),
        "weekday_baseline": weekday.to_dict("records"),
        "small_sample": small_sample,
        "segment_example": segment_example,
        "incident_window_critical_breaches": incident_alerts,
        "incident_window_mean_formation_rate": float(incident["group_formation_rate"].mean()),
        "baseline_mean_formation_rate": float(base["group_formation_rate"].mean()),
        "promo_days_below_critical": int(
            (
                promo["group_formation_rate"]
                < by_metric["group_formation_rate"]["critical_threshold"]
            ).sum()
        ),
    }
    return {
        "daily": daily,
        "baseline": base,
        "metrics_table": pd.DataFrame(metrics),
        "weekday": weekday,
        "promo_vs_normal": promo_vs_normal,
        "config": config,
    }


def run_threshold_analysis(data: dict[str, pd.DataFrame] | None = None) -> dict[str, Any]:
    data = data or load_tables()
    result = compute_thresholds(data["ops"])
    out_dir = C.REPORT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    result["metrics_table"].to_csv(out_dir / "threshold_metrics.csv", index=False)
    result["weekday"].to_csv(out_dir / "threshold_weekday.csv", index=False)
    result["promo_vs_normal"].to_csv(out_dir / "threshold_promo_vs_normal.csv", index=False)
    result["daily"].to_csv(out_dir / "threshold_daily.csv", index=False)
    (out_dir / "thresholds.json").write_text(
        json.dumps(result["config"], ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return result
