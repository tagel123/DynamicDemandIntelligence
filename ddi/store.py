"""Pilot data store (plan §6.2).

One SQL database holds every table. Production uses PostgreSQL; tests and the
demo use SQLite. Set DDI_DATABASE_URL, e.g.
postgresql+psycopg://ddi:secret@db:5432/ddi
"""
from __future__ import annotations

import os

import pandas as pd
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

DEFAULT_URL = "sqlite:///ddi.db"


class Store:
    def __init__(self, url: str | None = None):
        self.url = url or os.environ.get("DDI_DATABASE_URL", DEFAULT_URL)
        self.engine: Engine = create_engine(self.url, future=True)

    # tables ------------------------------------------------------------
    def has(self, table: str) -> bool:
        return inspect(self.engine).has_table(table)

    def read(self, table: str) -> pd.DataFrame:
        if not self.has(table):
            raise KeyError(f"table '{table}' not loaded")
        df = pd.read_sql_table(table, self.engine)
        for c in df.columns:
            if c in ("date", "issue_by", "deliver_by"):
                df[c] = pd.to_datetime(df[c])
        return df

    def read_or_empty(self, table: str, columns: list[str] | None = None) -> pd.DataFrame:
        return self.read(table) if self.has(table) else pd.DataFrame(columns=columns or [])

    def write(self, df: pd.DataFrame, table: str, mode: str = "replace") -> int:
        out = df.copy()
        for c in out.columns:  # nullable pandas dtypes -> plain objects for portability
            if str(out[c].dtype) in ("string", "boolean", "Int64"):
                out[c] = out[c].astype(object).where(out[c].notna(), None)
        out.to_sql(table, self.engine, if_exists=mode, index=False)
        return len(out)

    def execute(self, sql: str, **params) -> None:
        with self.engine.begin() as conn:
            conn.execute(text(sql), params)
