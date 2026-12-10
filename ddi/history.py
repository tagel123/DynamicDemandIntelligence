"""History preparation: district crosswalk and censoring correction (plan §6.4).

Recorded sales are capped by what was in stock. A district-season is
*censored* when a stock-out was reported or sales reached `threshold` of the
quantity supplied. For censored rows the recorded sale is a lower bound; the
corrected value is the larger of the recorded sale and the district's
history-based expectation (its mean share of zone sales in uncensored seasons
times that season's zone total).
"""
from __future__ import annotations

import pandas as pd

KEY = ["season", "district_code", "product_code"]


def apply_crosswalk(history: pd.DataFrame, crosswalk: pd.DataFrame | None) -> pd.DataFrame:
    """Map historical district codes onto current codes.

    A crosswalk row (season, old_code, district_code, share) maps an old code in a
    given season to a current code. A split district has several rows whose shares
    sum to 1; quantities are divided by share. Codes without a crosswalk row are kept.
    """
    if crosswalk is None or crosswalk.empty:
        return history.copy()
    cw = crosswalk.rename(columns={"district_code": "new_code"}).copy()
    cw["share"] = cw["share"].fillna(1.0) if "share" in cw else 1.0
    merged = history.merge(cw, how="left", left_on=["season", "district_code"], right_on=["season", "old_code"])
    mapped = merged["new_code"].notna()
    merged.loc[mapped, "district_code"] = merged.loc[mapped, "new_code"]
    merged["share"] = merged["share"].fillna(1.0)
    qty_cols = [c for c in ("plan_qty", "actual_qty", "supplied_qty") if c in merged]
    for c in qty_cols:
        merged[c] = merged[c] * merged["share"]
    agg = {c: "sum" for c in qty_cols}
    if "stockout_reported" in merged:
        merged["stockout_reported"] = merged["stockout_reported"].astype("boolean").fillna(False).astype(bool)
        agg["stockout_reported"] = "max"
    return merged.groupby(KEY, as_index=False).agg(agg)


def flag_censored(history: pd.DataFrame, threshold: float = 0.95) -> pd.Series:
    censored = pd.Series(False, index=history.index)
    if "stockout_reported" in history:
        censored |= history["stockout_reported"].astype("boolean").fillna(False).astype(bool)
    if "supplied_qty" in history:
        sup = history["supplied_qty"]
        censored |= sup.notna() & (sup > 0) & (history["actual_qty"] >= threshold * sup)
    return censored


def correct_censoring(history: pd.DataFrame, districts: pd.DataFrame, threshold: float = 0.95) -> pd.DataFrame:
    """Add `censored` and `corrected_qty` columns."""
    h = history.merge(districts[["district_code", "zone"]], on="district_code", how="left")
    h["censored"] = flag_censored(h, threshold).values
    zone_tot = h.groupby(["season", "zone", "product_code"])["actual_qty"].transform("sum")
    h["zone_share"] = h["actual_qty"] / zone_tot.where(zone_tot > 0)
    clean = h[~h["censored"]]
    mean_share = clean.groupby(["district_code", "product_code"])["zone_share"].mean().rename("mean_share")
    h = h.merge(mean_share, on=["district_code", "product_code"], how="left")
    expected = h["mean_share"] * zone_tot.values
    h["corrected_qty"] = h["actual_qty"]
    use = h["censored"] & expected.notna()
    h.loc[use, "corrected_qty"] = pd.concat([h.loc[use, "actual_qty"], expected[use]], axis=1).max(axis=1)
    return h.drop(columns=["zone_share", "mean_share"])
