"""Seed the DDI store with the synthetic demo season (runs at container start).

Idempotent: skips if a completed run is already present (evaluation.json is the
last artifact run_demo writes). On ephemeral hosts (Render free plan) the disk
is empty on every restart, so this re-seeds deterministically.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from ddi.demo import run_demo

DATA_DIR = Path(os.environ.get("DDI_DATA_DIR", "/tmp/ddi-data"))


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if (DATA_DIR / "evaluation.json").exists():
        print("store already seeded; skipping demo run")
        return 0
    summary = run_demo(DATA_DIR)
    (DATA_DIR / "summary.txt").write_text(summary)
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
