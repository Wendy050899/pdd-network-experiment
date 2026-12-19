#!/usr/bin/env python
"""Run data-quality and reconciliation checks."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.quality import run_data_quality  # noqa: E402


def main() -> int:
    result = run_data_quality()
    print(json.dumps({"all_checks_pass": result["all_checks_pass"], "reconciliation_passed": result["reconciliation_passed"], "srm": result["srm"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
