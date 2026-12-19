"""Anomaly attribution SOP: confirm, decompose, rank, hypothesise and validate."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from . import config as C
from .data import load_tables


def _period_series(df: pd.DataFrame) -> pd.Series:
    return pd.Series(
        np.select(
            [
                df["date"].between(pd.Timestamp("2025-08-04"), pd.Timestamp("2025-08-17")),
                df["date"].between(pd.Timestamp("2025-08-22"), pd.Timestamp("2025-08-28")),
            ],
            ["baseline", "incident"],
            default="other",
        ),
        index=df.index,
    )


def _daily_metrics(ops: pd.DataFrame) -> pd.DataFrame:
    ops = ops.copy()
    ops["promo_name"] = ops["promo_name"].fillna("")
    daily = (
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
    daily["group_formation_rate"] = daily["groups_formed"] / daily["groups_created"]
    daily["period"] = _period_series(daily)
    return daily


def _contributions(ops: pd.DataFrame) -> pd.DataFrame:
    raw = ops.copy()
    raw["period"] = _period_series(raw)
    raw = raw.loc[raw["period"].isin(["baseline", "incident"])]
    pieces = []
    for dimension in ["channel", "category", "city_tier", "user_type"]:
        x = raw.copy()
        x["segment"] = x[dimension].astype(str)
        agg = (
            x.groupby(["segment", "period"], as_index=False)
            .agg(
                created=("groups_created", "sum"),
                formed=("groups_formed", "sum"),
            )
        )
        pivot = agg.pivot(index="segment", columns="period", values=["created", "formed"]).fillna(0)
        pivot.columns = [f"{a}_{b}" for a, b in pivot.columns]
        pivot = pivot.reset_index()
        for col in ["created_baseline", "formed_baseline", "created_incident", "formed_incident"]:
            if col not in pivot:
                pivot[col] = 0.0
        pivot["dimension"] = dimension
        pivot["w0"] = pivot["created_baseline"] / pivot["created_baseline"].sum()
        pivot["w1"] = pivot["created_incident"] / pivot["created_incident"].sum()
        pivot["r0"] = pivot["formed_baseline"] / pivot["created_baseline"].replace(0, np.nan)
        pivot["r1"] = pivot["formed_incident"] / pivot["created_incident"].replace(0, np.nan)
        pivot["rate_change_pp"] = (pivot["r1"] - pivot["r0"]) * 100
        pivot["rate_effect_pp"] = pivot["w0"] * (pivot["r1"] - pivot["r0"]) * 100
        pivot["mix_effect_pp"] = (pivot["w1"] - pivot["w0"]) * pivot["r0"] * 100
        pivot["interaction_pp"] = (pivot["w1"] - pivot["w0"]) * (pivot["r1"] - pivot["r0"]) * 100
        pivot["total_contribution_pp"] = (pivot["w1"] * pivot["r1"] - pivot["w0"] * pivot["r0"]) * 100
        pivot["contribution_rank"] = pivot["total_contribution_pp"].rank(method="first")
        pivot = pivot.sort_values("total_contribution_pp")
        pieces.append(
            pivot[
                [
                    "dimension",
                    "segment",
                    "r0",
                    "r1",
                    "w0",
                    "w1",
                    "rate_change_pp",
                    "rate_effect_pp",
                    "mix_effect_pp",
                    "interaction_pp",
                    "total_contribution_pp",
                    "contribution_rank",
                ]
            ]
        )
    out = pd.concat(pieces, ignore_index=True)
    out = out.rename(
        columns={
            "r0": "baseline_rate",
            "r1": "incident_rate",
            "w0": "baseline_weight",
            "w1": "incident_weight",
        }
    )
    return out


def _slice_validation(ops: pd.DataFrame) -> pd.DataFrame:
    raw = ops.copy()
    raw["period"] = _period_series(raw)
    raw = raw.loc[raw["period"].isin(["baseline", "incident"])]
    slices = [
        ("affected_all", "paid_ads / 生鲜 / tier3-4", raw["channel"].eq("paid_ads") & raw["category"].eq("生鲜") & raw["city_tier"].isin([3, 4])),
        ("affected_new", "paid_ads / 生鲜 / tier3-4 / new", raw["channel"].eq("paid_ads") & raw["category"].eq("生鲜") & raw["city_tier"].isin([3, 4]) & raw["user_type"].eq("new")),
        ("affected_old", "paid_ads / 生鲜 / tier3-4 / old", raw["channel"].eq("paid_ads") & raw["category"].eq("生鲜") & raw["city_tier"].isin([3, 4]) & raw["user_type"].eq("old")),
        ("unaffected_city", "paid_ads / 生鲜 / tier1-2", raw["channel"].eq("paid_ads") & raw["category"].eq("生鲜") & raw["city_tier"].isin([1, 2])),
        ("unaffected_category", "paid_ads / other categories / tier3-4", raw["channel"].eq("paid_ads") & raw["category"].ne("生鲜") & raw["city_tier"].isin([3, 4])),
        ("unaffected_channel", "other channels / 生鲜 / tier3-4", raw["channel"].ne("paid_ads") & raw["category"].eq("生鲜") & raw["city_tier"].isin([3, 4])),
    ]
    out = []
    for name, label, mask in slices:
        x = raw.loc[mask]
        agg = (
            x.groupby("period", as_index=False)
            .agg(
                groups_created=("groups_created", "sum"),
                groups_formed=("groups_formed", "sum"),
                paid_orders=("paid_orders", "sum"),
                gmv=("gmv", "sum"),
                subsidy_cost=("subsidy_cost", "sum"),
                refund_orders=("refund_orders", "sum"),
                complaints=("complaints", "sum"),
            )
        )
        agg["analysis"] = name
        agg["slice"] = label
        agg["group_formation_rate"] = agg["groups_formed"] / agg["groups_created"]
        agg["paid_conversion"] = agg["paid_orders"] / agg["groups_formed"]
        agg["subsidy_per_paid_order"] = agg["subsidy_cost"] / agg["paid_orders"]
        agg["subsidy_per_created_group"] = agg["subsidy_cost"] / agg["groups_created"]
        agg["refund_rate"] = agg["refund_orders"] / agg["paid_orders"]
        out.append(agg)
    cols = [
        "analysis",
        "slice",
        "period",
        "groups_created",
        "groups_formed",
        "group_formation_rate",
        "paid_conversion",
        "paid_orders",
        "gmv",
        "subsidy_cost",
        "subsidy_per_paid_order",
        "subsidy_per_created_group",
        "refund_rate",
        "complaints",
    ]
    return pd.concat(out, ignore_index=True)[cols].sort_values(["analysis", "period"])


def compute_attribution(ops: pd.DataFrame, incidents: pd.DataFrame) -> dict[str, Any]:
    daily = _daily_metrics(ops)
    base = daily.loc[daily["period"].eq("baseline")]
    inc = daily.loc[daily["period"].eq("incident")]
    base_rate = float(base["group_formation_rate"].mean())
    inc_rate = float(inc["group_formation_rate"].mean())
    t_stat, p_value = stats.ttest_ind(
        inc["group_formation_rate"], base["group_formation_rate"], equal_var=False
    )
    contrib = _contributions(ops)
    validation = _slice_validation(ops)
    top_by_dim = (
        contrib.sort_values("total_contribution_pp")
        .groupby("dimension")
        .head(2)
        .sort_values("total_contribution_pp")
    )
    summary: dict[str, Any] = {
        "baseline_period": "2025-08-04..2025-08-17",
        "incident_period": "2025-08-22..2025-08-28",
        "overall": {
            "baseline_daily_mean": base_rate,
            "baseline_daily_std": float(base["group_formation_rate"].std(ddof=1)),
            "incident_daily_mean": inc_rate,
            "change_pp": (inc_rate - base_rate) * 100,
            "welch_t": float(t_stat),
            "welch_p": float(p_value),
            "baseline_days": int(len(base)),
            "incident_days": int(len(inc)),
            "weighted_baseline_rate": float(base["groups_formed"].sum() / base["groups_created"].sum()),
            "weighted_incident_rate": float(inc["groups_formed"].sum() / inc["groups_created"].sum()),
        },
        "top_negative_contributors": top_by_dim.to_dict("records"),
        "incident_log": incidents.to_dict("records"),
        "validation": validation.to_dict("records"),
        "dashboard": {
            "promo_days": daily.loc[daily["is_promo"].eq(1), ["date", "promo_name", "group_formation_rate"]]
            .assign(date=lambda x: x["date"].dt.strftime("%Y-%m-%d"))
            .to_dict("records"),
            "baseline_mean": base_rate,
            "incident_mean": inc_rate,
        },
    }
    return {"daily": daily, "contributions": contrib, "validation": validation, "summary": summary}


def _plot_attribution(daily: pd.DataFrame, contrib: pd.DataFrame, path: Path) -> None:
    try:
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.8))
    ax = axes[0]
    ax.plot(daily["date"], daily["group_formation_rate"] * 100, color="#1f77b4", lw=1.2, label="成团率")
    base = daily.loc[daily["period"].eq("baseline"), "group_formation_rate"]
    mean = base.mean() * 100
    sd = base.std(ddof=1) * 100
    ax.axhline(mean, color="#555555", ls="--", lw=1, label="基线均值")
    ax.axhline(mean - 3 * sd, color="#d62728", ls=":", lw=1, label="基线 ±3σ")
    ax.axhline(mean + 3 * sd, color="#d62728", ls=":", lw=1)
    ax.axvspan(pd.Timestamp("2025-08-22"), pd.Timestamp("2025-08-28"), color="#ff9896", alpha=0.25, label="异动期")
    promo = daily.loc[daily["is_promo"].eq(1)]
    ax.scatter(promo["date"], promo["group_formation_rate"] * 100, marker="^", color="#ff7f0e", label="大促日", zorder=3)
    ax.set_title("整体成团率：8/22-8/28 低于基线")
    ax.set_ylabel("成团率 (%)")
    ax.legend(fontsize=7, loc="lower left")
    ax.tick_params(axis="x", rotation=30)

    ax = axes[1]
    top = contrib.loc[contrib["dimension"].isin(["channel", "category"])].sort_values("total_contribution_pp").head(8)
    labels = [f"{r.dimension}:{r.segment}" for r in top.itertuples()]
    vals = top["total_contribution_pp"].to_numpy()
    colors = ["#d62728" if v < 0 else "#2ca02c" for v in vals]
    ax.barh(labels[::-1], vals[::-1], color=colors[::-1])
    ax.axvline(0, color="black", lw=0.8)
    ax.set_title("对整体成团率变化的贡献 (pp)")
    ax.set_xlabel("贡献度 (百分点)")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def run_attribution_analysis(data: dict[str, pd.DataFrame] | None = None) -> dict[str, Any]:
    data = data or load_tables()
    result = compute_attribution(data["ops"], data["incidents"])
    out_dir = C.REPORT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    result["daily"].to_csv(out_dir / "attribution_daily.csv", index=False)
    result["contributions"].to_csv(out_dir / "attribution_contribution.csv", index=False)
    result["validation"].to_csv(out_dir / "attribution_validation.csv", index=False)
    (out_dir / "attribution_summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    _plot_attribution(
        result["daily"],
        result["contributions"],
        out_dir / "figures" / "attribution_anomaly.png",
    )
    return result
