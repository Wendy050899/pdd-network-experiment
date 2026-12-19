#!/usr/bin/env python
"""Run the operational alert engine and print its summary."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.alert_engine import run_alert_engine  # noqa: E402


def main() -> int:
    result = run_alert_engine()
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
