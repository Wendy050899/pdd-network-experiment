"""Controlled simulation for the Pinduoduo-like social-fission experiment.

The generator is intentionally explicit about the data-generating process:

* a fixed social graph made of connected communities (connected components)
* two parallel randomisation worlds on the same seed users
* additive direct and peer-exposure effects embedded in the outcome model
* a separate 180-day aggregated operations mart used by the attribution and
  threshold modules

Every random draw goes through ``numpy.random.Generator`` and the top-level
seed is fixed, so two runs produce identical files.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd

from . import config as C


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

EVENT_COLUMNS = [
    "event_id",
    "design",
    "user_id",
    "event_time",
    "event_type",
    "item_id",
    "category",
    "experiment_group",
    "cluster_id",
    "sender_id",
    "sender_group",
    "invite_id",
    "share_id",
    "group_id",
    "group_type",
    "invitee_id",
    "invitee_type",
    "invitee_group",
    "order_id",
]

ORDER_COLUMNS = [
    "order_id",
    "user_id",
    "order_time",
    "amount",
    "category",
    "subsidy_cost",
    "is_new_buyer",
    "design",
    "experiment_group",
    "cluster_id",
    "inviter_id",
    "order_seq",
    "is_refunded",
    "group_id",
    "group_type",
    "order_type",
]

USER_COLUMNS = [
    "user_id",
    "signup_date",
    "city_tier",
    "channel",
    "is_new_user",
    "cluster_id",
    "experiment_eligible",
    "sim_design",
    "is_registered",
    "preferred_category",
]


def sigmoid(x: np.ndarray | float) -> np.ndarray | float:
    return 1.0 / (1.0 + np.exp(-x))


def calibrate_intercept(linear: np.ndarray, target: float) -> float:
    """Find b0 so that mean(sigmoid(b0 + linear)) equals target."""
    lo, hi = -20.0, 20.0
    for _ in range(100):
        mid = (lo + hi) / 2.0
        if float(np.mean(sigmoid(mid + linear))) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def make_event(**kwargs: Any) -> dict[str, Any]:
    row = {col: None for col in EVENT_COLUMNS}
    row.update(kwargs)
    return row


def make_order(**kwargs: Any) -> dict[str, Any]:
    row = {col: None for col in ORDER_COLUMNS}
    row.update(kwargs)
    return row


def make_user(**kwargs: Any) -> dict[str, Any]:
    row = {col: None for col in USER_COLUMNS}
    row.update(kwargs)
    return row


def variant_label(value: int) -> str:
    return "treatment" if int(value) == 1 else "control"


def random_category(rng: np.random.Generator, size: int | None = None):
    return rng.choice(C.CATEGORIES, size=size, p=C.CATEGORY_PROBS)


def random_item_id(rng: np.random.Generator, category: str) -> int:
    cat_idx = C.CATEGORIES.index(category) + 1
    return int(cat_idx * 10_000 + rng.integers(1, 10_000))


def _invite_event_frame(
    inv_sub: pd.DataFrame,
    event_type: str,
    user_ids: np.ndarray | pd.Series,
    event_times: np.ndarray | pd.Series,
    experiment_groups: np.ndarray | pd.Series,
) -> pd.DataFrame:
    """Build a bulk invite-event dataframe from an already-aligned subset."""
    df = pd.DataFrame(index=inv_sub.index)
    df["event_id"] = None
    df["design"] = inv_sub["design"].to_numpy()
    df["user_id"] = np.asarray(user_ids)
    df["event_time"] = np.asarray(event_times)
    df["event_type"] = event_type
    df["item_id"] = inv_sub["item_id"].to_numpy()
    df["category"] = inv_sub["category"].to_numpy()
    df["experiment_group"] = np.asarray(experiment_groups)
    df["cluster_id"] = inv_sub["sender_cluster"].to_numpy()
    df["sender_id"] = inv_sub["sender_id"].to_numpy()
    df["sender_group"] = inv_sub["sender_group"].to_numpy()
    df["invite_id"] = inv_sub["invite_id"].to_numpy()
    df["share_id"] = inv_sub["share_id"].to_numpy()
    df["group_id"] = inv_sub["group_id"].to_numpy()
    df["group_type"] = inv_sub["group_type"].to_numpy()
    df["invitee_id"] = inv_sub["invitee_id"].to_numpy()
    df["invitee_type"] = inv_sub["invitee_type"].to_numpy()
    df["invitee_group"] = inv_sub["invitee_group"].to_numpy()
    df["order_id"] = None
    return df[EVENT_COLUMNS]


# ---------------------------------------------------------------------------
# users, graph, randomisation
# ---------------------------------------------------------------------------


def build_users(rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray]:
    """Build the seed population and its latent simulation truth."""
    sizes = 70 + rng.integers(0, 21, size=C.N_CLUSTERS)
    sizes = sizes.astype(int)
    # Force exact N_SEED while keeping all communities in a reasonable range.
    while sizes.sum() != C.N_SEED:
        diff = int(C.N_SEED - sizes.sum())
        idx = int(rng.integers(0, C.N_CLUSTERS))
        if diff > 0 and sizes[idx] < 100:
            sizes[idx] += 1
        elif diff < 0 and sizes[idx] > 55:
            sizes[idx] -= 1

    cluster_ids = np.repeat(np.arange(1, C.N_CLUSTERS + 1), sizes)
    n = len(cluster_ids)
    user_ids = np.arange(1, n + 1)
    city_tier = rng.choice(C.CITY_TIERS, size=n, p=C.CITY_TIER_PROBS)
    channel = rng.choice(C.CHANNELS, size=n, p=C.CHANNEL_PROBS)
    is_new_user = (rng.random(n) < 0.30).astype(int)
    preferred_category = rng.choice(C.CATEGORIES, size=n, p=C.CATEGORY_PROBS)
    activity = rng.normal(0, 1, size=n)

    # Latent subsidy affinity is used only for repurchase analysis + validation.
    subsidy_affinity = rng.beta(2.0, 2.0, size=n)

    cluster_order_effect = rng.normal(0, C.TRUE_EFFECTS["cluster_random_effect_sd"]["order"], C.N_CLUSTERS)
    cluster_share_effect = rng.normal(0, C.TRUE_EFFECTS["cluster_random_effect_sd"]["share"], C.N_CLUSTERS)

    channel_order_eff = {
        "organic": 0.0,
        "wechat_share": 0.15,
        "paid_ads": 0.10,
        "content": 0.05,
        "offline": -0.10,
    }
    city_order_eff = {1: 0.15, 2: 0.08, 3: 0.0, 4: -0.10}
    channel_share_eff = {
        "organic": 0.0,
        "wechat_share": 0.35,
        "paid_ads": 0.05,
        "content": 0.10,
        "offline": -0.15,
    }
    city_share_eff = {1: 0.08, 2: 0.04, 3: 0.0, 4: -0.05}

    cluster_idx = cluster_ids - 1
    order_lin = (
        0.35 * activity
        + np.array([channel_order_eff[c] for c in channel])
        + np.array([city_order_eff[t] for t in city_tier])
        + cluster_order_effect[cluster_idx]
    )
    share_lin = (
        0.50 * activity
        + np.array([channel_share_eff[c] for c in channel])
        + np.array([city_share_eff[t] for t in city_tier])
        + 0.15 * is_new_user
        + cluster_share_effect[cluster_idx]
    )

    order_base = np.empty(n, dtype=float)
    old_mask = is_new_user == 0
    new_mask = is_new_user == 1
    b0_old = calibrate_intercept(order_lin[old_mask], C.TRUE_EFFECTS["order"]["old"]["baseline_target"])
    b0_new = calibrate_intercept(order_lin[new_mask], C.TRUE_EFFECTS["order"]["new"]["baseline_target"])
    order_base[old_mask] = sigmoid(b0_old + order_lin[old_mask])
    order_base[new_mask] = sigmoid(b0_new + order_lin[new_mask])

    b0_share = calibrate_intercept(share_lin, C.TRUE_EFFECTS["share"]["baseline_target"])
    share_base = sigmoid(b0_share + share_lin)

    # Signup dates: new seed users were acquired within the 30 days before the test.
    old_signup = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 570, size=n), unit="D")
    new_signup = pd.Timestamp("2025-08-01") + pd.to_timedelta(rng.integers(0, 31, size=n), unit="D")
    signup_dates = np.where(is_new_user == 1, new_signup, old_signup)

    users = pd.DataFrame(
        {
            "user_id": user_ids,
            "signup_date": pd.to_datetime(signup_dates).date,
            "city_tier": city_tier,
            "channel": channel,
            "is_new_user": is_new_user,
            "cluster_id": cluster_ids,
            "experiment_eligible": 1,
            "sim_design": "seed",
            "is_registered": 1,
            "preferred_category": preferred_category,
        }
    )
    latent = pd.DataFrame(
        {
            "user_id": user_ids,
            "activity": activity,
            "subsidy_affinity": subsidy_affinity,
            "order_base": order_base,
            "share_base": share_base,
            "cluster_order_effect": cluster_order_effect[cluster_idx],
            "cluster_share_effect": cluster_share_effect[cluster_idx],
        }
    )
    return users, latent, sizes


def build_pre_period_summary(
    users: pd.DataFrame,
    latent: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """User-level 28-day pre-experiment baseline summary.

    This is generated with a separate RNG so it does not perturb the main
    experiment worlds.  It is used for covariate balance, pre-trend checks and
    CUPED variance reduction.
    """
    n = len(users)
    order_base = latent["order_base"].to_numpy()
    share_base = latent["share_base"].to_numpy()
    preferred = users["preferred_category"].to_numpy()
    is_new = users["is_new_user"].to_numpy()

    # Two independent 14-day periods approx = 28-day probability.
    pre_order_prob = 1.0 - (1.0 - order_base) ** 2
    pre_share_prob = 1.0 - (1.0 - share_base) ** 2
    pre_order_flag = rng.random(n) < pre_order_prob
    pre_orders = np.where(pre_order_flag, 1 + rng.poisson(0.40, size=n), 0)
    pre_share_flag = rng.random(n) < pre_share_prob
    pre_share = np.where(pre_share_flag, 1 + rng.poisson(0.30, size=n), 0)

    pre_gmv = np.zeros(n, dtype=float)
    pre_refund = np.zeros(n, dtype=int)
    for i in np.where(pre_orders > 0)[0]:
        category = str(preferred[i]) if rng.random() < 0.55 else str(random_category(rng))
        amount_sum = 0.0
        for _ in range(int(pre_orders[i])):
            amount_sum += _order_amount(rng, category, multiplier=0.90 if is_new[i] == 1 else 1.0)
        pre_gmv[i] = round(amount_sum, 2)
        refund_p = float(C.CATEGORY_REFUND_RATE[category])
        pre_refund[i] = int(rng.binomial(int(pre_orders[i]), min(refund_p, 0.25)))

    return pd.DataFrame(
        {
            "user_id": users["user_id"].to_numpy(),
            "pre_orders_28d": pre_orders.astype(int),
            "pre_gmv_28d": pre_gmv,
            "pre_share_28d": pre_share.astype(int),
            "pre_refund_28d": pre_refund.astype(int),
            "pre_buyer": (pre_orders > 0).astype(int),
        }
    )


def build_incentive_ledger(events: pd.DataFrame) -> pd.DataFrame:
    """Build fixed program-cost ledger for treated events (no order subsidy)."""
    rows: list[dict[str, Any]] = []
    for design, code in [("user", "U"), ("cluster", "C")]:
        ev = events.loc[events["design"].eq(design) & events["experiment_group"].eq("treatment")]
        for event_type, cost_type in [
            ("share_click", "share_click"),
            ("group_formed", "group_formed"),
            ("new_user_signup", "new_user_signup"),
        ]:
            sub = ev.loc[ev["event_type"].eq(event_type)]
            if event_type == "new_user_signup":
                budget_user = sub["sender_id"].to_numpy()
            else:
                budget_user = sub["user_id"].to_numpy()
            cost = float(C.INCENTIVE_COSTS[cost_type])
            for i, (event_id, user_id, cluster_id, event_time) in enumerate(
                zip(
                    sub["event_id"].to_numpy(),
                    budget_user,
                    sub["cluster_id"].to_numpy(),
                    sub["event_time"].to_numpy(),
                ),
                start=1,
            ):
                rows.append(
                    {
                        "ledger_id": f"L{code}{len(rows) + 1:08d}",
                        "design": design,
                        "event_id": event_id,
                        "cost_type": cost_type,
                        "user_id": int(user_id) if pd.notna(user_id) else None,
                        "experiment_group": "treatment",
                        "cluster_id": int(cluster_id),
                        "cost": cost,
                        "event_time": event_time,
                    }
                )
    if not rows:
        return pd.DataFrame(
            columns=[
                "ledger_id",
                "design",
                "event_id",
                "cost_type",
                "user_id",
                "experiment_group",
                "cluster_id",
                "cost",
                "event_time",
            ]
        )
    out = pd.DataFrame(rows)
    out["event_time"] = pd.to_datetime(out["event_time"])
    out["cost"] = out["cost"].astype(float)
    return out


def _ring_and_extra_edges(
    rng: np.random.Generator,
    members: np.ndarray,
    cluster_id: int,
    relation_ring: np.ndarray,
    relation_extra: np.ndarray,
) -> list[tuple[int, int, float, int]]:
    """Create a connected ring + random extra edges inside one community."""
    size = len(members)
    edges: list[tuple[int, int, float, int]] = []
    existing: set[tuple[int, int]] = set()
    # ring
    for i in range(size):
        u = int(members[i])
        v = int(members[(i + 1) % size])
        a, b = (u, v) if u < v else (v, u)
        existing.add((a, b))
        edges.append((a, b, float(relation_ring[i]), cluster_id))
    # extra random edges
    target_extra = int(round(size * 0.45))
    added = 0
    attempts = 0
    while added < target_extra and attempts < target_extra * 200:
        attempts += 1
        i, j = rng.choice(size, size=2, replace=False)
        u = int(members[i])
        v = int(members[j])
        if u == v:
            continue
        a, b = (u, v) if u < v else (v, u)
        if (a, b) in existing:
            continue
        existing.add((a, b))
        edges.append((a, b, float(relation_extra[added % len(relation_extra)]), cluster_id))
        added += 1
    return edges


def build_network(
    rng: np.random.Generator, sizes: np.ndarray
) -> tuple[pd.DataFrame, pd.DataFrame, list[tuple[np.ndarray, np.ndarray]], pd.DataFrame]:
    """Build the social graph, connected-component clusters and adjacency."""
    rel_ring = rng.beta(4, 2, size=int(sizes.max()))
    rel_extra = rng.beta(2, 4, size=int(sizes.max()))
    all_edges: list[tuple[int, int, float, int]] = []
    offset = 0
    for c, size in enumerate(sizes, start=1):
        members = np.arange(offset + 1, offset + int(size) + 1)
        all_edges.extend(_ring_and_extra_edges(rng, members, c, rel_ring, rel_extra))
        offset += int(size)

    edges = pd.DataFrame(all_edges, columns=["user_id", "friend_id", "relation_strength", "cluster_id"])
    edges.insert(0, "edge_id", np.arange(1, len(edges) + 1))
    edges["rel_strength"] = edges["relation_strength"].round(4)
    edges = edges.drop(columns=["rel_strength"])

    # Validate connected components with NetworkX.  Each generated community is
    # connected and no edge crosses communities, so components == communities.
    G = nx.from_pandas_edgelist(edges, "user_id", "friend_id")
    components = list(nx.connected_components(G))
    component_id_by_user: dict[int, int] = {}
    for comp_id, comp in enumerate(components, start=1):
        for u in comp:
            component_id_by_user[u] = comp_id
    edges["connected_component_id"] = edges["user_id"].map(component_id_by_user).astype(int)
    assert (edges["connected_component_id"] == edges["cluster_id"]).all(), "cluster must equal connected component"

    clusters = (
        edges.groupby("cluster_id")
        .agg(n_edges=("edge_id", "count"))
        .reset_index()
    )
    user_counts = (
        pd.DataFrame({"user_id": np.arange(1, C.N_SEED + 1)})
        .assign(cluster_id=np.repeat(np.arange(1, C.N_CLUSTERS + 1), sizes))
        .groupby("cluster_id")
        .size()
        .rename("n_users")
        .reset_index()
    )
    clusters = clusters.merge(user_counts, on="cluster_id", how="right").fillna({"n_edges": 0})
    clusters["n_edges"] = clusters["n_edges"].astype(int)
    clusters["mean_degree"] = (2 * clusters["n_edges"] / clusters["n_users"]).round(3)
    clusters["method"] = "connected_component"

    adj_ids: list[list[int]] = [[] for _ in range(C.N_SEED)]
    adj_rels: list[list[float]] = [[] for _ in range(C.N_SEED)]
    for u, v, r in edges[["user_id", "friend_id", "relation_strength"]].itertuples(index=False, name=None):
        adj_ids[int(u) - 1].append(int(v) - 1)
        adj_rels[int(u) - 1].append(float(r))
        adj_ids[int(v) - 1].append(int(u) - 1)
        adj_rels[int(v) - 1].append(float(r))
    adjacency = [
        (np.array(ids, dtype=int), np.array(rels, dtype=float))
        for ids, rels in zip(adj_ids, adj_rels)
    ]

    return edges, clusters, adjacency, G


def assign_user_level(rng: np.random.Generator) -> np.ndarray:
    t = np.zeros(C.N_SEED, dtype=int)
    t[rng.choice(C.N_SEED, size=C.N_SEED // 2, replace=False)] = 1
    return t


def assign_cluster_level(rng: np.random.Generator, sizes: np.ndarray) -> np.ndarray:
    """Stratified 50/50 cluster randomisation by community size."""
    order = np.argsort(sizes, kind="stable")
    n_strata = 10
    strata = np.array_split(order, n_strata)
    treated = np.zeros(C.N_CLUSTERS, dtype=int)
    for stratum in strata:
        n_treat = len(stratum) // 2
        chosen = rng.choice(stratum, size=n_treat, replace=False)
        treated[chosen] = 1
    return treated


def compute_exposure(
    T: np.ndarray,
    edges: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return binary exposure, treated-neighbour count, and sum of relation strength."""
    u = edges["user_id"].to_numpy() - 1
    v = edges["friend_id"].to_numpy() - 1
    t = T.astype(bool)
    treated_neighbors = np.zeros(C.N_SEED, dtype=float)
    relation_to_treated = np.zeros(C.N_SEED, dtype=float)
    np.add.at(treated_neighbors, u, t[v].astype(float))
    np.add.at(treated_neighbors, v, t[u].astype(float))
    np.add.at(relation_to_treated, u, np.where(t[v], edges["relation_strength"].to_numpy(), 0.0))
    np.add.at(relation_to_treated, v, np.where(t[u], edges["relation_strength"].to_numpy(), 0.0))
    return (treated_neighbors > 0).astype(int), treated_neighbors.astype(int), relation_to_treated


