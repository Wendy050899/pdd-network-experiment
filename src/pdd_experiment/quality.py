"""Data-quality checks and SQL-vs-Python reconciliation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from . import config as C
from .data import load_tables, seed_users
from .stats import srm_chi_square


def _sql_df(db_path: Path, sql_path: Path) -> pd.DataFrame:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute(sql_path.read_text(encoding="utf-8")).df()
    finally:
        con.close()


def _duplicate_natural_orders(orders: pd.DataFrame) -> int:
    return int(orders.duplicated(subset=["user_id", "order_time", "amount", "category"]).sum())


def run_data_quality(data: dict[str, pd.DataFrame] | None = None) -> dict[str, Any]:
    data = data or load_tables()
    users = data["users"]
    seed = seed_users(data)
    events = data["events"]
    orders = data["orders"]
    pre_period = data.get("pre_period")
    ledger = data.get("incentive_ledger")
    assignment = data["assignment"]
    exposure = data["exposure"]
    db_path = C.DATA_DIR / "pdd_experiment.duckdb"

    checks: list[dict[str, Any]] = []

    def add(name: str, value: Any, expected: Any = None) -> None:
        checks.append({"check": name, "value": value, "expected": expected})

    add("n_users_total", int(len(users)))
    add("n_seed_users", int(len(seed)), 32000)
    add("n_prospects", int(users["experiment_eligible"].eq(0).sum()))
    add("n_clusters", int(data["clusters"].shape[0]), 400)
    add("n_edges", int(len(data["edges"])))
    add("n_events", int(len(events)))
    add("n_orders", int(len(orders)))
    if pre_period is not None:
        add("n_pre_period_users", int(len(pre_period)), 32000)
        add(
            "pre_period_seed_user_mismatch",
            int(len(set(pre_period["user_id"]) - set(seed["user_id"]))),
            0,
        )
        add("negative_pre_period_values", int(
            ((pre_period["pre_orders_28d"] < 0)
             | (pre_period["pre_gmv_28d"] < 0)
             | (pre_period["pre_share_28d"] < 0)
             | (pre_period["pre_refund_28d"] < 0)).sum()
        ), 0)
    if ledger is not None:
        add("n_incentive_ledger", int(len(ledger)))
        add("incentive_ledger_non_treatment", int(ledger["experiment_group"].ne("treatment").sum()), 0)
        add("incentive_ledger_negative_cost", int((ledger["cost"] < 0).sum()), 0)
        add("incentive_ledger_orphan_user", int((~ledger["user_id"].isin(seed["user_id"])).sum()), 0)
    add("duplicate_event_ids", int(events["event_id"].duplicated().sum()), 0)
    add("duplicate_order_ids", int(orders["order_id"].duplicated().sum()), 0)
    add("duplicate_user_ids", int(users["user_id"].duplicated().sum()), 0)
    add("duplicate_assignment_ids", int(assignment["assignment_id"].duplicated().sum()), 0)
    add("duplicate_natural_orders", _duplicate_natural_orders(orders), 0)
    add("orphan_event_users", int((~events["user_id"].isin(users["user_id"])).sum()), 0)
    add("orphan_order_users", int((~orders["user_id"].isin(users["user_id"])).sum()), 0)
    add("events_outside_window", int(
        ((events["event_time"] < C.EXPERIMENT_START) | (events["event_time"] >= C.EXPERIMENT_END)).sum()
    ), 0)
    add("orders_outside_window", int(
        ((orders["order_time"] < C.EXPERIMENT_START) | (orders["order_time"] >= C.EXPERIMENT_END)).sum()
    ), 0)
    add(
        "negative_amounts",
        int(((orders["amount"] <= 0) | (orders["subsidy_cost"] < 0)).sum()),
        0,
    )

    # Order <-> paid event consistency
    paid_events = events.loc[events["event_type"].eq("order_paid"), "order_id"].dropna()
    add("orders_without_paid_event", int((~orders["order_id"].isin(paid_events)).sum()), 0)
    add("paid_events_without_order", int((~paid_events.isin(orders["order_id"])).sum()), 0)

    # Group-order linkage checks.
    formed_groups_for_check = set(
        events.loc[events["event_type"].eq("group_formed"), "group_id"].dropna()
    )
    add(
        "invalid_order_type",
        int((~orders["order_type"].isin(["group", "direct"])).sum()),
        0,
    )
    group_orders = orders.loc[orders["order_type"].eq("group")]
    add("group_orders_without_group_id", int(group_orders["group_id"].isna().sum()), 0)
    add(
        "group_orders_without_formed_group",
        int((~group_orders["group_id"].isin(formed_groups_for_check)).sum()),
        0,
    )
    direct_orders_with_group_id = orders.loc[
        orders["order_type"].eq("direct") & orders["group_id"].notna()
    ]
    add("direct_orders_with_group_id", int(len(direct_orders_with_group_id)), 0)

    # New-user registration consistency
    registered_ids = set(
        users.loc[
            users["experiment_eligible"].eq(0) & users["is_registered"].eq(1), "user_id"
        ].tolist()
    )
    signed_ids = set(events.loc[events["event_type"].eq("new_user_signup"), "user_id"].tolist())
    add("external_registered_without_signup", int(len(registered_ids - signed_ids)), 0)
    add("signup_without_registered_user", int(len(signed_ids - registered_ids)), 0)

    # Group formation must have a join.
    formed_groups = set(events.loc[events["event_type"].eq("group_formed"), "group_id"].dropna())
    joined_groups = set(events.loc[events["event_type"].eq("group_join"), "group_id"].dropna())
    add("formed_groups_without_join", int(len(formed_groups - joined_groups)), 0)

    # Seed event arm consistency.
    seed_assign_user = assignment.loc[assignment["design"].eq("user")].set_index("user_id")["variant"]
    seed_assign_cluster = assignment.loc[assignment["design"].eq("cluster")].set_index("cluster_id")["variant"]
    seed_events = events.loc[events["user_id"].le(C.N_SEED)].copy()
    seed_events["expected_group"] = np.where(
        seed_events["design"].eq("user"),
        seed_events["user_id"].map(seed_assign_user),
        seed_events["cluster_id"].map(seed_assign_cluster),
    )
    add(
        "seed_event_arm_mismatch",
        int(seed_events["experiment_group"].ne(seed_events["expected_group"]).sum()),
        0,
    )

    # SRM checks.
    a_user = assignment.loc[assignment["design"].eq("user")]
    a_cluster = assignment.loc[assignment["design"].eq("cluster")]
    srm_user = srm_chi_square(
        [int((a_user["variant"] == "control").sum()), int((a_user["variant"] == "treatment").sum())]
    )
    srm_cluster = srm_chi_square(
        [int((a_cluster["variant"] == "control").sum()), int((a_cluster["variant"] == "treatment").sum())]
    )
    cluster_variant = a_cluster.set_index("cluster_id")["variant"]
    cluster_user_counts = seed["cluster_id"].map(cluster_variant).value_counts()
    srm_cluster_users = srm_chi_square(
        [int(cluster_user_counts.get("control", 0)), int(cluster_user_counts.get("treatment", 0))]
    )

    # SQL-vs-Python reconciliation using the saved SQL output.  Re-run the SQL
    # directly if the file is missing so the script remains independently usable.
    sql_path = C.REPORT_DIR / "sql" / "03_ab_primary_metrics.csv"
    if sql_path.exists():
        sql_ab = pd.read_csv(sql_path)
    elif db_path.exists():
        sql_ab = _sql_df(db_path, C.SQL_DIR / "03_ab_primary_metrics.sql")
    else:
        sql_ab = pd.DataFrame()
    py_path = C.REPORT_DIR / "ab_metrics.csv"
    if py_path.exists():
        py_metrics = pd.read_csv(py_path)
    else:
        py_metrics = pd.DataFrame()

    reconciliation: list[dict[str, Any]] = []
    mapping = [
        ("order_conversion", "order_conversion", None),
        ("orders_per_user", "orders_per_user", None),
        ("gmv_per_user", "gmv_per_user", None),
        ("subsidy_per_user", "subsidy_cost_per_user", None),
        ("share_rate", "share_rate", None),
        ("new_buyer_rate_among_new_users", "new_buyer_first_order_rate", None),
        ("refund_rate", "refund_rate", None),
    ]
    if len(sql_ab) and len(py_metrics):
        for design in ["user", "cluster"]:
            for arm in ["control", "treatment"]:
                sql_row = sql_ab.loc[
                    sql_ab["design"].eq(design) & sql_ab["arm"].eq(arm)
                ]
                if sql_row.empty:
                    continue
                for sql_metric, py_metric, _ in mapping:
                    py_row = py_metrics.loc[
                        py_metrics["design"].eq(design) & py_metrics["metric"].eq(py_metric)
                    ]
                    if py_row.empty or sql_metric not in sql_row.columns:
                        continue
                    sql_val = float(sql_row.iloc[0][sql_metric])
                    py_val = float(
                        py_row.iloc[0]["control_value" if arm == "control" else "treatment_value"]
                    )
                    reconciliation.append(
                        {
                            "design": design,
                            "arm": arm,
                            "metric": py_metric,
                            "sql_value": sql_val,
                            "python_value": py_val,
                            "abs_diff": abs(sql_val - py_val),
                            "status": "PASS" if abs(sql_val - py_val) < 1e-6 else "FAIL",
                        }
                    )
    recon_df = pd.DataFrame(reconciliation)

    result = {
        "checks": checks,
        "all_checks_pass": all(
            c["expected"] is None or c["value"] == c["expected"] for c in checks
        ),
        "srm": {
            "user_level_users": srm_user,
            "cluster_level_clusters": srm_cluster,
            "cluster_level_users": srm_cluster_users,
            "passed_0_05": bool(
                srm_user["p_value"] >= 0.05
                and srm_cluster["p_value"] >= 0.05
                and srm_cluster_users["p_value"] >= 0.05
            ),
        },
        "reconciliation": reconciliation,
        "reconciliation_passed": bool(
            len(recon_df) > 0 and recon_df["status"].eq("PASS").all()
        ),
        "definitions": {
            "experiment_window": "[2025-09-01 00:00:00, 2025-09-15 00:00:00)",
            "seed_user": "experiment_eligible = 1; external new users are prospects, not randomised units",
            "event_dedup": "event_id is unique; per-user counts use DISTINCT event_id where relevant",
            "order_dedup": "order_id is unique; orders are counted once per order_id; order_paid events are one-to-one",
            "new_user": "external prospect with new_user_signup in the window; first order is is_new_buyer = 1",
        },
    }
    report_dir = C.REPORT_DIR
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "data_quality.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    pd.DataFrame(checks).to_csv(report_dir / "data_quality_checks.csv", index=False)
    if len(recon_df):
        recon_df.to_csv(report_dir / "reconciliation.csv", index=False)
    return result


if __name__ == "__main__":
    print(json.dumps(run_data_quality(), ensure_ascii=False, indent=2, default=str))
