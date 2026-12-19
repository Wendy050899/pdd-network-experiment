#!/usr/bin/env python
"""Run threshold calibration."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.data import load_tables  # noqa: E402
from pdd_experiment.thresholds import run_threshold_analysis  # noqa: E402


def main() -> int:
    result = run_threshold_analysis(load_tables())
    print(result["metrics_table"][["metric", "type", "baseline_mean", "warning_threshold", "critical_threshold"]].to_string(index=False))
    print("small-sample expected false alerts/day:", result["config"]["small_sample"]["expected_false_alerts_per_day_under_3sigma_null"])
    print("segment incident breach days:", result["config"]["segment_example"]["incident_breach_days"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
