"""End-to-end invariants for the generated experiment and reports."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment import config as C  # noqa: E402
from pdd_experiment.simulation import (  # noqa: E402
    build_network,
    build_users,
    generate_ops_daily,
)


@pytest.fixture(scope="session")
def data():
    return {
        "users": pd.read_csv(ROOT / "data" / "users.csv", parse_dates=["signup_date"]),
        "edges": pd.read_csv(ROOT / "data" / "social_edges.csv"),
        "events": pd.read_csv(ROOT / "data" / "events.csv", parse_dates=["event_time"]),
        "orders": pd.read_csv(ROOT / "data" / "orders.csv", parse_dates=["order_time"]),
        "assignment": pd.read_csv(ROOT / "data" / "experiment_assignment.csv", parse_dates=["exposure_time"]),
        "exposure": pd.read_csv(ROOT / "data" / "user_exposure.csv"),
        "clusters": pd.read_csv(ROOT / "data" / "clusters.csv"),
        "ops": pd.read_csv(ROOT / "data" / "ops_group_daily.csv", parse_dates=["date"]),
        "pre_period": pd.read_csv(ROOT / "data" / "pre_period_user_summary.csv"),
        "incentive_ledger": pd.read_csv(ROOT / "data" / "incentive_ledger.csv", parse_dates=["event_time"]),
    }


def _json(name: str):
    return json.loads((ROOT / "reports" / name).read_text(encoding="utf-8"))


def test_data_scale_and_schema(data):
    assert len(data["users"]) >= 20_000
    assert data["users"]["experiment_eligible"].eq(1).sum() == C.N_SEED
    assert len(data["events"]) >= 100_000
    assert len(data["edges"]) >= 20_000
    assert len(data["clusters"]) == C.N_CLUSTERS
    assert set(
        ["share_click", "invite_click", "group_join", "order_paid", "refund"]
    ).issubset(set(data["events"]["event_type"].unique()))
    assert {
        "user_id",
        "signup_date",
        "city_tier",
        "channel",
        "is_new_user",
        "cluster_id",
    }.issubset(data["users"].columns)
    assert {"event_id", "user_id", "event_time", "event_type", "item_id", "category", "experiment_group", "cluster_id"}.issubset(
        data["events"].columns
    )
    assert {"order_id", "user_id", "order_time", "amount", "category", "subsidy_cost", "is_new_buyer"}.issubset(
        data["orders"].columns
    )
    assert {"group_id", "order_type"}.issubset(data["orders"].columns)
    assert {"user_id", "cluster_id", "variant", "exposure_time"}.issubset(data["assignment"].columns)
    assert data["events"]["event_time"].min() >= pd.Timestamp(C.EXPERIMENT_START)
    assert data["events"]["event_time"].max() < pd.Timestamp(C.EXPERIMENT_END)
    assert data["orders"]["order_time"].min() >= pd.Timestamp(C.EXPERIMENT_START)
    assert data["orders"]["order_time"].max() < pd.Timestamp(C.EXPERIMENT_END)
    assert len(data["pre_period"]) == C.N_SEED
    assert len(data["incentive_ledger"]) > 0
    assert data["orders"]["order_type"].isin(["group", "direct"]).all()


def test_ids_are_unique_and_orders_match_events(data):
    assert data["events"]["event_id"].is_unique
    assert data["orders"]["order_id"].is_unique
    assert data["users"]["user_id"].is_unique
    paid = data["events"].loc[data["events"]["event_type"].eq("order_paid"), "order_id"].dropna()
    assert set(paid) == set(data["orders"]["order_id"])
    assert data["assignment"]["assignment_id"].is_unique


def test_assignment_is_balanced(data):
    a_user = data["assignment"].loc[data["assignment"]["design"].eq("user")]
    assert (a_user["variant"] == "control").sum() == C.N_SEED // 2
    assert (a_user["variant"] == "treatment").sum() == C.N_SEED // 2
    a_cluster = data["assignment"].loc[data["assignment"]["design"].eq("cluster")]
    assert (a_cluster["variant"] == "control").sum() == C.N_CLUSTERS // 2
    assert (a_cluster["variant"] == "treatment").sum() == C.N_CLUSTERS // 2
    assert data["events"].loc[data["events"]["user_id"].le(C.N_SEED)].groupby(
        ["design", "experiment_group"]
    ).size().gt(0).all()


def test_network_contamination_contrast():
    net = _json("network_interference.json")["designs"]
    assert net["user"]["cross_group_edge_ratio"] > 0.40
    assert net["user"]["structural_contamination_rate"] > 0.80
    assert net["user"]["actual_touch_rate"] > 0.30
    assert net["cluster"]["cross_group_edge_ratio"] == 0
    assert net["cluster"]["structural_contamination_rate"] == 0
    assert net["cluster"]["actual_touch_rate"] == 0
    assert net["user"]["control_spillover_evidence"]["difference"] > 0


def test_embedded_effect_direction_and_ordering():
    metrics = pd.read_csv(ROOT / "reports" / "ab_metrics.csv")
    user = metrics.loc[
        metrics["design"].eq("user") & metrics["metric"].eq("order_conversion")
    ].iloc[0]
    cluster = metrics.loc[
        metrics["design"].eq("cluster") & metrics["metric"].eq("order_conversion")
    ].iloc[0]
    assert user["effect"] > 0
    assert user["ci_low"] > 0
    assert user["p_raw"] < 0.05
    assert cluster["effect"] > user["effect"]
    assert cluster["ci_low"] > 0
    direct = pd.read_csv(ROOT / "reports" / "direct_spillover.csv").set_index("outcome")
    assert direct.loc["order_conversion", "spillover"] > 0
    assert direct.loc["order_conversion", "design_based_spillover"] > 0
    assert direct.loc["share", "design_based_spillover"] > 0


def test_decision_roi_and_thresholds():
    decision = _json("decision.json")
    assert decision["rules"]["primary_ci_lower_gt_0"] is True
    assert decision["rules"]["incremental_roi_gt_1_5"] is True
    assert decision["rules"]["refund_rate_delta_lt_1pp"] is False
    assert decision["rules"]["fully_loaded_subsidy_cost_per_user_delta_lt_threshold"] is False
    assert "灰度" in decision["recommendation"]
    roi = _json("increments_roi.json")["cluster"]
    assert roi["incremental_roi"] > 1.5
    assert roi["roi_ci_low"] > 1.0
    thresholds = _json("thresholds.json")
    assert thresholds["small_sample"]["expected_false_alerts_over_180_days"] > 0
    assert thresholds["promo_days_below_critical"] >= 1
    assert thresholds["segment_example"]["incident_breach_days"] == 7
    assert thresholds["baseline"]["n_days"] == 168


def test_repurchase_framework():
    layers = pd.read_csv(ROOT / "reports" / "repurchase_layers.csv")
    assert set(["0_no_purchase", "1_first_purchase", "2_second_purchase", "3_multiple_purchase"]).issubset(
        set(layers["layer"].unique())
    )
    proxy = pd.read_csv(ROOT / "reports" / "repurchase_subsidy_proxy.csv")
    assert len(proxy) > 0
    validation = pd.read_csv(ROOT / "reports" / "repurchase_latent_validation.csv").set_index("proxy_segment")
    assert (
        validation.loc["likely_subsidy_dependent", "mean_affinity"]
        > validation.loc["likely_natural", "mean_affinity"]
    )
    effects = pd.read_csv(ROOT / "reports" / "repurchase_segment_effects.csv")
    assert effects.loc[effects["dimension"].eq("category"), "effect"].notna().all()


def test_data_quality_and_reconciliation():
    quality = _json("data_quality.json")
    assert quality["all_checks_pass"] is True
    assert quality["reconciliation_passed"] is True
    assert quality["srm"]["passed_0_05"] is True
    recon = pd.read_csv(ROOT / "reports" / "reconciliation.csv")
    assert len(recon) == 28
    assert recon["status"].eq("PASS").all()


def test_funnel_cost_cuped_cate_and_aa():
    metrics = pd.read_csv(ROOT / "reports" / "ab_metrics.csv")
    cluster = metrics.loc[metrics["design"].eq("cluster")].set_index("metric")
    assert cluster.loc["group_order_share", "effect"] > 0
    assert (
        cluster.loc["fully_loaded_subsidy_cost_per_user", "effect"]
        > cluster.loc["subsidy_cost_per_user", "effect"]
    )
    balance = pd.read_csv(ROOT / "reports" / "covariate_balance.csv")
    assert balance["abs_smd"].max() < 0.10
    cuped = pd.read_csv(ROOT / "reports" / "cuped_results.csv")
    assert len(cuped) == 8
    assert cuped["cuped_effect"].notna().all()
    cate = pd.read_csv(ROOT / "reports" / "cate_main.csv")
    assert cate["dimension"].isin(["channel", "city_tier", "user_type", "pre_buyer_group"]).all()
    assert cate["p_holm"].notna().all()
    aa = _json("aa_test.json")
    assert aa["n_reps"] == 1000
    assert aa["false_positive_rate"] < 0.08


def test_alert_engine_persistence_and_incident_detection():
    alerts = pd.read_csv(ROOT / "reports" / "alert_events.csv", parse_dates=["date"])
    summary = _json("alert_summary.json")
    assert summary["incident_detected"] is True
    assert summary["incident_affected_slice_days"] >= 2
    assert alerts["consecutive_days"].min() >= 2
    assert alerts["scope"].isin(["overall", "segment"]).all()
    affected = alerts.loc[
        alerts["dimension"].eq("incident_slice")
        & alerts["segment"].str.contains("tier34", na=False)
        & alerts["date"].between(pd.Timestamp(C.OPS_INCIDENT_START), pd.Timestamp(C.OPS_INCIDENT_END))
    ]
    assert len(affected) > 0


def test_core_generator_is_deterministic():
    rng1 = np.random.default_rng(C.SEED)
    users1, latent1, sizes1 = build_users(rng1)
    rng2 = np.random.default_rng(C.SEED)
    users2, latent2, sizes2 = build_users(rng2)
    pd.testing.assert_frame_equal(users1, users2)
    pd.testing.assert_frame_equal(latent1, latent2)
    np.testing.assert_array_equal(sizes1, sizes2)
    edges1, clusters1, _, _ = build_network(rng1, sizes1)
    edges2, clusters2, _, _ = build_network(rng2, sizes2)
    pd.testing.assert_frame_equal(edges1, edges2)
    pd.testing.assert_frame_equal(clusters1, clusters2)


def test_ops_mart_is_deterministic():
    ops1 = generate_ops_daily(np.random.default_rng(C.SEED + 101))
    ops2 = generate_ops_daily(np.random.default_rng(C.SEED + 101))
    pd.testing.assert_frame_equal(ops1, ops2)
    assert (ops1["groups_formed"] <= ops1["groups_created"]).all()
    assert (ops1["refund_orders"] <= ops1["paid_orders"]).all()


def test_makefile_windows_safe_and_tabs():
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    lines = makefile.splitlines()
    # Recipe lines must start with a literal tab; no space-indented recipe lines.
    for line in lines:
        if line.startswith(" ") and line.strip() and not line.lstrip().startswith("#"):
            raise AssertionError(f"space-indented Makefile line: {line!r}")
    for forbidden in ["python3", "rm ", "cp ", "cat "]:
        assert forbidden not in makefile.lower(), f"forbidden command in Makefile: {forbidden}"
    assert "ifeq ($(OS),Windows_NT)" in makefile
    assert "SHELL := cmd.exe" in makefile
    assert (ROOT / "run_all.py").exists()
    assert "--skip-data" in (ROOT / "run_all.py").read_text(encoding="utf-8")
