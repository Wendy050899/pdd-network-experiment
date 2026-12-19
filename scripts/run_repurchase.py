#!/usr/bin/env python
"""Run repurchase, category and subsidy-dependence analysis."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.data import load_tables  # noqa: E402
from pdd_experiment.repurchase import run_repurchase_analysis  # noqa: E402


def main() -> int:
    result = run_repurchase_analysis(load_tables())
    print(result["intervals"].to_string(index=False))
    print(result["effects"].loc[result["effects"]["dimension"].eq("category")].to_string(index=False))
    print(json.dumps(result["validation"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
