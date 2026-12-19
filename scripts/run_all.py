#!/usr/bin/env python
"""Run all analysis modules in dependency order."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.attribution import run_attribution_analysis  # noqa: E402
from pdd_experiment.alert_engine import run_alert_engine  # noqa: E402
from pdd_experiment.data import load_tables  # noqa: E402
from pdd_experiment.experiment import run_experiment_analysis  # noqa: E402
from pdd_experiment.network import write_network_outputs  # noqa: E402
from pdd_experiment.quality import run_data_quality  # noqa: E402
from pdd_experiment.repurchase import run_repurchase_analysis  # noqa: E402
from pdd_experiment.thresholds import run_threshold_analysis  # noqa: E402


def main() -> int:
    data = load_tables()
    print("1/7 network interference")
    write_network_outputs(data)
    print("2/7 experiment")
    run_experiment_analysis(data)
    print("3/7 attribution")
    run_attribution_analysis(data)
    print("4/7 thresholds")
    run_threshold_analysis(data)
    print("5/7 repurchase")
    run_repurchase_analysis(data)
    print("6/7 alerts")
    run_alert_engine(data)
    print("7/7 data quality")
    result = run_data_quality(data)
    print("checks pass:", result["all_checks_pass"], "reconciliation pass:", result["reconciliation_passed"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
