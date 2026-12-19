#!/usr/bin/env python
"""Dependency check used by ``make check-env`` and local troubleshooting."""

from __future__ import annotations

import importlib
import platform
import sys


def main() -> int:
    print("python:", sys.version.replace("\n", " "))
    print("platform:", platform.platform())
    print("executable:", sys.executable)
    missing = []
    for name in ["numpy", "pandas", "scipy", "statsmodels", "networkx", "matplotlib", "duckdb", "pytest"]:
        try:
            module = importlib.import_module(name)
            print(f"{name}: {getattr(module, '__version__', 'installed')}")
        except Exception as exc:  # noqa: BLE001
            missing.append(name)
            print(f"{name}: MISSING ({exc})")
    if missing:
        print("missing:", ", ".join(missing))
        return 1
    print("dependencies: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
