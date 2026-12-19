#!/usr/bin/env python
"""Small cross-platform fallback for environments without GNU make.

It intentionally mirrors the Makefile targets so the project can be executed
even on a Windows sandbox where GNU make is not installed.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TARGETS = {
    "data": [["scripts/generate_data.py"], ["scripts/build_db.py"]],
    "sql": [["scripts/run_sql.py"]],
    "network": [["scripts/run_network.py"]],
    "experiment": [["scripts/run_experiment.py"]],
    "attribution": [["scripts/run_attribution.py"]],
    "thresholds": [["scripts/run_thresholds.py"]],
    "repurchase": [["scripts/run_repurchase.py"]],
    "quality": [["scripts/run_quality.py"]],
    "analyze": [["scripts/run_all.py"]],
    "test": [["-m", "pytest", "-q"]],
    "demo": [["scripts/run_demo.py"]],
}

ALIASES = {
    "all": ["data", "sql", "analyze", "test", "demo"],
    "analysis": ["analyze"],
    "repro": ["data", "sql", "analyze", "test"],
}


def run_target(name: str) -> int:
    if name in ALIASES:
        for child in ALIASES[name]:
            rc = run_target(child)
            if rc != 0:
                return rc
        return 0
    if name not in TARGETS:
        print(f"unknown target: {name}")
        return 2
    for command in TARGETS[name]:
        full = [sys.executable, *command]
        print(f"[runner] {name}: {' '.join(full)}")
        rc = subprocess.run(full, cwd=ROOT).returncode
        if rc != 0:
            print(f"[runner] target '{name}' failed with exit code {rc}")
            return rc
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("targets", nargs="*", default=["all"])
    args = parser.parse_args()
    targets = args.targets or ["all"]
    for target in targets:
        rc = run_target(target)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
