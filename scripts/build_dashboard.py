#!/usr/bin/env python
"""Build the static HTML visual dashboard."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment.dashboard import build_dashboard  # noqa: E402


def main() -> int:
    output = build_dashboard()
    print(f"dashboard written: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
