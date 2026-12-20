"""Build a self-contained, HR-friendly visual dashboard.

The dashboard is a static HTML file with embedded matplotlib charts.  It is
deliberately dependant only on the generated report files, so it can be opened
locally or served by GitHub Pages without a backend.
"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from string import Template
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

from . import config as C


NAVY = "#06111f"
PANEL = "#0b1a2e"
TEXT = "#dbe7f3"
MUTED = "#8fa6c0"
GRID = "#1b2f45"
CYAN = "#4cc9f0"
BLUE = "#5b7aa6"
GREEN = "#2ecc71"
ORANGE = "#f39c12"
RED = "#e74c3c"
PURPLE = "#b388ff"


def _configure_fonts() -> None:
    font_path = Path(r"C:\Windows\Fonts\msyh.ttc")
    if font_path.exists():
        prop = font_manager.FontProperties(fname=str(font_path))
        plt.rcParams["font.family"] = prop.get_name()
    else:
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial"]
    plt.rcParams["axes.unicode_minus"] = False


def _style_axes(ax: Any) -> None:
    ax.set_facecolor("none")
    ax.tick_params(colors=MUTED, labelsize=9)
    for spine in ax.spines.values():
        spine.set_color("#24415f")
    ax.grid(color=GRID, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)


def _fig_to_base64(fig: Any) -> str:
    buf = io.BytesIO()
    fig.savefig(
        buf,
        format="png",
        dpi=170,
        transparent=True,
        bbox_inches="tight",
        pad_inches=0.02,
    )
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _chart_primary(metrics: pd.DataFrame) -> str:
    m = metrics.loc[metrics["metric"].eq("order_conversion")].set_index("design")
    labels = ["user-level", "cluster-level"]
    control = [float(m.loc["user", "control_value"]) * 100, float(m.loc["cluster", "control_value"]) * 100]
    treat = [float(m.loc["user", "treatment_value"]) * 100, float(m.loc["cluster", "treatment_value"]) * 100]
    x = np.arange(2)
    fig, ax = plt.subplots(figsize=(6.4, 3.1))
    fig.patch.set_alpha(0)
    _style_axes(ax)
    width = 0.32
    b1 = ax.bar(x - width / 2, control, width, color=BLUE, label="control")
    b2 = ax.bar(x + width / 2, treat, width, color=CYAN, label="treatment")
    for bars in (b1, b2):
        for bar in bars:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.35,
                f"{bar.get_height():.1f}%",
                ha="center",
                va="bottom",
                color=TEXT,
                fontsize=8,
            )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, color=TEXT, fontsize=10)
    ax.set_ylim(0, 25)
    ax.set_ylabel("订单转化率 (%)", color=MUTED, fontsize=9)
    ax.legend(loc="upper left", frameon=False, labelcolor=TEXT, fontsize=8, ncol=2)
    return _fig_to_base64(fig)


def _chart_spillover(direct: pd.DataFrame) -> str:
    row = direct.loc[direct["outcome"].eq("order_conversion")].iloc[0]
    values = [
        float(row["direct"]) * 100,
        float(row["spillover"]) * 100,
        float(row["total_direct_plus_spillover"]) * 100,
        float(row["cluster_itt"]) * 100,
    ]
    labels = ["直接效应", "暴露映射溢出", "直接+溢出", "cluster ITT"]
    colors = [BLUE, ORANGE, GREEN, PURPLE]
    fig, ax = plt.subplots(figsize=(6.4, 3.1))
    fig.patch.set_alpha(0)
    _style_axes(ax)
    bars = ax.bar(labels, values, color=colors, width=0.58)
    for bar, v in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            v + 0.15,
            f"{v:+.2f}pp",
            ha="center",
            va="bottom",
            color=TEXT,
            fontsize=9,
        )
    ax.set_ylim(0, 5.0)
    ax.set_ylabel("订单转化率效应 (pp)", color=MUTED, fontsize=9)
    ax.tick_params(axis="x", colors=TEXT, labelsize=8.5)
    ax.text(
        0.99,
        0.92,
        "设计差异 1.67pp\n嵌入真值 1.71pp",
        transform=ax.transAxes,
        ha="right",
        va="top",
        color=MUTED,
        fontsize=8,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#0e233a", edgecolor="#24415f", alpha=0.8),
    )
    return _fig_to_base64(fig)


def _chart_contamination(network: dict[str, Any]) -> str:
    u = network["designs"]["user"]
    vals = [
        float(u["cross_group_edge_ratio"]) * 100,
        float(u["structural_contamination_rate"]) * 100,
        float(u["actual_touch_rate"]) * 100,
    ]
    labels = ["跨组社交边", "对照结构污染", "对照实际触达"]
    fig, ax = plt.subplots(figsize=(6.4, 3.1))
    fig.patch.set_alpha(0)
    _style_axes(ax)
    bars = ax.barh(labels, vals, color=[PURPLE, ORANGE, CYAN], height=0.55)
    for bar, v in zip(bars, vals):
        ax.text(v + 1.3, bar.get_y() + bar.get_height() / 2, f"{v:.2f}%", va="center", color=TEXT, fontsize=9)
    ax.set_xlim(0, 100)
    ax.set_xlabel("用户级随机下的比例 (%)", color=MUTED, fontsize=9)
    ax.tick_params(axis="y", colors=TEXT, labelsize=10)
    ax.text(
        0.98,
        0.08,
        "cluster-level: 0%",
        transform=ax.transAxes,
        ha="right",
        color=GREEN,
        fontsize=9,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#0e233a", edgecolor="#24415f", alpha=0.8),
    )
    return _fig_to_base64(fig)


def _chart_daily(daily: pd.DataFrame, thresholds: dict[str, Any]) -> str:
    spec = next(m for m in thresholds["metrics"] if m["metric"] == "group_formation_rate")
    mean = float(spec["baseline_mean"]) * 100
    critical = float(spec["critical_threshold"]) * 100
    warning = float(spec["warning_threshold"]) * 100
    d = daily.copy()
    d["date"] = pd.to_datetime(d["date"])
    fig, ax = plt.subplots(figsize=(12.6, 2.9))
    fig.patch.set_alpha(0)
    _style_axes(ax)
    ax.plot(d["date"], d["group_formation_rate"] * 100, color=CYAN, linewidth=1.4, label="成团率")
    ax.axhline(mean, color=MUTED, linestyle="--", linewidth=0.9, label=f"基线均值 {mean:.2f}%")
    ax.axhline(warning, color=ORANGE, linestyle=":", linewidth=0.9, label=f"warning {warning:.2f}%")
    ax.axhline(critical, color=RED, linestyle=":", linewidth=0.9, label=f"critical {critical:.2f}%")
    ax.axvspan(
        pd.Timestamp(C.OPS_INCIDENT_START),
        pd.Timestamp(C.OPS_INCIDENT_END),
        color=RED,
        alpha=0.18,
        label="事故窗口",
    )
    promo = d.loc[d["is_promo"].astype(int).eq(1)]
    ax.scatter(promo["date"], promo["group_formation_rate"] * 100, color=ORANGE, s=22, marker="^", zorder=4, label="大促")
    ax.set_ylim(68.5, 78.0)
    ax.set_ylabel("成团率 (%)", color=MUTED, fontsize=9)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m"))
    ax.tick_params(axis="x", colors=MUTED, labelsize=9)
    ax.legend(loc="lower left", frameon=False, labelcolor=TEXT, fontsize=7, ncol=5, bbox_to_anchor=(0, 1.0))
    ax.text(
        0.99,
        0.90,
        "21 条切片报警 / 全部命中事故窗口",
        transform=ax.transAxes,
        ha="right",
        va="top",
        color=ORANGE,
        fontsize=8.5,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#0e233a", edgecolor="#24415f", alpha=0.85),
    )
    return _fig_to_base64(fig)


def _chart_attribution(contrib: pd.DataFrame) -> str:
    d = contrib.copy()
    d["abs"] = d["total_contribution_pp"].abs()
    d = d.sort_values("abs", ascending=False).head(8).sort_values("total_contribution_pp")
    labels = [f"{r.dimension}:{r.segment}" for r in d.itertuples()]
    values = d["total_contribution_pp"].to_numpy()
    colors = [GREEN if v >= 0 else RED for v in values]
    fig, ax = plt.subplots(figsize=(6.4, 3.1))
    fig.patch.set_alpha(0)
    _style_axes(ax)
    bars = ax.barh(labels, values, color=colors, height=0.58)
    for bar, v in zip(bars, values):
        ax.text(v - 0.06 if v < 0 else v + 0.03, bar.get_y() + bar.get_height() / 2, f"{v:+.2f}", va="center", color=TEXT, fontsize=7)
    ax.set_xlabel("对整体成团率变化的贡献 (pp)", color=MUTED, fontsize=9)
    ax.tick_params(axis="y", colors=TEXT, labelsize=8)
    ax.set_xlim(min(-1.9, min(values) - 0.3), max(0.5, max(values) + 0.4))
    return _fig_to_base64(fig)


def _chart_repurchase(repurchase: pd.DataFrame) -> str:
    d = repurchase.loc[repurchase["dimension"].eq("category")].copy()
    d = d.sort_values("effect")
    labels = d["segment"].tolist()
    effects = d["effect"].to_numpy() * 100
    low = (d["effect"] - d["ci_low"]).to_numpy() * 100
    high = (d["ci_high"] - d["effect"]).to_numpy() * 100
    colors = [GREEN if v >= 0 else RED for v in effects]
    fig, ax = plt.subplots(figsize=(6.4, 3.1))
    fig.patch.set_alpha(0)
    _style_axes(ax)
    bars = ax.barh(labels, effects, color=colors, height=0.55)
    ax.errorbar(effects, labels, xerr=[low, high], fmt="none", ecolor=TEXT, elinewidth=0.9, capsize=2)
    for bar, v in zip(bars, effects):
        ax.text(v + 0.25, bar.get_y() + bar.get_height() / 2, f"{v:+.2f}pp", va="center", color=TEXT, fontsize=7.5)
    ax.axvline(0, color=MUTED, linewidth=0.7)
    ax.set_xlabel("复购率提升 (pp)", color=MUTED, fontsize=9)
    ax.tick_params(axis="y", colors=TEXT, labelsize=8.5)
    return _fig_to_base64(fig)


def _chart_cost(increments: pd.DataFrame) -> str:
    d = increments.loc[increments["design"].eq("cluster")].set_index("metric")
    total = float(d.loc["total_subsidy", "total_effect_experiment"])
    seed = float(d.loc["seed_subsidy", "total_effect_experiment"])
    fixed = float(d.loc["fixed_incentive_cost", "total_effect_experiment"])
    new_user = total - seed - fixed
    vals = [seed / 10000, fixed / 10000, new_user / 10000]
    labels = ["种子订单补贴", "固定激励", "新客首单补贴"]
    colors = [BLUE, ORANGE, CYAN]
    fig, ax = plt.subplots(figsize=(6.4, 3.1))
    fig.patch.set_alpha(0)
    _style_axes(ax)
    bars = ax.bar(labels, vals, color=colors, width=0.55)
    for bar, v in zip(bars, vals):
        ax.text(bar.get_x() + bar.get_width() / 2, v + 0.08, f"{v:.2f}万", ha="center", va="bottom", color=TEXT, fontsize=9)
    ax.set_ylim(0, max(vals) * 1.25)
    ax.set_ylabel("实验人群总增量 (万元)", color=MUTED, fontsize=9)
    ax.tick_params(axis="x", colors=TEXT, labelsize=8.5)
    ax.text(
        0.98,
        0.90,
        f"全成本 {total/10000:.2f} 万元",
        transform=ax.transAxes,
        ha="right",
        va="top",
        color=ORANGE,
        fontsize=9,
    )
    return _fig_to_base64(fig)


def _kpi_card(label: str, value: str, sub: str, tone: str = "good") -> str:
    return (
        f'<div class="kpi {tone}">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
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
        f'A/A FPR {aa["false_positive_rate"]*100:.1f}%',
        "15 hash-verified files",
        f'{len(alerts)} alerts / {alert_summary.get("segment_alert_days", 0)} days',
    ]
    return "".join(f'<span class="badge">{b}</span>' for b in badges)


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_dashboard(
    report_dir: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Build the self-contained HTML dashboard and return its path."""
    report_dir = report_dir or C.REPORT_DIR
    output_path = output_path or (C.PROJECT_ROOT / "docs" / "index.html")
    _configure_fonts()

    metrics = pd.read_csv(report_dir / "ab_metrics.csv")
    direct = pd.read_csv(report_dir / "direct_spillover.csv")
    increments = pd.read_csv(report_dir / "increments.csv")
    attribution = pd.read_csv(report_dir / "attribution_contribution.csv")
    repurchase = pd.read_csv(report_dir / "repurchase_segment_effects.csv")
    daily = pd.read_csv(report_dir / "threshold_daily.csv")
    alerts = pd.read_csv(report_dir / "alert_events.csv")
    network = _load_json(report_dir / "network_interference.json")
    thresholds = _load_json(report_dir / "thresholds.json")
    decision = _load_json(report_dir / "decision.json")
    quality = _load_json(report_dir / "data_quality.json")
    aa = _load_json(report_dir / "aa_test.json")
    alert_summary = _load_json(report_dir / "alert_summary.json")

    charts = {
        "primary": _chart_primary(metrics),
        "spillover": _chart_spillover(direct),
        "contamination": _chart_contamination(network),
        "daily": _chart_daily(daily, thresholds),
        "attribution": _chart_attribution(attribution),
        "repurchase": _chart_repurchase(repurchase),
        "cost": _chart_cost(increments),
    }
    qr_path = C.PROJECT_ROOT / "assets" / "github-repo-qr.png"
    qr = base64.b64encode(qr_path.read_bytes()).decode("ascii") if qr_path.exists() else ""

    kpis = [
        _kpi_card("USER-LEVEL LIFT", "+1.50pp", "95% CI 0.63–2.37pp", "good"),
        _kpi_card("CLUSTER-LEVEL LIFT", "+3.17pp", "95% CI 1.99–4.35pp", "good"),
        _kpi_card("FULL-COST ROI", "2.56", "95% CI 1.88–3.16", "good"),
        _kpi_card("INCREMENTAL GMV", "+10.02 万", "+1,842 orders · +728 new users", "good"),
        _kpi_card("REFUND RATE Δ", "+1.28pp", "cluster · guardrail FAIL", "bad"),
        _kpi_card("FULL-COST SUBSIDY Δ", "+1.22 元", "per seed user · cap 0.80", "bad"),
        _kpi_card("CONTROL CONTAMINATION", "84.40%", "structural exposure · user-level", "warn"),
        _kpi_card("DESIGN DIFFERENCE", "1.67pp", "embedded truth 1.71pp", "good"),
    ]
    kpi_html = "".join(kpis)
    rule_html = _rule_rows(decision)
    badge_html = _quality_badges(quality, aa, alerts, alert_summary)
    recommendation = decision.get("recommendation", "")

    template = Template(
        """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDD 社交裂变网络干扰 AB 实验 · 可视化大屏</title>
<style>
  :root {
    --bg: #06111f;
    --panel: #0b1a2e;
    --line: #17324d;
    --text: #dbe7f3;
    --muted: #8fa6c0;
    --cyan: #4cc9f0;
    --green: #2ecc71;
    --orange: #f39c12;
    --red: #e74c3c;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); }
  body {
    min-height: 100vh;
    color: var(--text);
    font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
    background:
      radial-gradient(circle at 15% 0%, rgba(31, 94, 151, 0.35), transparent 36%),
      radial-gradient(circle at 92% 8%, rgba(45, 212, 191, 0.10), transparent 30%),
      linear-gradient(160deg, #071423 0%, #040b14 70%);
  }
  .screen {
    width: 100%;
    max-width: 1920px;
    min-height: 100vh;
    margin: 0 auto;
    padding: 20px 32px 12px;
    display: flex;
    flex-direction: column;
  }
  .topbar { display: flex; justify-content: space-between; gap: 24px; align-items: flex-start; margin-bottom: 8px; }
  .eyebrow { color: var(--cyan); font-size: 11px; letter-spacing: 2.4px; margin-bottom: 4px; }
  h1 { margin: 0; font-size: 30px; letter-spacing: 1.5px; font-weight: 700; }
  .subtitle { color: var(--muted); font-size: 13px; margin-top: 8px; letter-spacing: 0.5px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; max-width: 560px; }
  .chip { font-size: 11px; color: #a9c2d9; background: rgba(11, 26, 46, .8); border: 1px solid var(--line); border-radius: 20px; padding: 5px 10px; white-space: nowrap; }
  .chip.green { color: var(--green); border-color: rgba(46, 204, 113, .35); }
  .chip.orange { color: var(--orange); border-color: rgba(243, 156, 18, .35); }
  .kpis { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }
  .kpi { background: linear-gradient(180deg, rgba(14, 35, 58, .96), rgba(8, 23, 41, .96)); border: 1px solid var(--line); border-radius: 13px; padding: 10px 12px 9px; min-height: 78px; box-shadow: 0 0 22px rgba(0,0,0,.25); }
  .kpi-label { color: var(--muted); font-size: 10px; letter-spacing: 1.2px; }
  .kpi-value { font-size: 23px; font-weight: 700; margin-top: 3px; color: #f5fbff; }
  .kpi-sub { color: var(--muted); font-size: 10px; margin-top: 3px; line-height: 1.35; }
  .kpi.good .kpi-value { color: var(--cyan); }
  .kpi.bad .kpi-value { color: var(--red); }
  .kpi.warn .kpi-value { color: var(--orange); }
  .grid { display: grid; gap: 10px; }
  .row1, .row3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .row2 { grid-template-columns: 2fr 1fr; }
  .panel { background: linear-gradient(180deg, rgba(11, 27, 48, .94), rgba(7, 20, 36, .94)); border: 1px solid var(--line); border-radius: 13px; padding: 10px 12px 6px; height: 230px; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
  .row2 .panel { height: 270px; }
  .panel-head { display: flex; align-items: center; gap: 8px; margin-bottom: 2px; }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 9px var(--cyan); }
  .panel h2 { margin: 0; font-size: 14px; font-weight: 600; letter-spacing: .4px; }
  .panel .tag { margin-left: auto; color: #87a0b8; font-size: 10px; border: 1px solid #24415f; border-radius: 20px; padding: 2px 7px; }
  .chart { flex: 1; min-height: 0; max-height: 190px; display: flex; align-items: center; justify-content: center; }
  .row2 .chart { max-height: 232px; }
  .chart img { max-width: 100%; max-height: 100%; object-fit: contain; }
  .rules { display: flex; flex-direction: column; gap: 7px; padding-top: 3px; }
  .rule { display: flex; justify-content: space-between; gap: 10px; color: #c7d7e7; font-size: 12px; border-bottom: 1px dashed #17324d; padding-bottom: 6px; }
  .rule .pass { color: var(--green); font-weight: 700; font-size: 11px; }
  .rule .fail { color: var(--red); font-weight: 700; font-size: 11px; }
  .recommendation { margin-top: 9px; padding: 8px 10px; border-radius: 9px; background: rgba(243, 156, 18, .11); border: 1px solid rgba(243, 156, 18, .35); color: #ffd166; font-size: 11px; line-height: 1.45; }
  .badges { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
  .badge { color: #9fb3c8; font-size: 9.5px; border: 1px solid #24415f; border-radius: 20px; padding: 3px 6px; white-space: nowrap; }
  .footer { display: flex; justify-content: space-between; gap: 20px; align-items: center; color: #6f879f; font-size: 9.5px; margin-top: 8px; }
  .footer strong { color: #9fb3c8; font-weight: 500; }
  .qr { display: flex; align-items: center; gap: 8px; }
  .qr img { width: 40px; height: 40px; border-radius: 4px; background: #fff; padding: 2px; }
  .qr span { line-height: 1.4; text-align: right; }
  @media (max-width: 1450px) {
    .kpis { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .row1, .row3 { grid-template-columns: 1fr; }
    .row2 { grid-template-columns: 1fr; }
    .panel { min-height: 300px; }
  }
  @media (max-width: 760px) {
    .screen { padding: 16px; }
    .topbar { flex-direction: column; }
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
    <div class="chips">
      <span class="chip green">PUBLIC REPO</span>
      <span class="chip">32,000 SEED USERS</span>
      <span class="chip">400 COMMUNITIES</span>
      <span class="chip">13 TESTS</span>
      <span class="chip">16 SQL</span>
      <span class="chip orange">DECISION: 灰度上线</span>
    </div>
  </header>

  <section class="kpis">$kpi_html</section>

  <main class="grid">
    <section class="grid row1">
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>主结果：订单转化率</h2><span class="tag">ITT</span></div>
        <div class="chart"><img alt="主结果" src="data:image/png;base64,$primary"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>直接效应 vs 溢出效应</h2><span class="tag">EXPOSURE MAPPING</span></div>
        <div class="chart"><img alt="溢出效应" src="data:image/png;base64,$spillover"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>SUTVA 违背量化</h2><span class="tag">USER-LEVEL</span></div>
        <div class="chart"><img alt="SUTVA" src="data:image/png;base64,$contamination"></div>
      </article>
    </section>

    <section class="grid row2" style="margin-top:13px">
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>180 天成团率：基线、阈值与事故窗口</h2><span class="tag">THRESHOLD / ALERT</span></div>
        <div class="chart"><img alt="成团率日趋势" src="data:image/png;base64,$daily"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>异动贡献：谁拉低了成团率</h2><span class="tag">ATTRIBUTION</span></div>
        <div class="chart"><img alt="异动贡献" src="data:image/png;base64,$attribution"></div>
      </article>
    </section>

    <section class="grid row3" style="margin-top:13px">
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>复购品类增量</h2><span class="tag">REPURCHASE</span></div>
        <div class="chart"><img alt="复购" src="data:image/png;base64,$repurchase"></div>
      </article>
      <article class="panel">
        <div class="panel-head"><span class="dot"></span><h2>全成本补贴构成</h2><span class="tag">FULL-COST</span></div>
        <div class="chart"><img alt="全成本" src="data:image/png;base64,$cost"></div>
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
</body>
</html>
"""
    )
    html = template.substitute(
        kpi_html=kpi_html,
        primary=charts["primary"],
        spillover=charts["spillover"],
        contamination=charts["contamination"],
        daily=charts["daily"],
        attribution=charts["attribution"],
        repurchase=charts["repurchase"],
        cost=charts["cost"],
        rule_html=rule_html,
        recommendation=recommendation,
        badge_html=badge_html,
        qr=qr,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path


if __name__ == "__main__":
    print(build_dashboard())
