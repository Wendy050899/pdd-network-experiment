#!/usr/bin/env python
"""Load generated CSV files into a local DuckDB database."""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment import config as C  # noqa: E402


TABLES = [
    "users",
    "social_edges",
    "events",
    "orders",
    "experiment_assignment",
    "user_exposure",
    "clusters",
    "ops_group_daily",
    "ops_incidents",
    "pre_period_user_summary",
    "incentive_ledger",
]


def main() -> int:
    db_path = C.DATA_DIR / "pdd_experiment.duckdb"
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    for table in TABLES:
        csv_path = (C.DATA_DIR / f"{table}.csv").as_posix()
        con.execute(
            f"CREATE OR REPLACE TABLE {table} AS "
            f"SELECT * FROM read_csv_auto('{csv_path}', header=true, sample_size=-1)"
        )
        n = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table:22s} {n:>9,d} rows")
    con.execute(
        "CREATE OR REPLACE VIEW seed_users AS "
        "SELECT * FROM users WHERE experiment_eligible = 1"
    )
    print(f"database: {db_path}")
    print(f"db size : {db_path.stat().st_size / 1024 / 1024:.1f} MB")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