def build_assignments(
    rng: np.random.Generator,
    sizes: np.ndarray,
    edges: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, tuple[np.ndarray, np.ndarray]]]:
    """Create both assignment tables and the user-level exposure mapping."""
    T_user = assign_user_level(rng)
    T_cluster_by_cluster = assign_cluster_level(rng, sizes)
    cluster_ids = np.repeat(np.arange(1, C.N_CLUSTERS + 1), sizes)
    T_cluster = T_cluster_by_cluster[cluster_ids - 1]

    assignments: list[dict[str, Any]] = []
    for i, (uid, cid, t) in enumerate(zip(range(1, C.N_SEED + 1), cluster_ids, T_user), start=1):
        assignments.append(
            {
                "assignment_id": f"UA{i:08d}",
                "design": "user",
                "user_id": uid,
                "cluster_id": int(cid),
                "variant": variant_label(t),
                "exposure_time": C.EXPERIMENT_START,
            }
        )
    for cid, t in enumerate(T_cluster_by_cluster, start=1):
        assignments.append(
            {
                "assignment_id": f"CA{cid:04d}",
                "design": "cluster",
                "user_id": None,
                "cluster_id": cid,
                "variant": variant_label(t),
                "exposure_time": C.EXPERIMENT_START,
            }
        )
    assignment_df = pd.DataFrame(assignments)

    exposure_rows: list[dict[str, Any]] = []
    user_exposure: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for design, T in [("user", T_user), ("cluster", T_cluster)]:
        exposure, treated_n, relation = compute_exposure(T, edges)
        user_exposure[design] = (T, exposure)
        for uid, cid, t, e, tn, rel in zip(
            range(1, C.N_SEED + 1), cluster_ids, T, exposure, treated_n, relation
        ):
            exposure_rows.append(
                {
                    "design": design,
                    "user_id": int(uid),
                    "cluster_id": int(cid),
                    "treatment": int(t),
                    "exposure": int(e),
                    "treated_neighbor_count": int(tn),
                    "relation_to_treated": round(float(rel), 4),
                }
            )
    exposure_df = pd.DataFrame(exposure_rows)
    return assignment_df, exposure_df, user_exposure


