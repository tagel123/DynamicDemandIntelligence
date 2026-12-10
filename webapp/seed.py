"""Seed the DDI store with the synthetic demo season and farmer cohort (container start).

Idempotent: skips the demo if a completed run is already present (evaluation.json
is the last artifact run_demo writes) and skips the farmer cohort if the registry
has rows. On ephemeral hosts (Render free plan, ZCode Sites) the disk is empty on
every restart, so this re-seeds deterministically.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from ddi.demo import run_demo
from webapp import farmers

DATA_DIR = Path(os.environ.get("DDI_DATA_DIR", "/tmp/ddi-data"))


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if (DATA_DIR / "evaluation.json").exists():
        print("store already seeded; skipping demo run")
    else:
        summary = run_demo(DATA_DIR)
        (DATA_DIR / "summary.txt").write_text(summary)
        print(summary)
    added = farmers.seed_synthetic()
    rows = farmers.count_rows()
    print(f"farmer registry: {added} synthetic rows added, {rows} total")
    (DATA_DIR / "farmer_demand.csv").write_text(farmers.to_csv(farmers.list_farmers()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
