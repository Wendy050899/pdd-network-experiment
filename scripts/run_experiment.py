#!/usr/bin/env python
"""Run AB metrics, exposure mapping, increments and launch decision."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.data import load_tables  # noqa: E402
from pdd_experiment.experiment import run_experiment_analysis  # noqa: E402


def main() -> int:
    result = run_experiment_analysis(load_tables())
    print("=== primary cluster result ===")
    primary = result["metrics"].loc[
        result["metrics"]["design"].eq("cluster")
        & result["metrics"]["metric"].eq("order_conversion")
    ].iloc[0]
    print(
        f"effect={primary['effect']*100:.2f}pp "
        f"CI=[{primary['ci_low']*100:.2f}, {primary['ci_high']*100:.2f}]pp "
        f"p={primary['p_raw']:.4g}"
    )
    print("=== decision ===")
    print(json.dumps(result["decision"], ensure_ascii=False, indent=2))
    print("=== incremental ROI ===")
    print(json.dumps(result["roi"]["cluster"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
