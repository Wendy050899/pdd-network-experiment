"""Network interference, contamination and viral-propagation metrics."""

from __future__ import annotations

import json
from collections import Counter, deque
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd

from . import config as C
from .data import arm_mapping, build_seed_frame, load_tables, seed_users
from .stats import two_proportion_test


def _control_denominator(data: dict[str, pd.DataFrame], design: str) -> int:
    users = seed_users(data)
    if design == "user":
        return int(arm_mapping(data, design).reindex(users["user_id"]).eq("control").sum())
    return int(arm_mapping(data, design).reindex(users["cluster_id"]).eq("control").sum())


def compute_network_interference(data: dict[str, pd.DataFrame]) -> dict[str, Any]:
    edges = data["edges"].copy()
    events = data["events"]
    users = seed_users(data)
    n_seed = len(users)

    summary: dict[str, Any] = {
        "n_seed_users": int(n_seed),
        "n_clusters": int(data["clusters"].shape[0]),
        "n_edges": int(len(edges)),
        "avg_degree": round(float(2 * len(edges) / n_seed), 3),
        "designs": {},
    }

    for design in ["user", "cluster"]:
        mapping = arm_mapping(data, design)
        if design == "user":
            edge_t_u = edges["user_id"].map(mapping)
            edge_t_v = edges["friend_id"].map(mapping)
            # map T for each seed user
            user_variant = users["user_id"].map(mapping)
        else:
            edge_t_u = edges["cluster_id"].map(mapping)
            edge_t_v = edges["cluster_id"].map(mapping)
            user_variant = users["cluster_id"].map(mapping)
        cross = edge_t_u.ne(edge_t_v)
        cross_edges = int(cross.sum())
        total_edges = int(len(edges))

        # Structural contamination from the exposure mapping.
        expo = data["exposure"].loc[data["exposure"]["design"].eq(design)]
        ctrl = expo.loc[expo["treatment"].eq(0)]
        contaminated = int(ctrl["exposure"].sum())
        ctrl_n = int(len(ctrl))

        # Actual touch: a control seed user received at least one invitation
        # from a treated sender.
        internal_inv = events.loc[
            events["design"].eq(design)
            & events["event_type"].eq("invite_sent")
            & events["invitee_type"].eq("seed")
        ]
        touched = internal_inv.loc[
            internal_inv["sender_group"].eq("treatment")
            & internal_inv["invitee_group"].eq("control"),
            "invitee_id",
        ].nunique()
        cross_inv = internal_inv.loc[internal_inv["sender_group"].ne(internal_inv["invitee_group"])]
        cross_inv_ratio = float(len(cross_inv) / len(internal_inv)) if len(internal_inv) else float("nan")

        # Cross-arm share edge ratio is the behavioural analogue of a social
        # edge crossing arms; it is distinct from the structural edge ratio.
        design_summary = {
            "cross_group_social_edges": cross_edges,
            "total_social_edges": total_edges,
            "cross_group_edge_ratio": round(cross_edges / total_edges, 6),
            "control_users": ctrl_n,
            "control_users_with_treated_neighbor": contaminated,
            "structural_contamination_rate": round(contaminated / ctrl_n, 6) if ctrl_n else None,
            "control_users_actually_touched": int(touched),
            "actual_touch_rate": round(float(touched / ctrl_n), 6) if ctrl_n else None,
            "internal_invites": int(len(internal_inv)),
            "cross_group_invites": int(len(cross_inv)),
            "cross_group_invite_ratio": round(cross_inv_ratio, 6),
            "mean_treated_neighbors_all_users": round(float(expo["treated_neighbor_count"].mean()), 3),
            "share_treated_neighbors_all_users": round(
                float((expo["treated_neighbor_count"] > 0).mean()), 6
            ),
        }
        summary["designs"][design] = design_summary

        # Viral propagation metrics, arm-free and by arm.
        ev = events.loc[events["design"].eq(design)]
        sent = ev.loc[ev["event_type"].eq("invite_sent")]
        clicks = ev.loc[ev["event_type"].eq("invite_click")]
        ext_sent = sent.loc[sent["invitee_type"].eq("external")]
        ext_clicks = clicks.loc[clicks["invitee_type"].eq("external")]
        signups = ev.loc[ev["event_type"].eq("new_user_signup")]
        n_sharers = sent["sender_id"].nunique()
        design_summary.update(
            {
                "invites_sent": int(len(sent)),
                "invites_per_seed_user": round(len(sent) / n_seed, 4),
                "invites_per_sharing_user": round(len(sent) / n_sharers, 4) if n_sharers else None,
                "invite_click_rate": round(len(clicks) / len(sent), 6) if len(sent) else None,
                "external_invites_sent": int(len(ext_sent)),
                "external_invite_share": round(len(ext_sent) / len(sent), 6) if len(sent) else None,
                "external_click_rate": round(len(ext_clicks) / len(ext_sent), 6) if len(ext_sent) else None,
                "new_user_signups": int(len(signups)),
                "registration_rate_per_external_invite": round(len(signups) / len(ext_sent), 6) if len(ext_sent) else None,
                "registration_rate_given_external_click": round(len(signups) / len(ext_clicks), 6)
                if len(ext_clicks)
                else None,
                "K_click_per_seed_user": round(len(clicks) / n_seed, 4),
                "K_new_per_seed_user": round(len(signups) / n_seed, 4),
            }
        )

        # Referral depth from time-ordered invite edges.  An edge is kept only
        # when the sender had already shared and the invitee had not yet shared
        # at the invite time.  This removes reciprocal-invite cycles and yields
        # a usable sharing-chain depth distribution.
        first_share = (
            ev.loc[ev["event_type"].eq("share_click")]
            .groupby("user_id")["event_time"]
            .min()
        )
        ordered_inv = internal_inv.copy()
        ordered_inv["sender_first_share"] = ordered_inv["sender_id"].map(first_share)
        ordered_inv["invitee_first_share"] = ordered_inv["invitee_id"].map(first_share)
        ordered_inv = ordered_inv.loc[
            ordered_inv["sender_first_share"].notna()
            & ordered_inv["sender_first_share"].le(ordered_inv["event_time"])
            & (
                ordered_inv["invitee_first_share"].isna()
                | ordered_inv["invitee_first_share"].gt(ordered_inv["event_time"])
            )
        ]
        first = ordered_inv.loc[:, ["sender_id", "invitee_id"]].drop_duplicates()
        graph = nx.DiGraph()
        graph.add_nodes_from(users["user_id"].tolist())
        for sender, invitee in first.itertuples(index=False):
            graph.add_edge(int(sender), int(invitee))
        invited = set(first["invitee_id"].astype(int).tolist())
        roots = [int(u) for u in users["user_id"].tolist() if int(u) not in invited]
        depth: dict[int, int] = {}
        if roots:
            dq = deque(roots)
            for root in roots:
                depth[root] = 0
            while dq:
                u = dq.popleft()
                for v in graph.successors(u):
                    if v not in depth:
                        depth[v] = depth[u] + 1
                        dq.append(v)
        depths_reached = [int(depth[u]) for u in users["user_id"].tolist() if int(u) in depth]
        dist = Counter(depths_reached)
        design_summary["referral_depth"] = {
            "definition": "time-ordered invite edge (sender shared before invite; invitee had not shared); BFS from roots",
            "roots": len(roots),
            "edges_used": int(len(ordered_inv)),
            "seeds_reached": len(depths_reached),
            "seeds_not_reached": int(n_seed - len(depths_reached)),
            "max_depth": int(max(depths_reached)) if depths_reached else 0,
            "depth_distribution": {str(k): int(v) for k, v in sorted(dist.items())},
        }

        # Evidence for direction of contamination bias: control exposed vs
        # unexposed in the user-level world.
        if design == "user":
            sf = build_seed_frame(data, design)
            c = sf.loc[sf["treatment"].eq(0)]
            exposed = c.loc[c["exposure"].eq(1), "order_conversion"]
            unexposed = c.loc[c["exposure"].eq(0), "order_conversion"]
            res = two_proportion_test(
                pd.concat([exposed, unexposed]).to_numpy(),
                pd.concat(
                    [
                        pd.Series(np.ones(len(exposed), dtype=int)),
                        pd.Series(np.zeros(len(unexposed), dtype=int)),
                    ],
                    ignore_index=True,
                ).to_numpy(),
            )
            design_summary["control_spillover_evidence"] = {
                "control_exposed_order_rate": round(float(exposed.mean()), 6),
                "control_unexposed_order_rate": round(float(unexposed.mean()), 6),
                "difference": round(float(res.effect), 6),
                "ci_low": round(float(res.ci_low), 6),
                "ci_high": round(float(res.ci_high), 6),
                "p_value": float(res.p_value),
            }

    return summary


def write_network_outputs(
    data: dict[str, pd.DataFrame] | None = None,
    report_dir: Path | None = None,
) -> dict[str, Any]:
    data = data or load_tables()
    report_dir = report_dir or C.REPORT_DIR
    report_dir.mkdir(parents=True, exist_ok=True)
    summary = compute_network_interference(data)
    (report_dir / "network_interference.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rows = []
    for design, vals in summary["designs"].items():
        row = {"design": design}
        for k, v in vals.items():
            if isinstance(v, (str, int, float, bool)) or v is None:
                row[k] = v
        rows.append(row)
    pd.DataFrame(rows).to_csv(report_dir / "network_summary.csv", index=False)
    return summary


if __name__ == "__main__":
    print(json.dumps(write_network_outputs(), ensure_ascii=False, indent=2))
