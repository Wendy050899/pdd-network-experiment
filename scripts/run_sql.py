#!/usr/bin/env python
"""Execute one or all SQL files against the local DuckDB database."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdd_experiment import config as C  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*", help="SQL files; default = all sql/*.sql")
    parser.add_argument("--db", default=str(C.DATA_DIR / "pdd_experiment.duckdb"))
    parser.add_argument("--out", default=str(C.REPORT_DIR / "sql"))
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"database not found: {db_path}; run scripts/build_db.py first", file=sys.stderr)
        return 2
    con = duckdb.connect(str(db_path), read_only=True)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = [Path(f) for f in args.files] if args.files else sorted(C.SQL_DIR.glob("*.sql"))
    results = []
    for f in files:
        if not f.is_absolute():
            f = (C.PROJECT_ROOT / f).resolve()
        sql = f.read_text(encoding="utf-8")
        started = time.time()
        try:
            df = con.execute(sql).df()
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL {f.name}: {exc}", file=sys.stderr)
            return 1
        out_path = out_dir / f"{f.stem}.csv"
        df.to_csv(out_path, index=False)
        elapsed = round(time.time() - started, 2)
        results.append(
            {
                "file": f.name,
                "rows": int(len(df)),
                "columns": list(df.columns),
                "elapsed_seconds": elapsed,
                "output": str(out_path),
            }
        )
        print(f"OK   {f.name:40s} rows={len(df):7,d}  cols={len(df.columns):2d}  {elapsed:6.2f}s")
        if len(df):
            print(df.head(3).to_string(index=False))
        print("-" * 100)
    con.close()
    (out_dir / "_execution_log.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
