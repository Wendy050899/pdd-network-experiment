#!/usr/bin/env python
"""Re-run the simulation and compare data-file hashes with the previous run.

This is intentionally not part of ``make all`` because a full simulation still
takes tens of seconds.  It proves that the same code + seed produce byte-identical
CSV files, which is the strongest reproducibility check for this project.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment import config as C  # noqa: E402
from pdd_experiment.simulation import generate_all  # noqa: E402


FILES = [
    "users.csv",
    "social_edges.csv",
    "events.csv",
    "orders.csv",
    "experiment_assignment.csv",
    "user_exposure.csv",
    "clusters.csv",
    "ops_group_daily.csv",
    "ops_incidents.csv",
    "pre_period_user_summary.csv",
    "incentive_ledger.csv",
    "simulation_summary.json",
    "truth/latent_users.csv",
    "truth/true_effects.json",
    "truth/simulation_assumptions.json",
]


def hashes() -> dict[str, str]:
    out = {}
    for name in FILES:
        p = C.DATA_DIR / name
        out[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def main() -> int:
    before = hashes()
    print("reference hashes collected; re-generating data (this takes a few minutes)...")
    generate_all()
    after = hashes()
    diff = {name: (before[name], after[name]) for name in FILES if before[name] != after[name]}
    if diff:
        print("REPRODUCIBILITY FAILED")
        print(json.dumps(diff, ensure_ascii=False, indent=2))
        return 1
    print("REPRODUCIBILITY PASS: all generated files are byte-identical")
    print(json.dumps({"files": len(FILES), "hashes": after}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
