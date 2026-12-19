#!/usr/bin/env python
"""Cross-platform cleanup of generated report artifacts."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

for directory in [REPORTS / "sql", REPORTS / "figures"]:
    shutil.rmtree(directory, ignore_errors=True)

for path in REPORTS.glob("*"):
    if path.is_file():
        path.unlink()

print("cleaned generated report outputs (reports/sql, reports/figures, reports files)")