# ---------------------------------------------------------------------------
# experiment worlds
# ---------------------------------------------------------------------------


def _order_amount(
    rng: np.random.Generator,
    category: str,
    multiplier: float = 1.0,
) -> float:
    mean = C.CATEGORY_AOV[category] * multiplier
    sigma = 0.55
    mu = np.log(mean) - 0.5 * sigma**2
    return float(round(np.exp(rng.normal(mu, sigma)), 2))


def generate_design(
    design: str,
    T: np.ndarray,
    E: np.ndarray,
    users: pd.DataFrame,
    latent: pd.DataFrame,
    adjacency: list[tuple[np.ndarray, np.ndarray]],
    rng: np.random.Generator,
    design_code: str,
    prospect_base: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate one randomisation world: seed events, orders and new-user records."""
    n = len(users)
    uid = users["user_id"].to_numpy()
    cluster = users["cluster_id"].to_numpy()
    is_new = users["is_new_user"].to_numpy()
    city = users["city_tier"].to_numpy()
    preferred = users["preferred_category"].to_numpy()
    activity = latent["activity"].to_numpy()
    affinity = latent["subsidy_affinity"].to_numpy()
    order_base = latent["order_base"].to_numpy()
    share_base = latent["share_base"].to_numpy()
    T = T.astype(int)
    E = E.astype(int)
    T_str = np.array([variant_label(x) for x in T], dtype=object)
    start = pd.Timestamp(C.EXPERIMENT_START)
    end = pd.Timestamp(C.EXPERIMENT_END)
    day_ns = pd.Timedelta(days=1).value
    link_rng = np.random.default_rng(C.SEED + (700 if design == "user" else 701))
    seed_group_choice: dict[int, dict[str, Any]] = {}
    formed_group_ids: set[str] = set()

    # Embedded direct + spillover effects ---------------------------------
    share_p = np.clip(
        share_base
        + C.TRUE_EFFECTS["share"]["direct"] * T
        + C.TRUE_EFFECTS["share"]["spillover"] * E,
        0.002,
        0.95,
    )
    direct_order = np.where(
        is_new == 1,
        C.TRUE_EFFECTS["order"]["new"]["direct"],
        C.TRUE_EFFECTS["order"]["old"]["direct"],
    )
    spill_order = np.where(
        is_new == 1,
        C.TRUE_EFFECTS["order"]["new"]["spillover"],
        C.TRUE_EFFECTS["order"]["old"]["spillover"],
    )
    order_p = np.clip(order_base + direct_order * T + spill_order * E, 0.002, 0.95)

    events: list[dict[str, Any]] = []
    invite_event_frames: list[pd.DataFrame] = []
    orders: list[dict[str, Any]] = []
    prospects: list[dict[str, Any]] = []

    # Shares ---------------------------------------------------------------
    has_share = rng.random(n) < share_p
    share_lambda_extra = 0.80 + 0.20 * T + 0.10 * E
    n_shares = np.zeros(n, dtype=int)
    share_users = np.where(has_share)[0]
    n_shares[share_users] = 1 + rng.poisson(share_lambda_extra[share_users], size=len(share_users))
    n_shares = np.minimum(n_shares, 4)

    shares: list[dict[str, Any]] = []
    invite_rows: list[dict[str, Any]] = []
    share_counter = 0
    invite_counter = 0
    next_prospect_id = prospect_base

    for u_idx in np.where(n_shares > 0)[0]:
        for _ in range(int(n_shares[u_idx])):
            share_counter += 1
            share_time = start + pd.to_timedelta(rng.uniform(0, 12.0), unit="D")
            category = str(preferred[u_idx]) if rng.random() < 0.55 else str(random_category(rng))
            group_type = "bargain" if rng.random() < 0.30 else "group_buy"
            share_id = f"S{design_code}{share_counter:08d}"
            group_id = f"G{design_code}{share_counter:08d}"
            item_id = random_item_id(rng, category)
            s_rec = {
                "design": design,
                "sender_idx": int(u_idx),
                "share_id": share_id,
                "group_id": group_id,
                "group_type": group_type,
                "category": category,
                "item_id": item_id,
                "share_time": share_time,
                "sender_id": int(uid[u_idx]),
                "sender_cluster": int(cluster[u_idx]),
                "sender_group": T_str[u_idx],
            }
            shares.append(s_rec)
            events.append(
                make_event(
                    design=design,
                    user_id=int(uid[u_idx]),
                    event_time=share_time,
                    event_type="share_click",
                    item_id=item_id,
                    category=category,
                    experiment_group=T_str[u_idx],
                    cluster_id=int(cluster[u_idx]),
                    sender_id=int(uid[u_idx]),
                    sender_group=T_str[u_idx],
                    share_id=share_id,
                    group_id=group_id,
                    group_type=group_type,
                )
            )

            # internal invites: 1-2 weighted neighbours
            neigh_ids, neigh_rels = adjacency[u_idx]
            if len(neigh_ids) > 0:
                n_inv = min(len(neigh_ids), 2 + int(rng.random() < 0.40))
                probs = neigh_rels / neigh_rels.sum()
                chosen = rng.choice(len(neigh_ids), size=n_inv, replace=False, p=probs)
                for pos in chosen:
                    invite_counter += 1
                    v_idx = int(neigh_ids[pos])
                    invite_rows.append(
                        {
                            "design": design,
                            "invite_id": f"I{design_code}{invite_counter:08d}",
                            "sender_idx": int(u_idx),
                            "sender_id": int(uid[u_idx]),
                            "sender_cluster": int(cluster[u_idx]),
                            "sender_group": T_str[u_idx],
                            "invitee_idx": v_idx,
                            "invitee_id": int(uid[v_idx]),
                            "invitee_type": "seed",
                            "invitee_group": T_str[v_idx],
                            "invitee_cluster": int(cluster[v_idx]),
                            "relation_strength": float(neigh_rels[pos]),
                            "invite_time": share_time + pd.to_timedelta(rng.uniform(0.005, 0.20), unit="D"),
                            "share_id": share_id,
                            "group_id": group_id,
                            "group_type": group_type,
                            "category": category,
                            "item_id": item_id,
                            "share_time": share_time,
                        }
                    )

            # external invite: creates a world-specific new-user prospect
            if rng.random() < 0.50:
                invite_counter += 1
                pid = next_prospect_id
                next_prospect_id += 1
                prospects.append(
                    make_user(
                        user_id=pid,
                        signup_date=None,
                        city_tier=int(city[u_idx]),
                        channel="wechat_share",
                        is_new_user=1,
                        cluster_id=int(cluster[u_idx]),
                        experiment_eligible=0,
                        sim_design=design,
                        is_registered=0,
                        preferred_category=str(random_category(rng)),
                    )
                )
                invite_rows.append(
                    {
                        "design": design,
                        "invite_id": f"I{design_code}{invite_counter:08d}",
                        "sender_idx": int(u_idx),
                        "sender_id": int(uid[u_idx]),
                        "sender_cluster": int(cluster[u_idx]),
                        "sender_group": T_str[u_idx],
                        "invitee_idx": -1,
                        "invitee_id": int(pid),
                        "invitee_type": "external",
                        "invitee_group": "external",
                        "invitee_cluster": int(cluster[u_idx]),
                        "relation_strength": 0.20,
                        "invite_time": share_time + pd.to_timedelta(rng.uniform(0.005, 0.20), unit="D"),
                        "share_id": share_id,
                        "group_id": group_id,
                        "group_type": group_type,
                        "category": category,
                        "item_id": item_id,
                        "share_time": share_time,
                    }
                )

    inv = pd.DataFrame(invite_rows)
    share_df = pd.DataFrame(shares)

    if len(inv) > 0:
        inv = inv.reset_index(drop=True)
        is_ext = inv["invitee_type"].eq("external").to_numpy()
        sender_idx = inv["sender_idx"].to_numpy()
        sender_t = T[sender_idx]
        sender_group = inv["sender_group"].to_numpy()
        sender_cluster = inv["sender_cluster"].to_numpy()
        invitee_idx = inv["invitee_idx"].to_numpy()
        # recipient treatment only exists for internal seed invitees
        recipient_t = np.zeros(len(inv), dtype=int)
        internal_mask = ~is_ext
        recipient_t[internal_mask] = T[invitee_idx[internal_mask]]
        rel = inv["relation_strength"].to_numpy()
        group_type = inv["group_type"].to_numpy()

        click_cfg_int = C.TRUE_EFFECTS["invite_click"]["internal"]
        click_cfg_ext = C.TRUE_EFFECTS["invite_click"]["external"]
        p_click = np.where(
            is_ext,
            click_cfg_ext["base"] + click_cfg_ext["sender"] * sender_t,
            click_cfg_int["base"]
            + click_cfg_int["relation"] * rel
            + click_cfg_int["sender"] * sender_t
            + click_cfg_int["recipient"] * recipient_t,
        )
        click_time = inv["invite_time"] + pd.to_timedelta(rng.uniform(0.005, 2.0, size=len(inv)), unit="D")
        clicked = (rng.random(len(inv)) < p_click) & (click_time.to_numpy() < end.to_datetime64())

        # external registration happens between click and join
        reg_cfg = C.TRUE_EFFECTS["new_user_funnel"]["register_given_click"]
        reg_time = click_time + pd.to_timedelta(rng.uniform(0.005, 0.50, size=len(inv)), unit="D")
        registered = (
            is_ext
            & clicked
            & (rng.random(len(inv)) < (reg_cfg["base"] + reg_cfg["sender"] * sender_t))
            & (reg_time.to_numpy() < end.to_datetime64())
        )

        # join seeds directly; external users must register first
        join_key = np.where(is_ext, group_type, group_type)
        base_join = np.where(
            join_key == "bargain",
            C.TRUE_EFFECTS["join"]["bargain"]["base"],
            C.TRUE_EFFECTS["join"]["group_buy"]["base"],
        )
        rel_join = np.where(
            join_key == "bargain",
            C.TRUE_EFFECTS["join"]["bargain"]["relation"],
            C.TRUE_EFFECTS["join"]["group_buy"]["relation"],
        )
        sender_join = np.where(
            join_key == "bargain",
            C.TRUE_EFFECTS["join"]["bargain"]["sender"],
            C.TRUE_EFFECTS["join"]["group_buy"]["sender"],
        )
        recipient_join = np.where(
            join_key == "bargain",
            C.TRUE_EFFECTS["join"]["bargain"]["recipient"],
            C.TRUE_EFFECTS["join"]["group_buy"]["recipient"],
        )
        p_join = base_join + rel_join * rel + sender_join * sender_t + recipient_join * recipient_t
        # External users join after registration, and have a slightly lower base.
        p_join = np.where(is_ext, p_join - 0.10, p_join)
        eligible_join = (internal_mask & clicked) | (is_ext & registered)
        join_start = np.where(is_ext, reg_time.to_numpy(), click_time.to_numpy())
        join_time = pd.Series(
            pd.to_datetime(join_start) + pd.to_timedelta(rng.uniform(0.005, 1.0, size=len(inv)), unit="D"),
            index=inv.index,
        )
        joined = eligible_join & (rng.random(len(inv)) < p_join) & (join_time.to_numpy() < end.to_datetime64())

        # Vectorised invite-event construction.  Invite events are the bulk of
        # the event log, so building four aligned dataframes avoids ~100k
        # row-by-row .at accesses.
        invite_event_frames.append(
            _invite_event_frame(
                inv,
                "invite_sent",
                inv["sender_id"].to_numpy(),
                inv["invite_time"].to_numpy(),
                sender_group,
            )
        )
        if clicked.any():
            inv_click = inv.loc[clicked]
            exp_click = np.where(
                inv_click["invitee_type"].eq("external").to_numpy(),
                inv_click["sender_group"].to_numpy(),
                inv_click["invitee_group"].to_numpy(),
            )
            invite_event_frames.append(
                _invite_event_frame(
                    inv_click,
                    "invite_click",
                    inv_click["invitee_id"].to_numpy(),
                    click_time.loc[clicked].to_numpy(),
                    exp_click,
                )
            )
        ext_signup = is_ext & registered
        if ext_signup.any():
            inv_signup = inv.loc[ext_signup]
            invite_event_frames.append(
                _invite_event_frame(
                    inv_signup,
                    "new_user_signup",
                    inv_signup["invitee_id"].to_numpy(),
                    reg_time.loc[ext_signup].to_numpy(),
                    inv_signup["sender_group"].to_numpy(),
                )
            )
        if joined.any():
            inv_join = inv.loc[joined]
            exp_join = np.where(
                inv_join["invitee_type"].eq("external").to_numpy(),
                inv_join["sender_group"].to_numpy(),
                inv_join["invitee_group"].to_numpy(),
            )
            invite_event_frames.append(
                _invite_event_frame(
                    inv_join,
                    "group_join",
                    inv_join["invitee_id"].to_numpy(),
                    join_time.loc[joined].to_numpy(),
                    exp_join,
                )
            )

        # persist the computed invite fields for later group/order logic
        inv["clicked"] = clicked
        inv["click_time"] = click_time
        inv["registered"] = registered
        inv["reg_time"] = reg_time
        inv["joined"] = joined
        inv["join_time"] = join_time

    if len(share_df) > 0:
        share_df = share_df.reset_index(drop=True)
        # group formation: at least one join, then a short fulfilment delay
        formed_groups = pd.DataFrame()
        if len(inv) > 0 and inv["joined"].any():
            joined_groups = inv.loc[inv["joined"]].groupby("group_id", as_index=False)["join_time"].max()
            joined_groups = joined_groups.merge(
                share_df[["group_id", "sender_idx", "sender_id", "sender_cluster", "sender_group", "share_id", "group_type", "category", "item_id"]],
                on="group_id",
                how="inner",
            )
            formed_time = joined_groups["join_time"] + pd.to_timedelta(
                rng.uniform(0.01, 1.0, size=len(joined_groups)), unit="D"
            )
            formed_mask = formed_time.to_numpy() < end.to_datetime64()
            formed_groups = joined_groups.loc[formed_mask].copy()
            formed_groups["formed_time"] = formed_time.loc[formed_mask].to_numpy()
            if len(formed_groups):
                formed_group_ids = set(formed_groups["group_id"].astype(str))
                membership: list[dict[str, Any]] = []
                group_map = formed_groups.set_index("group_id").to_dict("index")
                for row in formed_groups.itertuples():
                    membership.append(
                        {
                            "user_idx": int(row.sender_idx),
                            "group_id": row.group_id,
                            "group_type": row.group_type,
                            "category": row.category,
                            "formed_time": pd.Timestamp(row.formed_time),
                        }
                    )
                seed_joiners = inv.loc[
                    inv["joined"]
                    & inv["invitee_type"].eq("seed")
                    & inv["group_id"].isin(group_map.keys())
                ]
                for row in seed_joiners.itertuples():
                    g = group_map.get(row.group_id)
                    if g is None:
                        continue
                    membership.append(
                        {
                            "user_idx": int(row.invitee_idx),
                            "group_id": row.group_id,
                            "group_type": g["group_type"],
                            "category": g["category"],
                            "formed_time": pd.Timestamp(g["formed_time"]),
                        }
                    )
                for item in sorted(membership, key=lambda x: x["formed_time"]):
                    seed_group_choice.setdefault(item["user_idx"], item)
            for i in range(len(formed_groups)):
                row = formed_groups.iloc[i]
                events.append(
                    make_event(
                        design=design,
                        user_id=int(row["sender_id"]),
                        event_time=pd.Timestamp(row["formed_time"]),
                        event_type="group_formed",
                        item_id=int(row["item_id"]),
                        category=row["category"],
                        experiment_group=row["sender_group"],
                        cluster_id=int(row["sender_cluster"]),
                        sender_id=int(row["sender_id"]),
                        sender_group=row["sender_group"],
                        share_id=row["share_id"],
                        group_id=row["group_id"],
                        group_type=row["group_type"],
                    )
                )

    # Seed orders ----------------------------------------------------------
    order_counter = 0
    has_order = rng.random(n) < order_p
    order_idx = np.where(has_order)[0]
    for u_idx in order_idx:
        # first order early enough to leave room for repeat purchase
        t_cur = start + pd.to_timedelta(rng.uniform(0, 10.5), unit="D")
        temp_orders: list[dict[str, Any]] = []

        def build_temp_order(category: str, order_time: pd.Timestamp) -> dict[str, Any]:
            amount = _order_amount(rng, category, multiplier=0.90 if is_new[u_idx] == 1 else 1.0)
            subsidy_rate = np.clip(
                C.CATEGORY_SUBSIDY_RATE[category]
                + C.TRUE_EFFECTS["subsidy_rate"]["new_user_extra"] * is_new[u_idx]
                + C.TRUE_EFFECTS["subsidy_rate"]["direct"] * T[u_idx]
                + C.TRUE_EFFECTS["subsidy_rate"]["spillover"] * E[u_idx]
                + 0.030 * (affinity[u_idx] - 0.5),
                0.02,
                0.40,
            )
            subsidy_cost = round(float(amount * subsidy_rate), 2)
            refund_p = np.clip(
                C.CATEGORY_REFUND_RATE[category]
                + C.TRUE_EFFECTS["refund"]["direct"] * T[u_idx]
                + C.TRUE_EFFECTS["refund"]["spillover"] * E[u_idx],
                0.0,
                0.25,
            )
            refunded = bool(rng.random() < refund_p)
            refund_time = order_time + pd.to_timedelta(rng.uniform(0.05, 1.0), unit="D")
            if refund_time >= end:
                refunded = False
            item_id = random_item_id(rng, category)
            return {
                "order_time": order_time,
                "category": category,
                "amount": amount,
                "subsidy_cost": subsidy_cost,
                "is_refunded": int(refunded),
                "refund_time": refund_time if refunded else None,
                "item_id": item_id,
            }

        first_category = str(preferred[u_idx]) if rng.random() < 0.55 else str(random_category(rng))
        temp_orders.append(build_temp_order(first_category, t_cur))

        # Repeat depends on the first-order category, latent affinity, and the
        # experiment.  Higher-affinity users are more subsidy-sensitive and get
        # a larger incremental repeat response.
        cat_base = C.CATEGORY_REPEAT_BASE[first_category]
        hetero = C.TRUE_EFFECTS["repeat"]["hetero"] * (affinity[u_idx] - 0.5)
        base_lambda = (
            cat_base
            + C.TRUE_EFFECTS["repeat"]["affinity_slope"] * (affinity[u_idx] - 0.5)
            + 0.05 * activity[u_idx]
            + (C.TRUE_EFFECTS["repeat"]["direct"] + hetero) * T[u_idx]
            + (C.TRUE_EFFECTS["repeat"]["spillover"] + hetero) * E[u_idx]
        )
        n_extra = int(min(3, rng.poisson(max(base_lambda, 0.02))))
        cat_prev = first_category
        for _ in range(n_extra):
            gap = rng.uniform(0.5, 5.0)
            t_cur = t_cur + pd.to_timedelta(gap, unit="D")
            if t_cur >= end:
                break
            r = rng.random()
            if r < 0.55:
                category = cat_prev
            elif r < 0.75:
                category = str(preferred[u_idx])
            else:
                category = str(random_category(rng))
            temp_orders.append(build_temp_order(category, t_cur))
            cat_prev = category
        temp_orders.sort(key=lambda x: x["order_time"])
        group_choice = seed_group_choice.get(int(u_idx))
        group_order_seq: int | None = None
        if group_choice is not None and link_rng.random() < C.GROUP_ORDER_LINK_PROB:
            for candidate_seq, candidate in enumerate(temp_orders, start=1):
                if candidate["order_time"] >= group_choice["formed_time"]:
                    group_order_seq = candidate_seq
                    break
        for seq, rec in enumerate(temp_orders, start=1):
            order_counter += 1
            order_id = f"O{design_code}{order_counter:08d}"
            is_new_buyer = int(is_new[u_idx] == 1 and seq == 1)
            is_group_order = seq == group_order_seq
            orders.append(
                make_order(
                    order_id=order_id,
                    user_id=int(uid[u_idx]),
                    order_time=rec["order_time"],
                    amount=rec["amount"],
                    category=rec["category"],
                    subsidy_cost=rec["subsidy_cost"],
                    is_new_buyer=is_new_buyer,
                    design=design,
                    experiment_group=T_str[u_idx],
                    cluster_id=int(cluster[u_idx]),
                    inviter_id=None,
                    order_seq=seq,
                    is_refunded=rec["is_refunded"],
                    group_id=group_choice["group_id"] if is_group_order else None,
                    group_type=group_choice["group_type"] if is_group_order else None,
                    order_type="group" if is_group_order else "direct",
                )
            )
            events.append(
                make_event(
                    design=design,
                    user_id=int(uid[u_idx]),
                    event_time=rec["order_time"],
                    event_type="order_paid",
                    item_id=rec["item_id"],
                    category=rec["category"],
                    experiment_group=T_str[u_idx],
                    cluster_id=int(cluster[u_idx]),
                    sender_id=None,
                    sender_group=T_str[u_idx],
                    order_id=order_id,
                    group_id=group_choice["group_id"] if is_group_order else None,
                    group_type=group_choice["group_type"] if is_group_order else None,
                )
            )
            if rec["is_refunded"]:
                events.append(
                    make_event(
                        design=design,
                        user_id=int(uid[u_idx]),
                        event_time=rec["refund_time"],
                        event_type="refund",
                        item_id=rec["item_id"],
                        category=rec["category"],
                        experiment_group=T_str[u_idx],
                        cluster_id=int(cluster[u_idx]),
                        sender_id=None,
                        sender_group=T_str[u_idx],
                        order_id=order_id,
                        group_id=group_choice["group_id"] if is_group_order else None,
                    )
                )

    # External new-user first orders --------------------------------------
    if len(inv) > 0:
        ext = inv.loc[is_ext & inv["registered"]].copy()
        if len(ext) > 0:
            ext["order_prob"] = (
                C.TRUE_EFFECTS["new_user_funnel"]["first_order_given_register"]["base"]
                + C.TRUE_EFFECTS["new_user_funnel"]["first_order_given_register"]["sender"] * T[ext["sender_idx"].to_numpy()]
                + 0.04 * ext["joined"].astype(int).to_numpy()
            )
            ext["will_order"] = rng.random(len(ext)) < ext["order_prob"].to_numpy()
            for i, (_, row) in enumerate(ext.loc[ext["will_order"]].iterrows()):
                base_time = max(row["reg_time"], row["join_time"] if row["joined"] else row["reg_time"])
                order_time = base_time + pd.to_timedelta(rng.uniform(0.005, 1.5), unit="D")
                if order_time >= end:
                    continue
                category = str(row["category"]) if rng.random() < 0.60 else str(random_category(rng))
                amount = _order_amount(rng, category, multiplier=0.85)
                subsidy_rate = np.clip(
                    C.CATEGORY_SUBSIDY_RATE[category]
                    + C.TRUE_EFFECTS["subsidy_rate"]["new_user_extra"]
                    + C.TRUE_EFFECTS["subsidy_rate"]["direct"] * T[int(row["sender_idx"])],
                    0.02,
                    0.40,
                )
                subsidy_cost = round(float(amount * subsidy_rate), 2)
                refund_p = np.clip(
                    C.CATEGORY_REFUND_RATE[category]
                    + C.TRUE_EFFECTS["refund"]["direct"] * T[int(row["sender_idx"])],
                    0.0,
                    0.25,
                )
                refunded = bool(rng.random() < refund_p)
                refund_time = order_time + pd.to_timedelta(rng.uniform(0.05, 1.0), unit="D")
                if refund_time >= end:
                    refunded = False
                order_counter += 1
                order_id = f"O{design_code}{order_counter:08d}"
                item_id = random_item_id(rng, category)
                is_group_order = bool(row["joined"]) and str(row["group_id"]) in formed_group_ids
                group_id_value = row["group_id"] if is_group_order else None
                group_type_value = row["group_type"] if is_group_order else None
                orders.append(
                    make_order(
                        order_id=order_id,
                        user_id=int(row["invitee_id"]),
                        order_time=order_time,
                        amount=amount,
                        category=category,
                        subsidy_cost=subsidy_cost,
                        is_new_buyer=1,
                        design=design,
                        experiment_group=row["sender_group"],
                        cluster_id=int(row["sender_cluster"]),
                        inviter_id=int(row["sender_id"]),
                        order_seq=1,
                        is_refunded=int(refunded),
                        group_id=group_id_value,
                        group_type=group_type_value,
                        order_type="group" if is_group_order else "direct",
                    )
                )
                events.append(
                    make_event(
                        design=design,
                        user_id=int(row["invitee_id"]),
                        event_time=order_time,
                        event_type="order_paid",
                        item_id=item_id,
                        category=category,
                        experiment_group=row["sender_group"],
                        cluster_id=int(row["sender_cluster"]),
                        sender_id=int(row["sender_id"]),
                        sender_group=row["sender_group"],
                        invite_id=row["invite_id"],
                        share_id=row["share_id"],
                        group_id=group_id_value,
                        group_type=group_type_value,
                        invitee_id=int(row["invitee_id"]),
                        invitee_type="external",
                        invitee_group="external",
                        order_id=order_id,
                    )
                )
                if refunded:
                    events.append(
                        make_event(
                            design=design,
                            user_id=int(row["invitee_id"]),
                            event_time=refund_time,
                            event_type="refund",
                            item_id=item_id,
                            category=category,
                            experiment_group=row["sender_group"],
                            cluster_id=int(row["sender_cluster"]),
                            sender_id=int(row["sender_id"]),
                            sender_group=row["sender_group"],
                            order_id=order_id,
                            group_id=group_id_value,
                        )
                    )
                # mark prospect as registered
                for p in prospects:
                    if int(p["user_id"]) == int(row["invitee_id"]):
                        p["is_registered"] = 1
                        p["signup_date"] = pd.Timestamp(row["reg_time"]).date()
                        break
        # mark all registered prospects, even those without an order
        reg_ids = set(ext["invitee_id"].astype(int).tolist()) if len(ext) > 0 else set()
        if reg_ids:
            for p in prospects:
                if int(p["user_id"]) in reg_ids:
                    p["is_registered"] = 1
                    # preserve order-path signup date if already set
                    if p["signup_date"] is None:
                        rr = ext.loc[ext["invitee_id"] == int(p["user_id"]), "reg_time"]
                        if len(rr) > 0:
                            p["signup_date"] = pd.Timestamp(rr.iloc[0]).date()

    # Complaints -----------------------------------------------------------
    complaint_users = np.where(rng.random(n) < 0.003)[0]
    for u_idx in complaint_users:
        cat = str(preferred[u_idx])
        events.append(
            make_event(
                design=design,
                user_id=int(uid[u_idx]),
                event_time=start + pd.to_timedelta(rng.uniform(0, 14.0), unit="D"),
                event_type="complaint",
                item_id=random_item_id(rng, cat),
                category=cat,
                experiment_group=T_str[u_idx],
                cluster_id=int(cluster[u_idx]),
                sender_id=None,
                sender_group=T_str[u_idx],
            )
        )

    # event ids ------------------------------------------------------------
    event_frames: list[pd.DataFrame] = []
    if events:
        event_frames.append(pd.DataFrame(events))
    event_frames.extend(invite_event_frames)
    if event_frames:
        ev = pd.concat(event_frames, ignore_index=True, sort=False)
        ev = ev.reindex(columns=EVENT_COLUMNS)
        ev["event_time"] = pd.to_datetime(ev["event_time"])
        ev = ev.sort_values(["event_time", "event_type", "user_id"]).reset_index(drop=True)
        ev["event_id"] = [f"E{design_code}{i:08d}" for i in range(1, len(ev) + 1)]
        events = ev.to_dict("records")
    if orders:
        od = pd.DataFrame(orders)
        od["order_time"] = pd.to_datetime(od["order_time"])
        od = od.sort_values(["order_time", "order_id"]).reset_index(drop=True)
        orders = od.to_dict("records")

    return events, orders, prospects


# ---------------------------------------------------------------------------
# operations mart: 180-day group-level daily data
# ---------------------------------------------------------------------------


def generate_ops_daily(rng: np.random.Generator) -> pd.DataFrame:
    """Generate the daily operations mart used for attribution and thresholds.

    The mart is deliberately independent from the experiment.  It represents a
    180-day business-as-usual history with weekday effects, promo days, and a
    clear but localized incident in 低线城市生鲜补贴 in late August.
    """
    dates = pd.date_range(C.OPS_START, C.OPS_END, freq="D")
    channels = C.CHANNELS
    city_tiers = C.CITY_TIERS
    categories = C.CATEGORIES
    user_types = ["new", "old"]

    cells = pd.DataFrame(
        list(product(channels, city_tiers, categories, user_types)),
        columns=["channel", "city_tier", "category", "user_type"],
    )
    cells["p_channel"] = cells["channel"].map(dict(zip(C.CHANNELS, C.CHANNEL_PROBS)))
    cells["p_city"] = cells["city_tier"].map(dict(zip(C.CITY_TIERS, C.CITY_TIER_PROBS)))
    cells["p_category"] = cells["category"].map(dict(zip(C.CATEGORIES, C.CATEGORY_PROBS)))
    cells["p_user_type"] = cells["user_type"].map({"new": 0.32, "old": 0.68})
    cells["base_prob"] = cells["p_channel"] * cells["p_city"] * cells["p_category"] * cells["p_user_type"]
    cells["base_prob"] = cells["base_prob"] / cells["base_prob"].sum()

    channel_form = {"organic": 0.03, "wechat_share": 0.02, "paid_ads": -0.04, "content": 0.00, "offline": -0.02}
    city_form = {1: 0.03, 2: 0.01, 3: 0.00, 4: -0.03}
    category_form = {"生鲜": 0.02, "食品饮料": 0.00, "日用百货": 0.00, "服饰鞋包": -0.03, "美妆个护": -0.02, "数码家电": -0.05}
    user_form = {"new": -0.04, "old": 0.02}
    channel_pay = {"organic": 0.02, "wechat_share": 0.01, "paid_ads": -0.02, "content": 0.00, "offline": -0.03}
    category_pay = {"生鲜": 0.01, "食品饮料": 0.00, "日用百货": 0.00, "服饰鞋包": -0.02, "美妆个护": -0.01, "数码家电": -0.04}
    category_subsidy = C.CATEGORY_SUBSIDY_RATE
    category_refund = C.CATEGORY_REFUND_RATE
    city_aov_mult = {1: 1.12, 2: 1.04, 3: 0.97, 4: 0.90}

    weekday_volume = [0.95, 0.98, 1.00, 1.02, 1.08, 1.12, 1.10]  # Monday .. Sunday
    weekday_form = [-0.010, 0.000, 0.005, 0.010, 0.020, 0.015, 0.005]
    promo_names = {
        date(2025, 3, 8): "女神节",
        date(2025, 5, 20): "520",
        date(2025, 6, 18): "618",
        date(2025, 7, 17): "717",
        date(2025, 8, 18): "818",
    }

    rows: list[pd.DataFrame] = []
    # cell-level constants
    cell_form_offset = (
        cells["channel"].map(channel_form).to_numpy()
        + cells["city_tier"].map(city_form).to_numpy()
        + cells["category"].map(category_form).to_numpy()
        + cells["user_type"].map(user_form).to_numpy()
    )
    cell_pay_offset = cells["channel"].map(channel_pay).to_numpy() + cells["category"].map(category_pay).to_numpy()
    cell_pay_offset = cell_pay_offset + np.where(cells["user_type"].eq("old"), 0.01, -0.02)
    cell_aov = (
        cells["category"].map(C.CATEGORY_AOV).to_numpy()
        * cells["city_tier"].map(city_aov_mult).to_numpy()
    )
    cell_subsidy = cells["category"].map(category_subsidy).to_numpy() + np.where(cells["user_type"].eq("new"), 0.02, 0.0)
    cell_refund = cells["category"].map(category_refund).to_numpy() + np.where(cells["channel"].eq("paid_ads"), 0.005, 0.0)

    for day_idx, d in enumerate(dates):
        d_date = d.date()
        is_promo = d_date in C.OPS_PROMO_DATES
        promo_name = promo_names.get(d_date, "")
        is_incident_date = C.OPS_INCIDENT_START <= d_date <= C.OPS_INCIDENT_END
        weekday = d.dayofweek
        total = 6000.0 * (1.0 + 0.0015 * day_idx)
        total *= weekday_volume[weekday]
        total *= 1.55 if is_promo else 1.0
        total *= 1.0 + rng.normal(0, 0.025)
        expected = np.maximum(total * cells["base_prob"].to_numpy(), 0.05)
        created = rng.poisson(expected)

        form_p = (
            0.74
            + cell_form_offset
            + weekday_form[weekday]
            + (-0.035 if is_promo else 0.0)
        )
        pay_p = (
            0.78
            + cell_pay_offset
            + (-0.020 if is_promo else 0.0)
        )
        subsidy_rate = cell_subsidy + (0.020 if is_promo else 0.0)
        refund_p = cell_refund + (0.010 if is_promo else 0.0)
        aov = cell_aov * (1.05 if is_promo else 1.0)

        # Incident: paid_ads x 生鲜 x tier 3/4; new users hit harder.
        affected = (
            cells["channel"].eq("paid_ads").to_numpy()
            & cells["category"].eq("生鲜").to_numpy()
            & cells["city_tier"].isin([3, 4]).to_numpy()
        )
        if is_incident_date:
            form_p = form_p - np.where(affected, 0.30, 0.0)
            form_p = form_p - np.where(affected & cells["user_type"].eq("new").to_numpy(), 0.15, 0.0)
            subsidy_rate = subsidy_rate * np.where(
                affected,
                np.where(cells["user_type"].eq("new").to_numpy(), 0.65, 0.85),
                1.0,
            )

        form_p = np.clip(form_p, 0.15, 0.95)
        pay_p = np.clip(pay_p, 0.30, 0.95)
        subsidy_rate = np.clip(subsidy_rate, 0.01, 0.40)
        refund_p = np.clip(refund_p, 0.0, 0.30)

        formed = rng.binomial(created, form_p)
        joiners = rng.poisson(created * (1.4 + 0.6 * form_p))
        paid_orders = rng.binomial(formed, pay_p)
        gmv = paid_orders * aov * rng.lognormal(0.0, 0.10, size=len(cells))
        subsidy_cost = paid_orders * aov * subsidy_rate * rng.lognormal(0.0, 0.08, size=len(cells))
        refund_orders = rng.binomial(paid_orders, refund_p)
        complaint_p = 0.0015 + np.where(cells["user_type"].eq("new"), 0.0010, 0.0) + (0.0010 if is_promo else 0.0)
        complaints = rng.poisson(paid_orders * complaint_p)

        day_df = cells[
            ["channel", "city_tier", "category", "user_type"]
        ].copy()
        day_df["date"] = d_date
        day_df["is_promo"] = int(is_promo)
        day_df["promo_name"] = promo_name
        day_df["groups_created"] = created
        day_df["groups_formed"] = formed
        day_df["joiners"] = joiners
        day_df["paid_orders"] = paid_orders
        day_df["gmv"] = np.round(gmv, 2)
        day_df["subsidy_cost"] = np.round(subsidy_cost, 2)
        day_df["refund_orders"] = refund_orders
        day_df["complaints"] = complaints
        rows.append(day_df)

    ops = pd.concat(rows, ignore_index=True)
    ops = ops[
        [
            "date",
            "channel",
            "city_tier",
            "category",
            "user_type",
            "is_promo",
            "promo_name",
            "groups_created",
            "groups_formed",
            "joiners",
            "paid_orders",
            "gmv",
            "subsidy_cost",
            "refund_orders",
            "complaints",
        ]
    ]
    return ops


def build_ops_incidents() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "incident_id": "INC-2025-0822",
                "start_date": C.OPS_INCIDENT_START,
                "end_date": C.OPS_INCIDENT_END,
                "channel": "paid_ads",
                "category": "生鲜",
                "city_tiers": "3,4",
                "user_type": "all; new severe",
                "incident_type": "subsidy_budget_tightening",
                "description": "低线城市生鲜补贴预算收紧，新客首单券优先耗尽，付费投放渠道成团率下降",
                "owner": "增长运营 + 补贴策略",
            }
        ]
    )


# ---------------------------------------------------------------------------
# top-level entry point
# ---------------------------------------------------------------------------


def generate_all(output_dir: Path | None = None) -> dict[str, Any]:
    output_dir = output_dir or C.DATA_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    C.TRUTH_DIR.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(C.SEED)
    users, latent, sizes = build_users(rng)
    pre_period = build_pre_period_summary(users, latent, np.random.default_rng(C.SEED + 777))
    edges, clusters, adjacency, graph = build_network(rng, sizes)
    assignment_df, exposure_df, user_exposure = build_assignments(rng, sizes, edges)

    all_events: list[dict[str, Any]] = []
    all_orders: list[dict[str, Any]] = []
    all_prospects: list[dict[str, Any]] = []

    for design, code, prospect_base, seed_offset in [
        ("user", "U", 100_000, 11),
        ("cluster", "C", 200_000, 23),
    ]:
        T, E = user_exposure[design]
        design_rng = np.random.default_rng(C.SEED + seed_offset)
        events, orders, prospects = generate_design(
            design=design,
            T=T,
            E=E,
            users=users,
            latent=latent,
            adjacency=adjacency,
            rng=design_rng,
            design_code=code,
            prospect_base=prospect_base,
        )
        all_events.extend(events)
        all_orders.extend(orders)
        all_prospects.extend(prospects)

    events_df = pd.DataFrame(all_events)
    orders_df = pd.DataFrame(all_orders)
    prospects_df = pd.DataFrame(all_prospects)
    incentive_ledger = build_incentive_ledger(events_df)

    # user table: seed users plus world-specific new-user prospects
    users_df = pd.concat([users, prospects_df], ignore_index=True, sort=False)
    users_df = users_df[USER_COLUMNS]

    # Normalise timestamps for CSV.
    events_df["event_time"] = pd.to_datetime(events_df["event_time"])
    orders_df["order_time"] = pd.to_datetime(orders_df["order_time"])
    assignment_df["exposure_time"] = pd.to_datetime(assignment_df["exposure_time"])

    ops_rng = np.random.default_rng(C.SEED + 101)
    ops = generate_ops_daily(ops_rng)
    incidents = build_ops_incidents()

    # latent truth is kept out of the main analysis tables; it is only used for
    # validation of the repurchase proxy and embedded-effect checks.
    latent_out = latent.copy()
    latent_out["true_order_direct"] = np.where(
        users["is_new_user"] == 1,
        C.TRUE_EFFECTS["order"]["new"]["direct"],
        C.TRUE_EFFECTS["order"]["old"]["direct"],
    )
    latent_out["true_order_spillover"] = np.where(
        users["is_new_user"] == 1,
        C.TRUE_EFFECTS["order"]["new"]["spillover"],
        C.TRUE_EFFECTS["order"]["old"]["spillover"],
    )

    # write data tables
    users_df.to_csv(output_dir / "users.csv", index=False)
    edges.to_csv(output_dir / "social_edges.csv", index=False)
    events_df.to_csv(output_dir / "events.csv", index=False)
    orders_df.to_csv(output_dir / "orders.csv", index=False)
    assignment_df.to_csv(output_dir / "experiment_assignment.csv", index=False)
    exposure_df.to_csv(output_dir / "user_exposure.csv", index=False)
    clusters.to_csv(output_dir / "clusters.csv", index=False)
    ops.to_csv(output_dir / "ops_group_daily.csv", index=False)
    incidents.to_csv(output_dir / "ops_incidents.csv", index=False)
    pre_period.to_csv(output_dir / "pre_period_user_summary.csv", index=False)
    incentive_ledger.to_csv(output_dir / "incentive_ledger.csv", index=False)
    (C.TRUTH_DIR / "simulation_assumptions.json").write_text(
        json.dumps(
            {
                "pre_period_days": C.PRE_PERIOD_DAYS,
                "incentive_costs": C.INCENTIVE_COSTS,
                "group_order_link_prob": C.GROUP_ORDER_LINK_PROB,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    latent_out.to_csv(C.TRUTH_DIR / "latent_users.csv", index=False)
    (C.TRUTH_DIR / "true_effects.json").write_text(
        json.dumps(C.TRUE_EFFECTS, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    summary = {
        "seed": C.SEED,
        "n_seed_users": int(len(users)),
        "n_total_users": int(len(users_df)),
        "n_new_user_prospects": int(len(prospects_df)),
        "n_clusters": int(len(clusters)),
        "n_edges": int(len(edges)),
        "n_events": int(len(events_df)),
        "n_orders": int(len(orders_df)),
        "n_pre_period_users": int(len(pre_period)),
        "n_incentive_ledger": int(len(incentive_ledger)),
        "incentive_costs": C.INCENTIVE_COSTS,
        "group_order_link_prob": C.GROUP_ORDER_LINK_PROB,
        "n_ops_rows": int(len(ops)),
        "promo_days": [str(x) for x in sorted(C.OPS_PROMO_DATES)],
        "incident_start": str(C.OPS_INCIDENT_START),
        "incident_end": str(C.OPS_INCIDENT_END),
        "experiment_start": str(C.EXPERIMENT_START),
        "experiment_end": str(C.EXPERIMENT_END),
    }
    (output_dir / "simulation_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary
