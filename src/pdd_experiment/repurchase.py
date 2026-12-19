"""Repurchase layering, category differences and subsidy-dependence framework."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from . import config as C
from .data import build_seed_frame, load_tables
from .stats import bootstrap_ratio_diff_by_unit


def _rng(name: str) -> np.random.Generator:
    return np.random.default_rng(C.SEED + sum(ord(ch) for ch in name))


def build_repurchase_frame(data: dict[str, pd.DataFrame], design: str = "cluster") -> pd.DataFrame:
    sf = build_seed_frame(data, design)
    orders = data["orders"].loc[data["orders"]["design"].eq(design) & data["orders"]["user_id"].le(C.N_SEED)].copy()
    orders = orders.sort_values(["user_id", "order_time", "order_id"])
    orders["rn"] = orders.groupby("user_id").cumcount() + 1
    first = orders.loc[orders["rn"].eq(1)].set_index("user_id")[
        ["order_time", "category", "amount", "subsidy_cost"]
    ]
    second = orders.loc[orders["rn"].eq(2)].set_index("user_id")[
        ["order_time", "category", "amount", "subsidy_cost"]
    ]
    counts = orders.groupby("user_id").size().rename("order_count")
    frame = sf.loc[:, ["user_id", "cluster_id", "treatment", "is_new_user", "channel", "city_tier", "orders"]].copy()
    frame = frame.merge(counts, on="user_id", how="left")
    frame["order_count"] = frame["order_count"].fillna(0).astype(int)
    frame = frame.merge(
        first.rename(
            columns={
                "order_time": "first_order_time",
                "category": "first_category",
                "amount": "first_amount",
                "subsidy_cost": "first_subsidy_cost",
            }
        ),
        on="user_id",
        how="left",
    )
    frame = frame.merge(
        second.rename(
            columns={
                "order_time": "second_order_time",
                "category": "second_category",
                "amount": "second_amount",
                "subsidy_cost": "second_subsidy_cost",
            }
        ),
        on="user_id",
        how="left",
    )
    frame["buyer"] = frame["order_count"].ge(1).astype(int)
    frame["repeater"] = frame["order_count"].ge(2).astype(int)
    frame["first_subsidy_rate"] = np.where(
        frame["first_amount"].gt(0), frame["first_subsidy_cost"] / frame["first_amount"], np.nan
    )
    frame["second_subsidy_rate"] = np.where(
        frame["second_amount"].gt(0), frame["second_subsidy_cost"] / frame["second_amount"], np.nan
    )
    frame["interval_days"] = (
        frame["second_order_time"] - frame["first_order_time"]
    ).dt.total_seconds() / 86400.0
    latent = data["latent"][["user_id", "subsidy_affinity"]]
    frame = frame.merge(latent, on="user_id", how="left")
    return frame


def _layer_table(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for design, frame in frames.items():
        x = frame.copy()
        x["layer"] = pd.cut(
            x["order_count"],
            bins=[-1, 0, 1, 2, 999],
            labels=["0_no_purchase", "1_first_purchase", "2_second_purchase", "3_multiple_purchase"],
        )
        g = x.groupby(["treatment", "layer"], observed=True).agg(users=("user_id", "size")).reset_index()
        g["design"] = design
        g["arm"] = g["treatment"].map({0: "control", 1: "treatment"})
        g["share_of_arm"] = g["users"] / g.groupby("treatment")["users"].transform("sum")
        rows.append(g[["design", "arm", "layer", "users", "share_of_arm"]])
    return pd.concat(rows, ignore_index=True)


def _interval_table(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for design, frame in frames.items():
        r = frame.loc[frame["repeater"].eq(1)]
        for arm, sub in r.groupby("treatment"):
            vals = sub["interval_days"].dropna()
            rows.append(
                {
                    "design": design,
                    "arm": "control" if arm == 0 else "treatment",
                    "repeaters": int(len(vals)),
                    "mean_days": float(vals.mean()),
                    "median_days": float(vals.median()),
                    "p25_days": float(vals.quantile(0.25)),
                    "p75_days": float(vals.quantile(0.75)),
                    "p90_days": float(vals.quantile(0.90)),
                }
            )
    return pd.DataFrame(rows)


def _category_table(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for design, frame in frames.items():
        buyers = frame.loc[frame["buyer"].eq(1)]
        g = (
            buyers.groupby(["first_category", "treatment"], as_index=False)
            .agg(
                buyers=("user_id", "nunique"),
                repeaters=("repeater", "sum"),
                avg_interval_days=("interval_days", "mean"),
            )
        )
        g["repurchase_rate"] = g["repeaters"] / g["buyers"]
        g["design"] = design
        g["arm"] = g["treatment"].map({0: "control", 1: "treatment"})
        rows.append(g)
    out = pd.concat(rows, ignore_index=True)
    return out[
        [
            "design",
            "arm",
            "first_category",
            "buyers",
            "repeaters",
            "repurchase_rate",
            "avg_interval_days",
        ]
    ].sort_values(["design", "arm", "first_category"])


def _cluster_arm(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    sf = build_seed_frame(data, "cluster")
    return sf.groupby("cluster_id", as_index=False)["treatment"].first()


def _segment_effect(
    buyers: pd.DataFrame,
    cluster_arm: pd.DataFrame,
    segment_col: str,
    segment_value: Any,
    rng: np.random.Generator,
    n_boot: int = 2000,
) -> dict[str, Any] | None:
    sub = buyers.loc[buyers[segment_col].eq(segment_value)]
    if len(sub) == 0:
        return None
    counts = sub.groupby("cluster_id").agg(repeaters=("repeater", "sum"), buyers=("buyer", "sum")).reset_index()
    units = cluster_arm.merge(counts, on="cluster_id", how="left").fillna({"repeaters": 0, "buyers": 0})
    units = units.rename(columns={"repeaters": "numerator", "buyers": "denominator"})
    res = bootstrap_ratio_diff_by_unit(units, n_boot=n_boot, rng=rng)
    return {
        "segment": segment_value,
        "control_rate": res.control,
        "treatment_rate": res.treatment,
        "effect": res.effect,
        "ci_low": res.ci_low,
        "ci_high": res.ci_high,
        "p_value": res.p_value,
        "buyers_control": int(sub.loc[sub["treatment"].eq(0), "buyer"].sum()),
        "buyers_treatment": int(sub.loc[sub["treatment"].eq(1), "buyer"].sum()),
        "units_control": int((cluster_arm["treatment"] == 0).sum()),
        "units_treatment": int((cluster_arm["treatment"] == 1).sum()),
    }


def _segment_effects(frame: pd.DataFrame, cluster_arm: pd.DataFrame) -> pd.DataFrame:
    buyers = frame.loc[frame["buyer"].eq(1)].copy()
    buyers["first_subsidy_tercile"] = pd.qcut(
        buyers["first_subsidy_rate"], q=3, labels=["low", "mid", "high"], duplicates="drop"
    ).astype(str)
    median_affinity = buyers["subsidy_affinity"].median()
    buyers["affinity_group"] = np.where(buyers["subsidy_affinity"] > median_affinity, "high", "low")
    buyers["user_type"] = np.where(buyers["is_new_user"].eq(1), "new", "old")
    rows = []
    specs = [
        ("category", "first_category", sorted(buyers["first_category"].dropna().unique().tolist())),
        ("user_type", "user_type", ["new", "old"]),
        ("channel", "channel", sorted(buyers["channel"].dropna().unique().tolist())),
        ("city_tier", "city_tier", sorted(buyers["city_tier"].dropna().unique().tolist())),
        ("first_subsidy_tercile", "first_subsidy_tercile", ["low", "mid", "high"]),
        ("latent_affinity_group", "affinity_group", ["low", "high"]),
    ]
    rng = _rng("repurchase-segments")
    for dimension, col, values in specs:
        for value in values:
            res = _segment_effect(buyers, cluster_arm, col, value, rng)
            if res is None:
                continue
            res["dimension"] = dimension
            rows.append(res)
    out = pd.DataFrame(rows)
    return out[
        [
            "dimension",
            "segment",
            "control_rate",
            "treatment_rate",
            "effect",
            "ci_low",
            "ci_high",
            "p_value",
            "buyers_control",
            "buyers_treatment",
            "units_control",
            "units_treatment",
        ]
    ]


def _proxy_table(frame: pd.DataFrame) -> pd.DataFrame:
    r = frame.loc[frame["repeater"].eq(1)].copy()
    med_subsidy = r["second_subsidy_rate"].median()
    med_interval = r["interval_days"].median()
    r["proxy_segment"] = np.select(
        [
            r["second_subsidy_rate"].ge(med_subsidy) & r["interval_days"].le(med_interval),
            r["second_subsidy_rate"].lt(med_subsidy) & r["interval_days"].gt(med_interval),
        ],
        ["likely_subsidy_dependent", "likely_natural"],
        default="mixed",
    )
    g = (
        r.groupby(["treatment", "proxy_segment"], as_index=False)
        .agg(
            repeaters=("user_id", "nunique"),
            avg_interval_days=("interval_days", "mean"),
            avg_second_subsidy_rate=("second_subsidy_rate", "mean"),
            avg_first_subsidy_rate=("first_subsidy_rate", "mean"),
            avg_latent_affinity=("subsidy_affinity", "mean"),
        )
    )
    g["arm"] = g["treatment"].map({0: "control", 1: "treatment"})
    g["share_of_repeaters"] = g["repeaters"] / g.groupby("treatment")["repeaters"].transform("sum")
    return g[
        [
            "arm",
            "proxy_segment",
            "repeaters",
            "share_of_repeaters",
            "avg_interval_days",
            "avg_second_subsidy_rate",
            "avg_first_subsidy_rate",
            "avg_latent_affinity",
        ]
    ]


def _latent_validation(frame: pd.DataFrame) -> dict[str, Any]:
    r = frame.loc[frame["repeater"].eq(1)].copy()
    med_subsidy = r["second_subsidy_rate"].median()
    med_interval = r["interval_days"].median()
    r["proxy_segment"] = np.select(
        [
            r["second_subsidy_rate"].ge(med_subsidy) & r["interval_days"].le(med_interval),
            r["second_subsidy_rate"].lt(med_subsidy) & r["interval_days"].gt(med_interval),
        ],
        ["likely_subsidy_dependent", "likely_natural"],
        default="mixed",
    )
    median_affinity = r["subsidy_affinity"].median()
    r["latent_high"] = r["subsidy_affinity"] > median_affinity
    tbl = (
        r.groupby("proxy_segment", as_index=False)
        .agg(
            n=("user_id", "nunique"),
            mean_affinity=("subsidy_affinity", "mean"),
            share_latent_high=("latent_high", "mean"),
            mean_interval=("interval_days", "mean"),
            mean_second_subsidy=("second_subsidy_rate", "mean"),
        )
        .sort_values("mean_affinity", ascending=False)
    )
    rho_subsidy, p_subsidy = stats.spearmanr(r["second_subsidy_rate"], r["subsidy_affinity"], nan_policy="omit")
    rho_interval, p_interval = stats.spearmanr(r["interval_days"], r["subsidy_affinity"], nan_policy="omit")
    return {
        "table": tbl.to_dict("records"),
        "spearman_second_subsidy_vs_affinity": {"rho": float(rho_subsidy), "p": float(p_subsidy)},
        "spearman_interval_vs_affinity": {"rho": float(rho_interval), "p": float(p_interval)},
        "median_affinity_among_repeaters": float(median_affinity),
    }


def run_repurchase_analysis(data: dict[str, pd.DataFrame] | None = None) -> dict[str, Any]:
    data = data or load_tables()
    frames = {d: build_repurchase_frame(data, d) for d in ["user", "cluster"]}
    layers = _layer_table(frames)
    intervals = _interval_table(frames)
    categories = _category_table(frames)
    cluster_frame = frames["cluster"]
    cluster_arm = _cluster_arm(data)
    effects = _segment_effects(cluster_frame, cluster_arm)
    proxy = _proxy_table(cluster_frame)
    validation = _latent_validation(cluster_frame)

    out_dir = C.REPORT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    layers.to_csv(out_dir / "repurchase_layers.csv", index=False)
    intervals.to_csv(out_dir / "repurchase_intervals.csv", index=False)
    categories.to_csv(out_dir / "repurchase_category.csv", index=False)
    effects.to_csv(out_dir / "repurchase_segment_effects.csv", index=False)
    proxy.to_csv(out_dir / "repurchase_subsidy_proxy.csv", index=False)
    pd.DataFrame(validation["table"]).to_csv(out_dir / "repurchase_latent_validation.csv", index=False)

    # Overall cluster-design repurchase lift for quick reference.
    buyers = cluster_frame.loc[cluster_frame["buyer"].eq(1)]
    overall = (
        buyers.groupby("treatment")
        .agg(buyers=("user_id", "nunique"), repeaters=("repeater", "sum"), repurchase_rate=("repeater", "mean"))
        .reset_index()
    )
    summary = {
        "definition": "repurchase = >=2 paid orders in the 14-day experiment window; layers use order count",
        "overall_cluster": overall.to_dict("records"),
        "category_effects": effects.loc[effects["dimension"].eq("category")].to_dict("records"),
        "persona_effects": effects.loc[
            effects["dimension"].isin(
                ["user_type", "channel", "city_tier", "latent_affinity_group", "first_subsidy_tercile"]
            )
        ].to_dict("records"),
        "subsidy_proxy_validation": validation,
        "notes": [
            "latent affinity is simulation truth and is used only to validate the observed proxy",
            "first-order subsidy rate is measured after the first purchase, so tercile splits are descriptive, not pre-treatment",
            "category and persona effects use cluster-level bootstrap, matching the cluster-randomised design",
        ],
    }
    (out_dir / "repurchase_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return {
        "layers": layers,
        "intervals": intervals,
        "categories": categories,
        "effects": effects,
        "proxy": proxy,
        "validation": validation,
        "summary": summary,
    }
