#!/usr/bin/env python
"""Run network interference / SUTVA diagnostics."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.data import load_tables  # noqa: E402
from pdd_experiment.network import write_network_outputs  # noqa: E402


def main() -> int:
    summary = write_network_outputs(load_tables())
    print(json.dumps(summary["designs"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
