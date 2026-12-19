#!/usr/bin/env python
"""Generate all simulated data tables and print a reproducibility summary."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.simulation import generate_all  # noqa: E402


def main() -> int:
    started = time.time()
    summary = generate_all()
    summary["elapsed_seconds"] = round(time.time() - started, 2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
