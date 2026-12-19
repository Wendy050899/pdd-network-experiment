#!/usr/bin/env python
"""Print a concise, 3-minute walkthrough of the completed analysis."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from pdd_experiment import config as C  # noqa: E402


def j(name: str):
    return json.loads((C.REPORT_DIR / name).read_text(encoding="utf-8"))


def pct(x, digits=2):
    return f"{x * 100:.{digits}f}%"


def pp(x, digits=2):
    return f"{x * 100:+.{digits}f}pp"


def main() -> int:
    summary = json.loads((C.DATA_DIR / "simulation_summary.json").read_text(encoding="utf-8"))
    print("=" * 78)
    print("PDD social-fission network interference AB experiment: 3-minute demo")
    print("=" * 78)
    print("\n[1] DATA")
    print(
        f"seed users={summary['n_seed_users']:,} total users={summary['n_total_users']:,} "
        f"clusters={summary['n_clusters']} edges={summary['n_edges']:,} "
        f"events={summary['n_events']:,} orders={summary['n_orders']:,}"
    )
    print("reproducibility: two runs produced byte-identical CSVs (scripts/verify_reproducibility.py)")

    net = j("network_interference.json")["designs"]
    print("\n[2] SUTVA / SUTVA VIOLATION")
    for d in ["user", "cluster"]:
        x = net[d]
        print(
            f"{d:7s}: cross-group social edges={x['cross_group_edge_ratio']:.2%} "
            f"({x['cross_group_social_edges']:,}/{x['total_social_edges']:,}); "
            f"control structural contamination={x['structural_contamination_rate']:.2%}; "
            f"control actual touch={x['actual_touch_rate']:.2%}; "
            f"cross-group invites={x['cross_group_invite_ratio']:.2%}"
        )
    print(
        "control exposed vs unexposed order rate: "
        f"{pct(net['user']['control_spillover_evidence']['control_exposed_order_rate'])} vs "
        f"{pct(net['user']['control_spillover_evidence']['control_unexposed_order_rate'])}, "
        f"diff={pp(net['user']['control_spillover_evidence']['difference'])}, "
        f"p={net['user']['control_spillover_evidence']['p_value']:.4g}"
    )
    print(
        "viral: invites/seed user={:.3f}, invite click={:.2%}, K_click={:.3f}, K_new={:.3f}; "
        "share chain max depth user/cluster={}/{}".format(
            net["user"]["invites_per_seed_user"],
            net["user"]["invite_click_rate"],
            net["user"]["K_click_per_seed_user"],
            net["user"]["K_new_per_seed_user"],
            net["user"]["referral_depth"]["max_depth"],
            net["cluster"]["referral_depth"]["max_depth"],
        )
    )

    metrics = pd.read_csv(C.REPORT_DIR / "ab_metrics.csv")
    print("\n[3] USER-LEVEL vs CLUSTER-RANDOMISED PRIMARY RESULTS")
    for design in ["user", "cluster"]:
        row = metrics.loc[
            metrics["design"].eq(design) & metrics["metric"].eq("order_conversion")
        ].iloc[0]
        print(
            f"{design:7s}: order conversion {pct(row['control_value'])} -> "
            f"{pct(row['treatment_value'])}, {pp(row['effect'])}, "
            f"95%CI [{pp(row['ci_low'])}, {pp(row['ci_high'])}], p={row['p_raw']:.4g}"
        )
    print(
        "share lift: user={} , cluster={}; GMV/user lift: user={:.2f}, cluster={:.2f}".format(
            pp(metrics.loc[metrics['design'].eq('user') & metrics['metric'].eq('share_rate')].iloc[0]['effect']),
            pp(metrics.loc[metrics['design'].eq('cluster') & metrics['metric'].eq('share_rate')].iloc[0]['effect']),
            metrics.loc[metrics['design'].eq('user') & metrics['metric'].eq('gmv_per_user')].iloc[0]['effect'],
            metrics.loc[metrics['design'].eq('cluster') & metrics['metric'].eq('gmv_per_user')].iloc[0]['effect'],
        )
    )

    direct = pd.read_csv(C.REPORT_DIR / "direct_spillover.csv").set_index("outcome")
    print("\n[4] DIRECT EFFECT vs SPILLOVER (user-level exposure mapping)")
    row = direct.loc["order_conversion"]
    print(
        f"direct={pp(row['direct'])}, exposure-mapping spillover={pp(row['spillover'])}; "
        f"control exposed-unexposed={pp(row['control_exposed_minus_unexposed'])}; "
        f"cluster ITT-user ITT={pp(row['design_based_spillover'])}; "
        f"interaction p={row['interaction_p']:.3f}"
    )
    print("positive spillover => user-level control is contaminated => user ITT understates launch total")

    inc = pd.read_csv(C.REPORT_DIR / "increments.csv")
    print("\n[5] TRUE INCREMENT AND DECISION (cluster design)")
    for metric in [
        "total_orders",
        "total_gmv",
        "total_subsidy",
        "new_user_signups",
        "new_user_first_orders",
        "total_refund_rate",
    ]:
        row = inc.loc[inc["design"].eq("cluster") & inc["metric"].eq(metric)].iloc[0]
        if metric == "total_refund_rate":
            print(
                f"{metric:24s}: {pct(row['control_per_seed_user'])} -> "
                f"{pct(row['treatment_per_seed_user'])}, {pp(row['effect_per_seed_user'])} "
                f"CI [{pp(row['ci_low_per_seed_user'])}, {pp(row['ci_high_per_seed_user'])}]"
            )
        else:
            print(
                f"{metric:24s}: effect={row['effect_per_seed_user']:.4f}/seed user, "
                f"total={row['total_effect_experiment']:.0f}, "
                f"CI [{row['total_ci_low_experiment']:.0f}, {row['total_ci_high_experiment']:.0f}]"
            )
    roi = j("increments_roi.json")["cluster"]
    decision = j("decision.json")
    print(
        f"incremental ROI={roi['incremental_roi']:.2f}, "
        f"95%CI [{roi['roi_ci_low']:.2f}, {roi['roi_ci_high']:.2f}]"
    )
    print("decision:", decision["recommendation"])
    print("rules:", decision["rules"])

    attribution = j("attribution_summary.json")
    print("\n[6] ANOMALY ATTRIBUTION (late-August 生鲜 incident)")
    print(
        f"overall group-formation rate {pct(attribution['overall']['baseline_daily_mean'])} -> "
        f"{pct(attribution['overall']['incident_daily_mean'])}, "
        f"{pp(attribution['overall']['change_pp']/100)}, Welch p={attribution['overall']['welch_p']:.4f}"
    )
    for row in attribution["top_negative_contributors"][:5]:
        print(
            f"  {row['dimension']:10s} {row['segment']:10s} "
            f"contribution={row['total_contribution_pp']:+.3f}pp "
            f"(rate effect={row['rate_effect_pp']:+.3f}pp)"
        )
    seg = next(v for v in attribution["validation"] if v["analysis"] == "affected_all" and v["period"] == "incident")
    base = next(v for v in attribution["validation"] if v["analysis"] == "affected_all" and v["period"] == "baseline")
    print(
        f"affected slice paid_ads/生鲜/tier3-4: formation {pct(base['group_formation_rate'])} -> "
        f"{pct(seg['group_formation_rate'])}; groups_created/day stable; "
        f"subsidy/paid order {base['subsidy_per_paid_order']:.2f} -> {seg['subsidy_per_paid_order']:.2f}"
    )

    thresholds = j("thresholds.json")
    print("\n[7] THRESHOLDS AND REPURCHASE")
    core = next(x for x in thresholds["metrics"] if x["metric"] == "group_formation_rate")
    print(
        f"core group formation: baseline={pct(core['baseline_mean'])}, "
        f"warning={pct(core['warning_threshold'])}, critical={pct(core['critical_threshold'])}; "
        f"promo mean={pct(thresholds['promo_vs_normal'][1]['avg_formation'])}, "
        f"promo days below critical={thresholds['promo_days_below_critical']}"
    )
    print(
        f"small-sample: {thresholds['small_sample']['cells_avg_daily_groups_lt_30']} of "
        f"{thresholds['small_sample']['n_cells']} cells <30 groups/day; "
        f"expected 3σ false alerts/day={thresholds['small_sample']['expected_false_alerts_per_day_under_3sigma_null']}"
    )
    seg = thresholds["segment_example"]
    print(
        f"segment alert paid_ads/生鲜/tier3-4: critical={pct(seg['critical_lower_3sigma'])}, "
        f"incident mean={pct(seg['incident_mean'])}, breach days={seg['incident_breach_days']}/{seg['incident_days']}"
    )
    rep = pd.read_csv(C.REPORT_DIR / "repurchase_segment_effects.csv")
    cat = rep.loc[rep["dimension"].eq("category")].sort_values("effect", ascending=False)
    print("repurchase lift by first category (cluster):")
    for row in cat.itertuples():
        print(f"  {row.segment}: {row.effect*100:+.2f}pp, CI [{row.ci_low*100:+.2f}, {row.ci_high*100:+.2f}]pp")
    val = j("repurchase_summary.json")["subsidy_proxy_validation"]["table"]
    print(
        "latent affinity validation: likely_subsidy_dependent={:.3f} vs likely_natural={:.3f}".format(
            next(v["mean_affinity"] for v in val if v["proxy_segment"] == "likely_subsidy_dependent"),
            next(v["mean_affinity"] for v in val if v["proxy_segment"] == "likely_natural"),
        )
    )
    print("\nSQL evidence: reports/sql/02_network_interference.csv, 03_ab_primary_metrics.csv, "
          "08_attribution_contribution.csv, 09_attribution_validation.csv, 11_threshold_baseline.csv")
    print("Detailed docs: METRICS.md, EXPERIMENT_DESIGN.md, NETWORK_INTERFERENCE.md, AB_RESULT.md, "
          "ATTRIBUTION_SOP.md, THRESHOLD.md, REPURCHASE_ANALYSIS.md, DATA_QUALITY.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
