"""Data loading and shared user-level experiment-frame construction."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import config as C


def load_tables(data_dir: Path | None = None) -> dict[str, pd.DataFrame]:
    data_dir = data_dir or C.DATA_DIR
    return {
        "users": pd.read_csv(data_dir / "users.csv", parse_dates=["signup_date"]),
        "edges": pd.read_csv(data_dir / "social_edges.csv"),
        "events": pd.read_csv(data_dir / "events.csv", parse_dates=["event_time"]),
        "orders": pd.read_csv(data_dir / "orders.csv", parse_dates=["order_time"]),
        "assignment": pd.read_csv(data_dir / "experiment_assignment.csv", parse_dates=["exposure_time"]),
        "exposure": pd.read_csv(data_dir / "user_exposure.csv"),
        "clusters": pd.read_csv(data_dir / "clusters.csv"),
        "ops": pd.read_csv(data_dir / "ops_group_daily.csv", parse_dates=["date"]),
        "incidents": pd.read_csv(data_dir / "ops_incidents.csv", parse_dates=["start_date", "end_date"]),
        "pre_period": pd.read_csv(data_dir / "pre_period_user_summary.csv"),
        "incentive_ledger": pd.read_csv(data_dir / "incentive_ledger.csv", parse_dates=["event_time"]),
        "latent": pd.read_csv(C.TRUTH_DIR / "latent_users.csv"),
    }


def seed_users(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return data["users"].loc[data["users"]["experiment_eligible"].eq(1)].copy()


def arm_mapping(data: dict[str, pd.DataFrame], design: str) -> pd.Series:
    a = data["assignment"].loc[data["assignment"]["design"].eq(design)]
    if design == "user":
        return a.set_index("user_id")["variant"]
    if design == "cluster":
        return a.set_index("cluster_id")["variant"]
    raise ValueError(f"unknown design {design}")


def build_seed_frame(data: dict[str, pd.DataFrame], design: str) -> pd.DataFrame:
    """Return one row per seed user with arm, exposure and outcomes."""
    users = seed_users(data)
    mapping = arm_mapping(data, design)
    if design == "user":
        users["variant"] = users["user_id"].map(mapping)
    else:
        users["variant"] = users["cluster_id"].map(mapping)
    users["treatment"] = users["variant"].eq("treatment").astype(int)

    expo = data["exposure"].loc[data["exposure"]["design"].eq(design)].set_index("user_id")
    users["exposure"] = users["user_id"].map(expo["exposure"]).fillna(0).astype(int)
    users["treated_neighbor_count"] = users["user_id"].map(expo["treated_neighbor_count"]).fillna(0).astype(int)
    users["relation_to_treated"] = users["user_id"].map(expo["relation_to_treated"]).fillna(0.0)

    pre = data.get("pre_period")
    if pre is not None:
        users = users.merge(pre, on="user_id", how="left")
        for col in ["pre_orders_28d", "pre_gmv_28d", "pre_share_28d", "pre_refund_28d", "pre_buyer"]:
            users[col] = users[col].fillna(0)

    events = data["events"].loc[data["events"]["design"].eq(design)]
    orders = data["orders"].loc[data["orders"]["design"].eq(design)]
    seed_events = events.loc[events["user_id"].le(C.N_SEED)]
    seed_orders = orders.loc[orders["user_id"].le(C.N_SEED)]

    # Orders are the source for GMV / subsidy / refund / new-buyer flags.
    o = (
        seed_orders.groupby("user_id")
        .agg(
            orders=("order_id", "nunique"),
            gmv=("amount", "sum"),
            subsidy_cost=("subsidy_cost", "sum"),
            new_buyer=("is_new_buyer", "max"),
            refund_orders=("is_refunded", "sum"),
            group_orders=("order_type", lambda s: int(s.eq("group").sum())),
        )
        .reset_index()
    )
    users = users.merge(o, on="user_id", how="left")
    for col in ["orders", "gmv", "subsidy_cost", "new_buyer", "refund_orders", "group_orders"]:
        users[col] = users[col].fillna(0)
    users["order_conversion"] = users["orders"].gt(0).astype(int)
    users["refunded"] = users["refund_orders"].gt(0).astype(int)
    users["group_order_share"] = np.where(users["orders"] > 0, users["group_orders"] / users["orders"], 0.0)

    ledger = data.get("incentive_ledger")
    if ledger is not None and len(ledger):
        l = (
            ledger.loc[ledger["design"].eq(design)]
            .groupby("user_id")["cost"]
            .sum()
            .rename("incentive_cost")
            .reset_index()
        )
        users = users.merge(l, on="user_id", how="left")
    else:
        users["incentive_cost"] = 0.0
    users["incentive_cost"] = users["incentive_cost"].fillna(0.0).astype(float)
    users["total_subsidy_cost"] = users["subsidy_cost"].astype(float) + users["incentive_cost"]

    s = (
        seed_events.loc[seed_events["event_type"].eq("share_click")]
        .groupby("user_id")
        .agg(shares=("event_id", "nunique"))
        .reset_index()
    )
    users = users.merge(s, on="user_id", how="left")
    users["shares"] = users["shares"].fillna(0)
    users["share"] = users["shares"].gt(0).astype(int)

    c = (
        seed_events.loc[seed_events["event_type"].eq("complaint")]
        .groupby("user_id")
        .agg(complaints=("event_id", "nunique"))
        .reset_index()
    )
    users = users.merge(c, on="user_id", how="left")
    users["complaints"] = users["complaints"].fillna(0)
    users["complained"] = users["complaints"].gt(0).astype(int)

    # convenience aggregates
    users["subsidy_cost"] = users["subsidy_cost"].astype(float)
    users["gmv"] = users["gmv"].astype(float)
    users["aov_user"] = np.where(users["orders"] > 0, users["gmv"] / users["orders"], np.nan)
    return users


def seed_unit_counts(data: dict[str, pd.DataFrame], design: str) -> pd.DataFrame:
    """One row per randomisation unit: user (user design) or cluster (cluster)."""
    users = seed_users(data)
    mapping = arm_mapping(data, design)
    if design == "user":
        units = users[["user_id", "cluster_id"]].copy()
        units["unit_id"] = units["user_id"]
        units["n_seed_users"] = 1
        units["treatment"] = units["user_id"].map(mapping).eq("treatment").astype(int)
    else:
        units = (
            users.groupby("cluster_id", as_index=False)
            .size()
            .rename(columns={"size": "n_seed_users"})
        )
        units["unit_id"] = units["cluster_id"]
        units["treatment"] = units["cluster_id"].map(mapping).eq("treatment").astype(int)
    return units
