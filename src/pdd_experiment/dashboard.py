"""Build the interactive, self-contained visual dashboard.

The page uses a local copy of ECharts (``docs/assets/echarts.min.js``) so it
works offline and on GitHub Pages without a CDN.  All chart data is embedded
in the HTML as JSON; the charts still have hover tooltips, legend toggles,
entrance animations and a live clock.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from string import Template
from typing import Any

import pandas as pd

from . import config as C


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _kpi_card(
    label: str,
    target: float,
    decimals: int,
    prefix: str,
    suffix: str,
    sub: str,
    tone: str = "good",
) -> str:
    return (
        f'<div class="kpi {tone}">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value" data-target="{target}" data-decimals="{decimals}" '
        f'data-prefix="{prefix}" data-suffix="{suffix}">'
        f"{prefix}{target:.{decimals}f}{suffix}</div>"
        f'<div class="kpi-sub">{sub}</div>'
        f"</div>"
    )


def _rule_rows(decision: dict[str, Any]) -> str:
    rules = [
        ("主指标 95%CI 下限 > 0", "primary_ci_lower_gt_0"),
        ("全成本增量 ROI > 1.5", "incremental_roi_gt_1_5"),
        ("总退款率变化 < 1pp", "refund_rate_delta_lt_1pp"),
        ("全成本补贴变化 < 0.80 元", "fully_loaded_subsidy_cost_per_user_delta_lt_threshold"),
    ]
    out = []
    for label, key in rules:
        ok = bool(decision["rules"].get(key, False))
        cls = "pass" if ok else "fail"
        mark = "PASS" if ok else "FAIL"
        out.append(f'<div class="rule"><span>{label}</span><span class="{cls}">{mark}</span></div>')
    return "".join(out)


def _quality_badges(
    quality: dict[str, Any],
    aa: dict[str, Any],
    alerts: pd.DataFrame,
    alert_summary: dict[str, Any],
) -> str:
    badges = [
        "13 tests",
        "16 SQL",
        f'{len(quality.get("checks", []))} checks',
        "28 reconciliation",
        f'A/A FPR {aa["false_positive_rate"] * 100:.1f}%',
        "15 hash-verified files",
        f'{len(alerts)} alerts / {alert_summary.get("segment_alert_days", 0)} days',
    ]
    return "".join(f'<span class="badge">{b}</span>' for b in badges)


def build_dashboard(
    report_dir: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Read reports, build chart data and write the self-contained dashboard."""
    report_dir = report_dir or C.REPORT_DIR
    output_path = output_path or (C.PROJECT_ROOT / "docs" / "index.html")

    metrics = pd.read_csv(report_dir / "ab_metrics.csv")
    direct = pd.read_csv(report_dir / "direct_spillover.csv")
    increments = pd.read_csv(report_dir / "increments.csv")
    attribution = pd.read_csv(report_dir / "attribution_contribution.csv")
    repurchase = pd.read_csv(report_dir / "repurchase_segment_effects.csv")
    daily = pd.read_csv(report_dir / "threshold_daily.csv", parse_dates=["date"])
    alerts = pd.read_csv(report_dir / "alert_events.csv", parse_dates=["date"])
    network = _load_json(report_dir / "network_interference.json")
    thresholds = _load_json(report_dir / "thresholds.json")
    decision = _load_json(report_dir / "decision.json")
    quality = _load_json(report_dir / "data_quality.json")
    aa = _load_json(report_dir / "aa_test.json")
    alert_summary = _load_json(report_dir / "alert_summary.json")

    primary = metrics.loc[metrics["metric"].eq("order_conversion")].set_index("design")
    primary_data = {
        "user": {
            "control": float(primary.loc["user", "control_value"]) * 100,
            "treatment": float(primary.loc["user", "treatment_value"]) * 100,
            "lift": float(primary.loc["user", "effect"]) * 100,
        },
        "cluster": {
            "control": float(primary.loc["cluster", "control_value"]) * 100,
            "treatment": float(primary.loc["cluster", "treatment_value"]) * 100,
            "lift": float(primary.loc["cluster", "effect"]) * 100,
        },
    }
    primary_tag = f"U +{primary_data['user']['lift']:.2f} · C +{primary_data['cluster']['lift']:.2f}pp"
    direct_row = direct.loc[direct["outcome"].eq("order_conversion")].iloc[0]
    spillover_data = {
        "direct": float(direct_row["direct"]) * 100,
        "spillover": float(direct_row["spillover"]) * 100,
        "total": float(direct_row["total_direct_plus_spillover"]) * 100,
        "cluster_itt": float(direct_row["cluster_itt"]) * 100,
        "design_diff": float(direct_row["design_based_spillover"]) * 100,
    }
    u = network["designs"]["user"]
    contamination_data = {
        "cross_edges": float(u["cross_group_edge_ratio"]) * 100,
        "structural": float(u["structural_contamination_rate"]) * 100,
        "actual_touch": float(u["actual_touch_rate"]) * 100,
    }

    spec = next(m for m in thresholds["metrics"] if m["metric"] == "group_formation_rate")
    promo = daily.loc[daily["is_promo"].astype(int).eq(1)]
    daily_data = {
        "dates": [d.strftime("%Y-%m-%d") for d in daily["date"]],
        "rates": [round(float(v) * 100, 3) for v in daily["group_formation_rate"]],
        "promo": [
            [d.strftime("%Y-%m-%d"), round(float(r) * 100, 3)]
            for d, r in zip(promo["date"], promo["group_formation_rate"])
        ],
        "incident_start": str(C.OPS_INCIDENT_START),
        "incident_end": str(C.OPS_INCIDENT_END),
        "baseline": round(float(spec["baseline_mean"]) * 100, 3),
        "warning": round(float(spec["warning_threshold"]) * 100, 3),
        "critical": round(float(spec["critical_threshold"]) * 100, 3),
    }

    attr = attribution.copy()
    attr["abs"] = attr["total_contribution_pp"].abs()
    attr = attr.sort_values("abs", ascending=False).head(8).sort_values("total_contribution_pp")
    attribution_data = {
        "labels": [f'{r.dimension}:{r.segment}' for r in attr.itertuples()],
        "values": [round(float(v), 3) for v in attr["total_contribution_pp"]],
    }

    rep = repurchase.loc[repurchase["dimension"].eq("category")].sort_values("effect")
    repurchase_data = {
        "labels": rep["segment"].tolist(),
        "effects": [round(float(v) * 100, 3) for v in rep["effect"]],
        "ci_low": [round(float(v) * 100, 3) for v in rep["ci_low"]],
        "ci_high": [round(float(v) * 100, 3) for v in rep["ci_high"]],
    }

    increment_cluster = increments.loc[increments["design"].eq("cluster")].set_index("metric")
    total_subsidy = float(increment_cluster.loc["total_subsidy", "total_effect_experiment"])
    seed_subsidy = float(increment_cluster.loc["seed_subsidy", "total_effect_experiment"])
    fixed_incentive = float(increment_cluster.loc["fixed_incentive_cost", "total_effect_experiment"])
    cost_data = {
        "labels": ["种子订单补贴", "固定激励", "新客首单补贴"],
        "values": [
            round(seed_subsidy / 10000, 2),
            round(fixed_incentive / 10000, 2),
            round((total_subsidy - seed_subsidy - fixed_incentive) / 10000, 2),
        ],
        "total": round(total_subsidy / 10000, 2),
    }
    threshold_html = (
        f'<span><i class="lg base"></i>基线 {daily_data["baseline"]:.2f}%</span>'
        f'<span><i class="lg warn"></i>warning {daily_data["warning"]:.2f}%</span>'
        f'<span><i class="lg crit"></i>critical {daily_data["critical"]:.2f}%</span>'
    )

    kpi_cards = "".join(
        [
            _kpi_card("USER-LEVEL LIFT", 1.50, 2, "+", "pp", "95% CI 0.63–2.37pp", "good"),
            _kpi_card("CLUSTER-LEVEL LIFT", 3.17, 2, "+", "pp", "95% CI 1.99–4.35pp", "good"),
            _kpi_card("FULL-COST ROI", 2.56, 2, "", "", "95% CI 1.88–3.16", "good"),
            _kpi_card("INCREMENTAL GMV", 10.02, 2, "+", " 万", "+1,842 orders · +728 new users", "good"),
            _kpi_card("REFUND RATE Δ", 1.28, 2, "+", "pp", "cluster · guardrail FAIL", "bad"),
            _kpi_card("FULL-COST SUBSIDY Δ", 1.22, 2, "+", " 元", "per seed user · cap 0.80", "bad"),
            _kpi_card("CONTROL CONTAMINATION", 84.40, 2, "", "%", "structural exposure · user-level", "warn"),
            _kpi_card("DESIGN DIFFERENCE", 1.67, 2, "", "pp", "embedded truth 1.71pp", "good"),
        ]
    )

    qr_path = C.PROJECT_ROOT / "assets" / "github-repo-qr.png"
    qr = base64.b64encode(qr_path.read_bytes()).decode("ascii") if qr_path.exists() else ""

    data_payload = {
        "primary": primary_data,
        "spillover": spillover_data,
        "contamination": contamination_data,
        "daily": daily_data,
        "attribution": attribution_data,
        "repurchase": repurchase_data,
        "cost": cost_data,
    }

    template = Template(
        r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDD 社交裂变网络干扰 AB 实验 · 可视化大屏</title>
<style>
  :root {
    --bg: #050d18;
    --panel: rgba(10, 25, 44, .78);
    --line: rgba(58, 101, 140, .38);
    --text: #dbe7f3;
    --muted: #8fa6c0;
    --cyan: #4cc9f0;
    --green: #2ecc71;
    --orange: #f39c12;
    --red: #e74c3c;
    --purple: #b388ff;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); }
  body {
    min-height: 100vh;
    color: var(--text);
    font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
    background:
      radial-gradient(circle at 12% 0%, rgba(31, 94, 151, .32), transparent 34%),
      radial-gradient(circle at 92% 8%, rgba(45, 212, 191, .12), transparent 30%),
      radial-gradient(circle at 50% 110%, rgba(76, 201, 240, .08), transparent 38%),
      linear-gradient(155deg, #071423 0%, #040b14 72%);
    overflow-x: hidden;
  }
  body::before {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    background-image:
      linear-gradient(rgba(76, 201, 240, .035) 1px, transparent 1px),
      linear-gradient(90deg, rgba(76, 201, 240, .035) 1px, transparent 1px);
    background-size: 44px 44px;
    mask-image: radial-gradient(circle at 50% 35%, #000 0%, transparent 78%);
  }
  body::after {
    content: "";
    position: fixed;
    left: 0;
    right: 0;
    top: -40%;
    height: 60%;
    pointer-events: none;
    background: linear-gradient(180deg, transparent, rgba(76, 201, 240, .045), transparent);
    animation: scan 9s linear infinite;
  }
  @keyframes scan {
    0% { transform: translateY(0); }
    100% { transform: translateY(230%); }
  }
  @keyframes rise {
    from { opacity: 0; transform: translateY(14px); }
    to { opacity: 1; transform: translateY(0); }
  }
  @keyframes pulse {
    0%, 100% { opacity: .55; transform: scale(.9); }
    50% { opacity: 1; transform: scale(1.15); }
  }
  .screen {
    position: relative;
    width: 100%;
    max-width: 1920px;
    min-height: 100vh;
    margin: 0 auto;
    padding: 20px 32px 12px;
    display: flex;
    flex-direction: column;
    z-index: 1;
  }
  .topbar { display: flex; justify-content: space-between; gap: 24px; align-items: flex-start; margin-bottom: 8px; animation: rise .7s cubic-bezier(.2,.8,.2,1) both; }
  .eyebrow { color: var(--cyan); font-size: 11px; letter-spacing: 2.6px; margin-bottom: 4px; }
  h1 {
    margin: 0;
    font-size: 31px;
    letter-spacing: 1.5px;
    font-weight: 700;
    background: linear-gradient(90deg, #f5fbff 0%, #b9ecff 55%, #7fe7ff 100%);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
  }
  .subtitle { color: var(--muted); font-size: 12px; margin-top: 7px; letter-spacing: .8px; }
  .right-top { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }
  .clock { color: #b9ecff; font-size: 17px; letter-spacing: 1px; font-variant-numeric: tabular-nums; }
  .clock small { color: var(--muted); font-size: 10px; letter-spacing: 1px; margin-right: 8px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; max-width: 600px; }
  .chip { font-size: 10px; color: #a9c2d9; background: rgba(8, 22, 39, .72); border: 1px solid var(--line); border-radius: 20px; padding: 4px 9px; white-space: nowrap; backdrop-filter: blur(8px); }
  .chip.green { color: var(--green); border-color: rgba(46, 204, 113, .35); }
  .chip.orange { color: var(--orange); border-color: rgba(243, 156, 18, .35); }
  .chip .live { display: inline-block; width: 5px; height: 5px; border-radius: 50%; background: var(--green); margin-right: 5px; animation: pulse 1.8s ease-in-out infinite; vertical-align: middle; }
  .kpis { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; animation: rise .7s .08s cubic-bezier(.2,.8,.2,1) both; }
  .kpi { position: relative; background: linear-gradient(180deg, rgba(14, 35, 58, .88), rgba(7, 21, 37, .92)); border: 1px solid var(--line); border-radius: 12px; padding: 10px 12px 9px; min-height: 76px; overflow: hidden; backdrop-filter: blur(10px); box-shadow: inset 0 1px 0 rgba(255,255,255,.04), 0 8px 26px rgba(0,0,0,.22); transition: transform .25s ease, border-color .25s ease, box-shadow .25s ease; }
  .kpi::before { content: ""; position: absolute; left: 0; top: 0; width: 100%; height: 2px; background: linear-gradient(90deg, transparent, rgba(76, 201, 240, .55), transparent); opacity: .55; }
  .kpi:hover { transform: translateY(-3px); border-color: rgba(76, 201, 240, .48); box-shadow: inset 0 1px 0 rgba(255,255,255,.05), 0 12px 30px rgba(0,0,0,.32), 0 0 22px rgba(76, 201, 240, .08); }
  .kpi-label { color: var(--muted); font-size: 9.5px; letter-spacing: 1.2px; white-space: nowrap; }
  .kpi-value { font-size: 23px; font-weight: 700; margin-top: 3px; color: #f5fbff; letter-spacing: .3px; font-variant-numeric: tabular-nums; }
  .kpi-sub { color: #7f97af; font-size: 9.5px; margin-top: 3px; line-height: 1.35; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .kpi.good .kpi-value { color: var(--cyan); }
  .kpi.bad .kpi-value { color: var(--red); }
  .kpi.warn .kpi-value { color: var(--orange); }
  .grid { display: grid; gap: 10px; }
  .row1, .row3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .row2 { grid-template-columns: 2fr 1fr; }
  .panel {
    position: relative;
    background: linear-gradient(180deg, rgba(11, 27, 48, .84), rgba(6, 19, 34, .9));
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 10px 12px 6px;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    backdrop-filter: blur(10px);
    box-shadow: inset 0 1px 0 rgba(255,255,255,.035), 0 8px 26px rgba(0,0,0,.18);
    transition: border-color .25s ease, box-shadow .25s ease, transform .25s ease;
    animation: rise .65s cubic-bezier(.2,.8,.2,1) both;
  }
  .panel:hover { border-color: rgba(76, 201, 240, .38); box-shadow: inset 0 1px 0 rgba(255,255,255,.045), 0 12px 32px rgba(0,0,0,.25), 0 0 22px rgba(76, 201, 240, .06); }
  .row1 .panel { height: 230px; }
  .row2 .panel { height: 270px; }
  .row3 .panel { height: 230px; }
  .panel-head { display: flex; align-items: center; gap: 8px; margin-bottom: 2px; }
  .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 10px var(--cyan); animation: pulse 2.4s ease-in-out infinite; }
  .panel h2 { margin: 0; font-size: 13px; font-weight: 600; letter-spacing: .4px; }
  .panel .tag { margin-left: auto; color: #87a0b8; font-size: 9.5px; border: 1px solid rgba(36, 65, 95, .9); border-radius: 20px; padding: 2px 7px; white-space: nowrap; }
  .chart { flex: 1; min-height: 0; width: 100%; }
  .row1 .chart { height: 188px; }
  .row2 .chart { height: 228px; }
  .row3 .chart { height: 188px; }
  .rules { display: flex; flex-direction: column; gap: 7px; padding-top: 3px; }
  .rule { display: flex; justify-content: space-between; gap: 10px; color: #c7d7e7; font-size: 12px; border-bottom: 1px dashed rgba(36, 65, 95, .8); padding-bottom: 6px; }
  .rule .pass { color: var(--green); font-weight: 700; font-size: 10.5px; letter-spacing: .5px; }
  .rule .fail { color: var(--red); font-weight: 700; font-size: 10.5px; letter-spacing: .5px; }
  .recommendation { margin-top: 9px; padding: 8px 10px; border-radius: 9px; background: linear-gradient(90deg, rgba(243, 156, 18, .13), rgba(243, 156, 18, .035)); border: 1px solid rgba(243, 156, 18, .35); color: #ffd166; font-size: 11px; line-height: 1.45; box-shadow: inset 0 0 18px rgba(243, 156, 18, .05); }
  .badges { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
  .badge { color: #9fb3c8; font-size: 9.5px; border: 1px solid rgba(36, 65, 95, .9); border-radius: 20px; padding: 3px 6px; white-space: nowrap; background: rgba(8, 22, 39, .5); }
  .footer { display: flex; justify-content: space-between; gap: 20px; align-items: center; color: #6f879f; font-size: 9.5px; margin-top: 8px; }
  .footer strong { color: #9fb3c8; font-weight: 500; }
  .qr { display: flex; align-items: center; gap: 8px; }
  .qr img { width: 40px; height: 40px; border-radius: 5px; background: #fff; padding: 2px; }
  .qr span { line-height: 1.4; text-align: right; }
  .thresholds { display: flex; gap: 14px; align-items: center; margin: 0 0 2px 14px; color: #8fa6c0; font-size: 9px; }
  .thresholds span { display: flex; align-items: center; gap: 4px; white-space: nowrap; }
  .thresholds .lg { display: inline-block; width: 12px; height: 2px; }
  .thresholds .lg.base { background: #8fa6c0; }
  .thresholds .lg.warn { background: #f39c12; }
  .thresholds .lg.crit { background: #e74c3c; }
  @media (max-width: 1450px) {
    .kpis { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .row1, .row3 { grid-template-columns: 1fr; }
    .row2 { grid-template-columns: 1fr; }
    .row1 .panel, .row2 .panel, .row3 .panel { height: 300px; }
    .row1 .chart, .row2 .chart, .row3 .chart { height: 245px; }
  }
  @media (max-width: 760px) {
    .screen { padding: 14px; }
    .topbar { flex-direction: column; }
    .right-top { align-items: flex-start; }
    .chips { justify-content: flex-start; }
    h1 { font-size: 24px; }
    .kpis { grid-template-columns: 1fr 1fr; }
  }
</style>
</head>
<body>
<div class="screen">
  <header class="topbar">
    <div>
      <div class="eyebrow">SOCIAL FISSION · A/B EXPERIMENT · CAUSAL INFERENCE</div>
      <h1>PDD 社交裂变网络干扰 AB 实验</h1>
      <div class="subtitle">USER vs CLUSTER RANDOMIZATION · SPILLOVER · FULL-COST ROI</div>
    </div>
    <div class="right-top">
      <div class="clock"><small>LIVE CLOCK</small><span id="clock">--:--:--</span></div>
      <div class="chips">
        <span class="chip green"><span class="live"></span>PUBLIC · PAGES LIVE</span>
        <span class="chip">32,000 SEED USERS</span>
        <span class="chip">400 COMMUNITIES</span>
        <span class="chip">13 TESTS</span>
        <span class="chip">16 SQL</span>
        <span class="chip orange">DECISION: 灰度上线</span>
      </div>
    </div>
  </header>

  <section class="kpis">$kpi_html</section>

  <main class="grid">
    <section class="grid row1">
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>主结果：订单转化率</h2><span class="tag">$primary_tag</span></div>
        <div class="chart" id="chart-primary"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>直接效应 vs 溢出效应</h2><span class="tag">EXPOSURE MAPPING</span></div>
        <div class="chart" id="chart-spillover"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>SUTVA 违背量化</h2><span class="tag">USER-LEVEL</span></div>
        <div class="chart" id="chart-contamination"></div>
      </article>
    </section>

    <section class="grid row2" style="margin-top:10px">
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>180 天成团率：基线、阈值与事故窗口</h2><span class="tag">THRESHOLD / ALERT</span></div>
        <div class="thresholds">$threshold_html</div>
        <div class="chart" id="chart-daily"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>异动贡献：谁拉低了成团率</h2><span class="tag">ATTRIBUTION</span></div>
        <div class="chart" id="chart-attribution"></div>
      </article>
    </section>

    <section class="grid row3" style="margin-top:10px">
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>复购品类增量</h2><span class="tag">REPURCHASE</span></div>
        <div class="chart" id="chart-repurchase"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>全成本补贴构成</h2><span class="tag">FULL-COST</span></div>
        <div class="chart" id="chart-cost"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>上线规则 & 质量</h2><span class="tag">DECISION</span></div>
        <div class="rules">$rule_html</div>
        <div class="recommendation">$recommendation</div>
        <div class="badges">$badge_html</div>
      </article>
    </section>
  </main>

  <footer class="footer">
    <div><strong>数据快照</strong> 2025-09-01 ~ 2025-09-15 · 模拟数据 · <strong>32,000</strong> 种子用户 / <strong>400</strong> 社区 · 全成本 ROI 与灰度决策口径</div>
    <div class="qr"><span>扫码查看<br>GitHub 项目</span><img alt="项目二维码" src="data:image/png;base64,$qr"></div>
  </footer>
</div>

<script src="assets/echarts.min.js"></script>
<script>
const DATA = $data_json;
const TEXT = '#dbe7f3';
const MUTED = '#8fa6c0';
const LINE = '#24415f';
const CYAN = '#4cc9f0';
const BLUE = '#5b7aa6';
const GREEN = '#2ecc71';
const ORANGE = '#f39c12';
const RED = '#e74c3c';
const PURPLE = '#b388ff';
const charts = [];
const STATIC = new URLSearchParams(window.location.search).has('static');

function tooltipBase() {
  return {
    backgroundColor: 'rgba(7, 18, 32, .96)',
    borderColor: LINE,
    borderWidth: 1,
    textStyle: { color: TEXT, fontSize: 12 },
    extraCssText: 'box-shadow: 0 10px 30px rgba(0,0,0,.45); border-radius: 8px;'
  };
}
function axisLabel() { return { color: MUTED, fontSize: 9 }; }
function splitLine() { return { lineStyle: { color: 'rgba(36,65,95,.55)', type: 'dashed' } }; }
function init(id, option) {
  const el = document.getElementById(id);
  if (!el) return null;
  if (STATIC) option.animation = false;
  const chart = echarts.init(el, null, { renderer: 'canvas' });
  chart.setOption(option);
  charts.push(chart);
  return chart;
}
function gradient(c1, c2) {
  return new echarts.graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: c1 },
    { offset: 1, color: c2 }
  ]);
}

function renderPrimary() {
  const p = DATA.primary;
  init('chart-primary', {
    animationDuration: 1000,
    animationEasing: 'cubicOut',
    tooltip: Object.assign({ trigger: 'axis', axisPointer: { type: 'shadow' } }, tooltipBase()),
    legend: { data: ['control', 'treatment'], top: 0, right: 4, itemWidth: 11, itemHeight: 6, textStyle: { color: MUTED, fontSize: 10 } },
    grid: { left: 38, right: 12, top: 32, bottom: 24 },
    xAxis: { type: 'category', data: ['user-level', 'cluster-level'], axisLabel: { color: '#c7d7e7', fontSize: 10 }, axisLine: { lineStyle: { color: LINE } }, axisTick: { show: false } },
    yAxis: { type: 'value', name: '订单转化率 (%)', nameTextStyle: { color: MUTED, fontSize: 9 }, max: 25, axisLabel: { color: MUTED, fontSize: 9, formatter: '{value}%' }, splitLine: splitLine() },
    series: [
      { name: 'control', type: 'bar', barWidth: 22, data: [p.user.control, p.cluster.control], itemStyle: { color: gradient('#6f8fb8', '#3d5c85'), borderRadius: [4, 4, 0, 0] } },
      { name: 'treatment', type: 'bar', barWidth: 22, data: [p.user.treatment, p.cluster.treatment], itemStyle: { color: gradient('#7fe7ff', '#2b9cc4'), borderRadius: [4, 4, 0, 0] } }
    ]
  });
}

function renderSpillover() {
  const s = DATA.spillover;
  init('chart-spillover', {
    animationDuration: 1000,
    animationEasing: 'cubicOut',
    tooltip: Object.assign({ trigger: 'axis', axisPointer: { type: 'shadow' } }, tooltipBase()),
    grid: { left: 38, right: 12, top: 30, bottom: 26 },
    xAxis: { type: 'category', data: ['直接效应', '暴露映射溢出', '直接+溢出', 'cluster ITT'], axisLabel: { color: '#c7d7e7', fontSize: 9 }, axisLine: { lineStyle: { color: LINE } }, axisTick: { show: false } },
    yAxis: { type: 'value', name: '订单转化率效应 (pp)', nameTextStyle: { color: MUTED, fontSize: 9 }, max: 5, axisLabel: { color: MUTED, fontSize: 9 }, splitLine: splitLine() },
    series: [{
      type: 'bar', barWidth: 28,
      data: [
        { value: s.direct, itemStyle: { color: gradient('#7fb2e5', '#39618f') } },
        { value: s.spillover, itemStyle: { color: gradient('#ffc266', '#c77b12') } },
        { value: s.total, itemStyle: { color: gradient('#6ff0a6', '#1c9b54') } },
        { value: s.cluster_itt, itemStyle: { color: gradient('#c9a6ff', '#7a4fc4') } }
      ],
      itemStyle: { borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: 'top', color: TEXT, fontSize: 9, formatter: function (p) { return '+' + p.value.toFixed(2) + 'pp'; } }
    }]
  });
}

function renderContamination() {
  const c = DATA.contamination;
  init('chart-contamination', {
    animationDuration: 1000,
    animationEasing: 'cubicOut',
    tooltip: Object.assign({ trigger: 'axis', axisPointer: { type: 'shadow' } }, tooltipBase()),
    graphic: [{ type: 'text', right: 10, top: 2, style: { text: 'cluster-level: 0%', fill: GREEN, fontSize: 10 }, z: 10 }],
    grid: { left: 84, right: 34, top: 18, bottom: 26 },
    xAxis: { type: 'value', max: 100, axisLabel: { color: MUTED, fontSize: 9, formatter: '{value}%' }, splitLine: splitLine() },
    yAxis: { type: 'category', data: ['跨组社交边', '对照结构污染', '对照实际触达'], axisLabel: { color: '#c7d7e7', fontSize: 10 }, axisLine: { lineStyle: { color: LINE } }, axisTick: { show: false } },
    series: [{
      type: 'bar', barWidth: 18,
      data: [
        { value: c.cross_edges, itemStyle: { color: gradient('#d8b7ff', '#8f62d6') } },
        { value: c.structural, itemStyle: { color: gradient('#ffca7a', '#c47a10') } },
        { value: c.actual_touch, itemStyle: { color: gradient('#8fe9ff', '#2b9cc4') } }
      ],
      itemStyle: { borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', color: TEXT, fontSize: 9, formatter: function (p) { return p.value.toFixed(2) + '%'; } }
    }]
  });
}

function renderDaily() {
  const d = DATA.daily;
  const lineData = d.dates.map(function (date, i) { return [date, d.rates[i]]; });
  const promo = d.promo.map(function (p) { return [p[0], p[1]]; });
  init('chart-daily', {
    animationDuration: 1200,
    animationEasing: 'cubicOut',
    tooltip: Object.assign({
      trigger: 'axis',
      formatter: function (params) {
        if (!params || !params.length) return '';
        const p = params[0];
        const date = new Date(p.value[0]);
        return '<b>' + date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0') + '-' + String(date.getDate()).padStart(2, '0') + '</b><br/>成团率：' + p.value[1].toFixed(2) + '%';
      }
    }, tooltipBase()),
    legend: { data: ['成团率', '大促'], top: 0, right: 4, itemWidth: 12, itemHeight: 6, textStyle: { color: MUTED, fontSize: 9 } },
    grid: { left: 40, right: 66, top: 30, bottom: 24 },
    xAxis: { type: 'time', axisLabel: { color: MUTED, fontSize: 9, formatter: function (value) { const dt = new Date(value); return String(dt.getMonth() + 1).padStart(2, '0'); } }, axisLine: { lineStyle: { color: LINE } }, axisTick: { show: false }, splitLine: { show: false } },
    yAxis: { type: 'value', name: '成团率 (%)', nameTextStyle: { color: MUTED, fontSize: 9 }, min: 68.5, max: 78, axisLabel: { color: MUTED, fontSize: 9, formatter: '{value}%' }, splitLine: splitLine() },
    series: [
      {
        name: '成团率', type: 'line', data: lineData, showSymbol: false, smooth: false, sampling: 'lttb',
        lineStyle: { color: CYAN, width: 1.8, shadowColor: 'rgba(76,201,240,.4)', shadowBlur: 8 },
        itemStyle: { color: CYAN },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: 'rgba(76,201,240,.22)' }, { offset: 1, color: 'rgba(76,201,240,.01)' }]) },
        markArea: { silent: true, itemStyle: { color: 'rgba(231,76,60,.12)', borderColor: 'rgba(231,76,60,.35)', borderWidth: 1 }, label: { show: true, color: '#ff9b91', fontSize: 9, formatter: '事故窗口' }, data: [[{ xAxis: d.incident_start }, { xAxis: d.incident_end }]] },
        markLine: { symbol: 'none', silent: true, lineStyle: { width: 1, type: 'dashed' }, label: { show: false }, data: [
          { yAxis: d.baseline, name: '基线 ' + d.baseline.toFixed(2) + '%', lineStyle: { color: MUTED } },
          { yAxis: d.warning, name: 'warning ' + d.warning.toFixed(2) + '%', lineStyle: { color: ORANGE, type: 'dotted' } },
          { yAxis: d.critical, name: 'critical ' + d.critical.toFixed(2) + '%', lineStyle: { color: RED, type: 'dotted' } }
        ] }
      },
      { name: '大促', type: 'scatter', data: promo, symbol: 'triangle', symbolSize: 7, itemStyle: { color: ORANGE }, tooltip: { show: false } }
    ]
  });
}

function renderAttribution() {
  const a = DATA.attribution;
  init('chart-attribution', {
    animationDuration: 1000,
    animationEasing: 'cubicOut',
    tooltip: Object.assign({ trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: function (p) { const v = p[0].value; return p[0].name + '<br/>贡献：' + (v >= 0 ? '+' : '') + v.toFixed(2) + 'pp'; } }, tooltipBase()),
    grid: { left: 118, right: 22, top: 12, bottom: 24 },
    xAxis: { type: 'value', axisLabel: { color: MUTED, fontSize: 9 }, splitLine: splitLine() },
    yAxis: { type: 'category', data: a.labels, axisLabel: { color: '#c7d7e7', fontSize: 9 }, axisLine: { lineStyle: { color: LINE } }, axisTick: { show: false } },
    series: [{
      type: 'bar', barWidth: 12,
      data: a.values.map(function (v) { return { value: v, itemStyle: { color: v >= 0 ? gradient('#6ff0a6', '#1c9b54') : gradient('#ff8a7a', '#b93a2e') } }; }),
      itemStyle: { borderRadius: [0, 3, 3, 0] },
      label: { show: true, position: 'right', color: TEXT, fontSize: 8, formatter: function (p) { return (p.value >= 0 ? '+' : '') + p.value.toFixed(2); } }
    }]
  });
}

function renderRepurchase() {
  const r = DATA.repurchase;
  const data = r.effects.map(function (v, i) {
    return { value: v, ci_low: r.ci_low[i], ci_high: r.ci_high[i], itemStyle: { color: v >= 0 ? gradient('#6ff0a6', '#1c9b54') : gradient('#ff8a7a', '#b93a2e') } };
  });
  const ciData = r.labels.map(function (_, i) { return [i, r.ci_low[i], r.ci_high[i]]; });
  init('chart-repurchase', {
    animationDuration: 1000,
    animationEasing: 'cubicOut',
    tooltip: Object.assign({
      trigger: 'item',
      formatter: function (p) {
        if (p.seriesType === 'custom') return '';
        return p.name + '<br/>复购率提升：' + (p.value >= 0 ? '+' : '') + p.value.toFixed(2) + 'pp<br/>95%CI [' + p.data.ci_low.toFixed(2) + ', ' + p.data.ci_high.toFixed(2) + ']';
      }
    }, tooltipBase()),
    grid: { left: 70, right: 26, top: 12, bottom: 24 },
    xAxis: { type: 'value', axisLabel: { color: MUTED, fontSize: 9 }, splitLine: splitLine() },
    yAxis: { type: 'category', data: r.labels, axisLabel: { color: '#c7d7e7', fontSize: 9 }, axisLine: { lineStyle: { color: LINE } }, axisTick: { show: false } },
    series: [
      {
        type: 'bar', barWidth: 12, data: data, z: 2,
        itemStyle: { borderRadius: [0, 3, 3, 0] },
        label: { show: true, position: 'right', color: TEXT, fontSize: 8, formatter: function (p) { return (p.value >= 0 ? '+' : '') + p.value.toFixed(2); } }
      },
      {
        type: 'custom', name: '95%CI', data: ciData, z: 5, tooltip: { show: false },
        renderItem: function (params, api) {
          const idx = api.value(0);
          const low = api.coord([api.value(1), idx]);
          const high = api.coord([api.value(2), idx]);
          const y = low[1];
          return {
            type: 'group',
            children: [
              { type: 'line', shape: { x1: low[0], y1: y, x2: high[0], y2: y }, style: { stroke: 'rgba(219,231,243,.7)', lineWidth: 1 } },
              { type: 'line', shape: { x1: low[0], y1: y - 4, x2: low[0], y2: y + 4 }, style: { stroke: 'rgba(219,231,243,.7)', lineWidth: 1 } },
              { type: 'line', shape: { x1: high[0], y1: y - 4, x2: high[0], y2: y + 4 }, style: { stroke: 'rgba(219,231,243,.7)', lineWidth: 1 } }
            ]
          };
        }
      }
    ]
  });
}

function renderCost() {
  const c = DATA.cost;
  init('chart-cost', {
    animationDuration: 1000,
    animationEasing: 'cubicOut',
    tooltip: Object.assign({ trigger: 'item', formatter: '{b}<br/>{c} 万元（{d}%）' }, tooltipBase()),
    legend: { bottom: 0, left: 'center', itemWidth: 8, itemHeight: 8, textStyle: { color: MUTED, fontSize: 9 } },
    title: { text: c.total.toFixed(2) + ' 万', subtext: '全成本增量', left: 'center', top: '31%', textStyle: { color: '#f5fbff', fontSize: 19, fontWeight: 700 }, subtextStyle: { color: MUTED, fontSize: 9 } },
    series: [{
      type: 'pie', radius: ['52%', '74%'], center: ['50%', '47%'], avoidLabelOverlap: true,
      itemStyle: { borderColor: '#0b1a2e', borderWidth: 3 },
      label: { show: false }, labelLine: { show: false },
      data: [
        { value: c.values[0], name: c.labels[0], itemStyle: { color: gradient('#7fb2e5', '#39618f') } },
        { value: c.values[1], name: c.labels[1], itemStyle: { color: gradient('#ffc266', '#c77b12') } },
        { value: c.values[2], name: c.labels[2], itemStyle: { color: gradient('#8fe9ff', '#2b9cc4') } }
      ]
    }]
  });
}

function animateKPIs() {
  document.querySelectorAll('.kpi-value').forEach(function (el) {
    const target = parseFloat(el.dataset.target || '0');
    const decimals = parseInt(el.dataset.decimals || '2', 10);
    const prefix = el.dataset.prefix || '';
    const suffix = el.dataset.suffix || '';
    if (STATIC) {
      el.textContent = prefix + target.toFixed(decimals) + suffix;
      return;
    }
    const start = performance.now();
    const duration = 1100;
    function frame(now) {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = prefix + (target * eased).toFixed(decimals) + suffix;
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  });
}

function tickClock() {
  const now = new Date();
  document.getElementById('clock').textContent = now.toLocaleTimeString('zh-CN', { hour12: false });
}

window.addEventListener('load', function () {
  renderPrimary();
  renderSpillover();
  renderContamination();
  renderDaily();
  renderAttribution();
  renderRepurchase();
  renderCost();
  animateKPIs();
  tickClock();
  setInterval(tickClock, 1000);
  window.addEventListener('resize', function () { charts.forEach(function (c) { c.resize(); }); });
});
</script>
</body>
</html>
"""
    )
    html = template.substitute(
        kpi_html=kpi_cards,
        primary_tag=primary_tag,
        data_json=json.dumps(data_payload, ensure_ascii=False),
        rule_html=_rule_rows(decision),
        recommendation=decision.get("recommendation", ""),
        badge_html=_quality_badges(quality, aa, alerts, alert_summary),
        threshold_html=threshold_html,
        qr=qr,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path


if __name__ == "__main__":
    print(build_dashboard())
