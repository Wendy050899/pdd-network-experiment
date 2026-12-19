"""Operational alert engine with persistence and segment-level FDR control.

This is the executable companion to ``thresholds.py``.  It scans the 180-day
operations mart, applies the calibrated critical thresholds, requires a
breach to persist for two consecutive days, and runs a daily Benjamini-Hochberg
scan over segment slices (channels, categories, tiers, user types and the
incident-specific cross-slice).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

from . import config as C
from .data import load_tables
from .thresholds import _daily_overall, compute_thresholds


def _daily_slice(
    ops: pd.DataFrame,
    date_col: str,
    group_cols: list[str],
    mask: pd.Series | None = None,
) -> pd.DataFrame:
    d = ops if mask is None else ops.loc[mask]
    g = (
        d.groupby([date_col, "is_promo", *group_cols], as_index=False)
        .agg(groups_created=("groups_created", "sum"), groups_formed=("groups_formed", "sum"))
        .sort_values([date_col])
    )
    g["rate"] = g["groups_formed"] / g["groups_created"].replace(0, np.nan)
    return g


def _overall_alerts(daily: pd.DataFrame, thresholds: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in thresholds["config"]["metrics"]:
        metric = spec["metric"]
        denom_col = spec["denominator"]
        direction = spec["direction"]
        critical = float(spec["critical_threshold"])
        baseline_mean = float(spec["baseline_mean"])
        baseline_std = float(spec["baseline_std"])
        min_n = float(spec["min_n"])
        run = 0
        for row in daily.itertuples():
            if bool(row.is_promo) or float(getattr(row, denom_col)) < min_n:
                run = 0
                continue
            value = float(getattr(row, metric))
            breach = value < critical if direction == "lower" else value > critical
            far_4sigma = (
                value < baseline_mean - 4 * baseline_std
                if direction == "lower"
                else value > baseline_mean + 4 * baseline_std
            )
            if not breach:
                run = 0
                continue
            run += 1
            if run >= int(spec["consecutive_days"]):
                rows.append(
                    {
                        "date": pd.Timestamp(row.date),
                        "scope": "overall",
                        "dimension": "all",
                        "segment": "all",
                        "metric": metric,
                        "value": value,
                        "threshold": critical,
                        "direction": direction,
                        "consecutive_days": run,
                        "level": "critical",
                        "status": "alert",
                    }
                )
            elif far_4sigma:
                rows.append(
                    {
                        "date": pd.Timestamp(row.date),
                        "scope": "overall",
                        "dimension": "all",
                        "segment": "all",
                        "metric": metric,
                        "value": value,
                        "threshold": baseline_mean - 4 * baseline_std
                        if direction == "lower"
                        else baseline_mean + 4 * baseline_std,
                        "direction": direction,
                        "consecutive_days": 1,
                        "level": "critical_4sigma",
                        "status": "alert",
                    }
                )
    return rows


def _segment_slices(ops: pd.DataFrame) -> list[tuple[str, str, pd.DataFrame]]:
    slices: list[tuple[str, str, pd.DataFrame]] = []
    for dim in ["channel", "category", "city_tier", "user_type"]:
        for value, sub in ops.groupby(dim, sort=True):
            g = _daily_slice(sub, "date", [])
            g["segment"] = str(value)
            slices.append((dim, str(value), g))

    # The 8/22-8/28 incident was concentrated in paid_ads / fresh / tier 3-4.
    masks = {
        "paid_ads_fresh_tier34": (
            ops["channel"].eq("paid_ads") & ops["category"].eq("生鲜") & ops["city_tier"].isin([3, 4])
        ),
        "paid_ads_fresh_tier34_new": (
            ops["channel"].eq("paid_ads")
            & ops["category"].eq("生鲜")
            & ops["city_tier"].isin([3, 4])
            & ops["user_type"].eq("new")
        ),
        "paid_ads_fresh_tier12": (
            ops["channel"].eq("paid_ads") & ops["category"].eq("生鲜") & ops["city_tier"].isin([1, 2])
        ),
    }
    for name, mask in masks.items():
        g = _daily_slice(ops, "date", [], mask)
        g["segment"] = name
        slices.append(("incident_slice", name, g))
    return slices


def _segment_alerts(ops: pd.DataFrame) -> list[dict[str, Any]]:
    incident_start = pd.Timestamp(C.OPS_INCIDENT_START)
    incident_end = pd.Timestamp(C.OPS_INCIDENT_END)
    rows: list[dict[str, Any]] = []
    for dimension, segment, g in _segment_slices(ops):
        base_mask = (
            ~g["is_promo"].astype(bool)
            & ~g["date"].between(pd.Timestamp(C.OPS_INCIDENT_START), pd.Timestamp(C.OPS_INCIDENT_END))
        )
        base = g.loc[base_mask, "rate"]
        base_n = g.loc[base_mask, "groups_created"]
        if len(base) == 0 or float(base_n.mean()) < 30:
            continue
        mean, std = float(base.mean()), float(base.std(ddof=1))
        if std <= 0:
            continue
        for item in g.itertuples():
            if bool(item.is_promo) or float(item.groups_created) < 30:
                continue
            z = (float(item.rate) - mean) / std
            p = float(2 * stats.norm.sf(abs(z)))
            rows.append(
                {
                    "date": pd.Timestamp(item.date),
                    "dimension": dimension,
                    "segment": segment,
                    "metric": "group_formation_rate",
                    "value": float(item.rate),
                    "n": float(item.groups_created),
                    "baseline_mean": mean,
                    "baseline_std": std,
                    "z": z,
                    "p": p,
                }
            )
    if not rows:
        return []
    df = pd.DataFrame(rows)
    # Daily BH-FDR over all eligible segment slices.
    df["q"] = np.nan
    for _, idx in df.groupby("date").groups.items():
        pvals = df.loc[idx, "p"].to_numpy()
        if len(pvals):
            df.loc[idx, "q"] = multipletests(pvals, method="fdr_bh")[1]
    df = df.sort_values(["dimension", "segment", "date"])
    df["flag"] = df["q"] < 0.05
    df["run"] = 0
    for _, idx in df.groupby(["dimension", "segment"], sort=False).groups.items():
        run = 0
        for i in idx:
            if bool(df.at[i, "flag"]):
                run += 1
                df.at[i, "run"] = run
            else:
                run = 0
    alerts = df.loc[df["run"] >= 2].copy()
    out: list[dict[str, Any]] = []
    for item in alerts.itertuples():
        out.append(
            {
                "date": pd.Timestamp(item.date),
                "scope": "segment",
                "dimension": item.dimension,
                "segment": item.segment,
                "metric": item.metric,
                "value": float(item.value),
                "threshold": float(item.baseline_mean),
                "direction": "lower",
                "consecutive_days": int(item.run),
                "level": "critical",
                "status": "alert",
                "n": float(item.n),
                "q_value": float(item.q),
                "in_incident": bool(incident_start <= pd.Timestamp(item.date) <= incident_end),
            }
        )
    return out


def run_alert_engine(
    data: dict[str, pd.DataFrame] | None = None,
    report_dir: Path | None = None,
) -> dict[str, Any]:
    data = data or load_tables()
    report_dir = report_dir or C.REPORT_DIR
    report_dir.mkdir(parents=True, exist_ok=True)
    ops = data["ops"].copy()
    thresholds = compute_thresholds(ops)
    daily = _daily_overall(ops)
    overall = _overall_alerts(daily, thresholds)
    segment = _segment_alerts(ops)
    alerts = pd.DataFrame(overall + segment)
    if len(alerts):
        alerts = alerts.sort_values(["date", "scope", "dimension", "segment", "metric"])
        alerts.insert(0, "alert_id", [f"AL{ i:06d}" for i in range(1, len(alerts) + 1)])
    else:
        alerts = pd.DataFrame(
            columns=[
                "alert_id",
                "date",
                "scope",
                "dimension",
                "segment",
                "metric",
                "value",
                "threshold",
                "direction",
                "consecutive_days",
                "level",
                "status",
            ]
        )
    alerts.to_csv(report_dir / "alert_events.csv", index=False)
    incident_start = pd.Timestamp(C.OPS_INCIDENT_START)
    incident_end = pd.Timestamp(C.OPS_INCIDENT_END)
    seg_alerts = alerts.loc[alerts["scope"].eq("segment")] if len(alerts) else alerts
    incident_slice = seg_alerts.loc[
        seg_alerts["dimension"].eq("incident_slice")
        & seg_alerts["segment"].str.contains("tier34", na=False)
        & seg_alerts["date"].between(incident_start, incident_end)
    ] if len(seg_alerts) else seg_alerts
    summary = {
        "n_days": int(ops["date"].nunique()),
        "n_alerts": int(len(alerts)),
        "n_overall_alerts": int(alerts["scope"].eq("overall").sum()) if len(alerts) else 0,
        "n_segment_alerts": int(alerts["scope"].eq("segment").sum()) if len(alerts) else 0,
        "overall_alert_days": int(
            alerts.loc[alerts["scope"].eq("overall"), "date"].nunique()
        ) if len(alerts) else 0,
        "segment_alert_days": int(
            alerts.loc[alerts["scope"].eq("segment"), "date"].nunique()
        ) if len(alerts) else 0,
        "incident_detected": bool(len(incident_slice) > 0),
        "incident_affected_slice_alerts": int(len(incident_slice)),
        "incident_affected_slice_days": int(incident_slice["date"].nunique()) if len(incident_slice) else 0,
        "rules": {
            "consecutive_days": 2,
            "overall_4sigma_single_day": True,
            "segment_fdr": 0.05,
            "segment_min_groups": 30,
            "promo_days": "excluded from baseline and alert flags",
        },
        "notes": (
            "Overall alerts use empirical 3-sigma critical thresholds with 2-day persistence plus a single-day 4-sigma rule. "
            "Segment alerts use a daily Benjamini-Hochberg scan over channel/category/tier/user-type "
            "slices plus the incident-specific cross-slice; a slice must breach for two consecutive days."
        ),
    }
    (report_dir / "alert_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return {"alerts": alerts, "summary": summary}


if __name__ == "__main__":
    print(json.dumps(run_alert_engine()["summary"], ensure_ascii=False, indent=2, default=str))
