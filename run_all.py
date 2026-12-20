#!/usr/bin/env python
"""One-click, make-free entry point for the whole project.

Usage:
    python run_all.py                 # full pipeline, including data generation
    python run_all.py --skip-data     # reuse existing CSVs, rebuild DB and reports

All commands are executed through the current Python interpreter and use paths
relative to this project root, so the same entry works on Windows and POSIX.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run_step(name: str, cmd: list[str]) -> int:
    print(f"\n[run_all] {name}: {' '.join(cmd)}", flush=True)
    started = time.perf_counter()
    proc = subprocess.run(cmd, cwd=ROOT)
    elapsed = time.perf_counter() - started
    print(f"[run_all] {name}: exit={proc.returncode}, elapsed={elapsed:.1f}s", flush=True)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="One-click pipeline for pdd-network-experiment")
    parser.add_argument(
        "--skip-data",
        action="store_true",
        help="reuse existing data/*.csv instead of regenerating the simulation",
    )
    args = parser.parse_args()

    steps: list[tuple[str, list[str]]] = []
    if not args.skip_data:
        steps.append(("generate data", [sys.executable, "scripts/generate_data.py"]))
    steps.extend(
        [
            ("build DuckDB", [sys.executable, "scripts/build_db.py"]),
            ("run SQL", [sys.executable, "scripts/run_sql.py"]),
            ("run analysis", [sys.executable, "scripts/run_all.py"]),
            ("build dashboard", [sys.executable, "scripts/build_dashboard.py"]),
            ("run tests", [sys.executable, "-m", "pytest", "-q"]),
            ("run demo", [sys.executable, "scripts/run_demo.py"]),
        ]
    )

    total_started = time.perf_counter()
    results: list[tuple[str, int]] = []
    total_steps = len(steps)
    for index, (name, cmd) in enumerate(steps, start=1):
        rc = run_step(f"{index}/{total_steps} {name}", cmd)
        results.append((name, rc))
        if rc != 0:
            print(f"\n[run_all] STOP: step failed: {name}", flush=True)
            break
    elapsed = time.perf_counter() - total_started
    print("\n[run_all] summary:", flush=True)
    for name, rc in results:
        print(f"  {name}: exit={rc}", flush=True)
    print(f"  total_elapsed={elapsed:.1f}s", flush=True)
    return 0 if results and all(rc == 0 for _, rc in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
