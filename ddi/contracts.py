"""Interface contracts (plan §6.6).

Every table that enters the DDI store is described here: its columns, types and
which are required. `validate` splits an incoming frame into accepted rows and
quarantined rows with a reason, so nothing is dropped silently.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class Col:
    name: str
    kind: str  # "str", "int", "float", "bool", "date"
    required: bool = True
    min_value: float | None = None


@dataclass(frozen=True)
class Contract:
    table: str
    columns: tuple[Col, ...]
    key: tuple[str, ...] = field(default_factory=tuple)

    @property
    def names(self) -> list[str]:
        return [c.name for c in self.columns]


CONTRACTS: dict[str, Contract] = {
    c.table: c
    for c in [
        Contract("districts", (
            Col("district_code", "str"), Col("name", "str"), Col("zone", "str"), Col("region", "str"),
            Col("group", "str"), Col("matched_to", "str", required=False),
        ), key=("district_code",)),
        Contract("crosswalk", (
            Col("season", "int"), Col("old_code", "str"), Col("district_code", "str"),
            Col("share", "float", required=False, min_value=0),
        )),
        Contract("outlets", (
            Col("outlet_code", "str"), Col("outlet_type", "str"), Col("district_code", "str"),
            Col("group", "str"), Col("capacity_qtl", "float", required=False, min_value=0),
            Col("sales_share", "float", required=False, min_value=0),
            Col("lead_time_days", "int", required=False, min_value=0),
        ), key=("outlet_code",)),
        Contract("products", (
            Col("product_code", "str"), Col("name", "str"), Col("primary", "bool"),
        ), key=("product_code",)),
        Contract("sales_history", (
            Col("season", "int"), Col("district_code", "str"), Col("product_code", "str"),
            Col("plan_qty", "float", min_value=0), Col("actual_qty", "float", min_value=0),
            Col("supplied_qty", "float", required=False, min_value=0),
            Col("stockout_reported", "bool", required=False),
        ), key=("season", "district_code", "product_code")),
        Contract("assessment", (
            Col("season", "int"), Col("district_code", "str"), Col("product_code", "str"),
            Col("assessed_qty", "float", min_value=0),
        ), key=("season", "district_code", "product_code")),
        Contract("preorders", (
            Col("record_id", "str"), Col("date", "date"), Col("district_code", "str"),
            Col("outlet_code", "str"), Col("buyer_type", "str"), Col("buyer_name", "str", required=False),
            Col("product_code", "str"), Col("qty", "float", min_value=0),
            Col("intended_week", "int", required=False), Col("channel", "str"),
            Col("captured_by", "str"), Col("contact_phone", "str", required=False),
            Col("consent", "bool", required=False),
        ), key=("record_id",)),
        Contract("opening_stock", (
            Col("outlet_code", "str"), Col("product_code", "str"),
            Col("on_hand_qty", "float", min_value=0), Col("in_transit_qty", "float", required=False, min_value=0),
        ), key=("outlet_code", "product_code")),
        Contract("regional_stock", (
            Col("product_code", "str"), Col("available_qty", "float", min_value=0),
        ), key=("product_code",)),
        Contract("stock_observations", (
            Col("date", "date"), Col("outlet_code", "str"), Col("product_code", "str"),
            Col("on_hand_qty", "float", min_value=0), Col("sales_qty", "float", min_value=0),
            Col("stockout", "bool"), Col("source", "str"),
        ), key=("date", "outlet_code", "product_code")),
        Contract("survey", (
            Col("week", "int"), Col("outlet_code", "str"), Col("product_code", "str"),
            Col("stock_band", "str"), Col("days_out", "int", min_value=0),
            Col("reported_by", "str", required=False),
        ), key=("week", "outlet_code", "product_code")),
        Contract("season_end", (
            Col("season", "int"), Col("outlet_code", "str"), Col("product_code", "str"),
            Col("closing_qty", "float", min_value=0), Col("season_sales_qty", "float", min_value=0),
        ), key=("season", "outlet_code", "product_code")),
    ]
}

_MISSING = {"", "nan", "NaN", "None", "NaT", "<NA>", "null", "NULL"}  # case-sensitive: "none" is a valid stock band
_BOOL_TRUE = {"true", "1", "yes", "y", "t"}
_BOOL_FALSE = {"false", "0", "no", "n", "f", ""}


def _coerce(series: pd.Series, kind: str) -> tuple[pd.Series, pd.Series]:
    """Return (coerced values, mask of values that failed to coerce)."""
    s = series.copy()
    missing = s.isna() | s.astype(str).str.strip().isin(_MISSING)
    if kind == "str":
        out = s.astype("string").str.strip().mask(missing)
        bad = pd.Series(False, index=s.index)
    elif kind in ("int", "float"):
        out = pd.to_numeric(s, errors="coerce")
        bad = out.isna() & ~missing
        if kind == "int":
            bad |= out.notna() & (out != out.round())
            out = out.where(~bad).astype("Int64")
    elif kind == "bool":
        txt = s.astype(str).str.strip().str.lower()
        out = pd.Series(pd.NA, index=s.index, dtype="boolean")
        out[txt.isin(_BOOL_TRUE)] = True
        out[txt.isin(_BOOL_FALSE) & ~missing] = False
        bad = out.isna() & ~missing
    elif kind == "date":
        out = pd.to_datetime(s, errors="coerce")
        bad = out.isna() & ~missing
    else:  # pragma: no cover
        raise ValueError(kind)
    return out, bad


def validate(df: pd.DataFrame, table: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate `df` against the contract for `table`.

    Returns (accepted, rejects). Rejects carry a `reject_reason` column.
    Missing required columns reject the whole load.
    """
    contract = CONTRACTS[table]
    missing_cols = [c.name for c in contract.columns if c.required and c.name not in df.columns]
    if missing_cols:
        rej = df.copy()
        rej["reject_reason"] = "missing columns: " + ", ".join(missing_cols)
        return df.iloc[0:0].copy(), rej

    work = df.copy()
    reasons = pd.Series("", index=work.index, dtype=object)

    def add(mask: pd.Series, why: str) -> None:
        reasons[mask] = reasons[mask].where(reasons[mask] == "", reasons[mask] + "; ") + why

    for col in contract.columns:
        if col.name not in work.columns:
            work[col.name] = pd.NA
            continue
        values, bad = _coerce(work[col.name], col.kind)
        work[col.name] = values
        add(bad, f"{col.name}: not a valid {col.kind}")
        if col.required:
            add(values.isna() & ~bad, f"{col.name}: required")
        if col.min_value is not None and col.kind in ("int", "float"):
            add(values.notna() & (values < col.min_value), f"{col.name}: below {col.min_value}")

    if contract.key:
        clean = reasons == ""
        dup = pd.Series(False, index=work.index)
        dup[clean] = work.loc[clean].duplicated(list(contract.key), keep="first")
        add(dup, "duplicate key " + "/".join(contract.key))

    ok = reasons == ""
    accepted = work.loc[ok, contract.names].reset_index(drop=True)
    rejects = df.loc[~ok].copy()
    rejects["reject_reason"] = reasons[~ok]
    return accepted, rejects.reset_index(drop=True)
