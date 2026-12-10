"""Demand capture checks for pre-orders (component C1, plan §6.3, Appendix B).

Records are flagged, never dropped: duplicates, out-of-scope districts,
dates outside the window and implausible quantities all stay in the table with
a `flags` value so the outlet can resolve them.
"""
from __future__ import annotations

import pandas as pd


def review_preorders(
    preorders: pd.DataFrame,
    districts: pd.DataFrame,
    outlets: pd.DataFrame,
    history: pd.DataFrame,
    window_start: str | pd.Timestamp | None = None,
    window_end: str | pd.Timestamp | None = None,
    plausible_share: float = 0.5,
) -> pd.DataFrame:
    """Return pre-orders with `flags` and `status` (ok / flagged / duplicate).

    A quantity is implausible when one record exceeds `plausible_share` of the
    district's largest season of recorded sales for that product.
    """
    p = preorders.copy()
    p["date"] = pd.to_datetime(p["date"])
    flags: dict[int, list[str]] = {i: [] for i in p.index}

    pilot = set(districts.loc[districts["group"] == "pilot", "district_code"])
    for i in p.index[~p["district_code"].isin(pilot)]:
        flags[i].append("out_of_scope_district")

    outlet_district = outlets.set_index("outlet_code")["district_code"]
    od = p["outlet_code"].map(outlet_district)
    for i in p.index[od.isna()]:
        flags[i].append("unknown_outlet")
    for i in p.index[od.notna() & (od != p["district_code"])]:
        flags[i].append("outlet_not_in_district")

    if window_start is not None:
        for i in p.index[p["date"] < pd.Timestamp(window_start)]:
            flags[i].append("before_window")
    if window_end is not None:
        for i in p.index[p["date"] > pd.Timestamp(window_end)]:
            flags[i].append("after_window")

    peak = history.groupby(["district_code", "product_code"])["actual_qty"].max().rename("peak")
    p = p.join(peak, on=["district_code", "product_code"])
    for i in p.index[p["peak"].notna() & (p["qty"] > plausible_share * p["peak"])]:
        flags[i].append("implausible_qty")

    buyer = p["buyer_name"].fillna("") if "buyer_name" in p else ""
    dup_key = pd.DataFrame({"o": p["outlet_code"], "b": buyer, "pr": p["product_code"], "q": p["qty"], "d": p["date"].dt.date})
    dup = dup_key.duplicated(keep="first")

    p["flags"] = [";".join(flags[i]) for i in p.index]
    p["status"] = "ok"
    p.loc[p["flags"] != "", "status"] = "flagged"
    p.loc[dup, "status"] = "duplicate"
    p.loc[dup, "flags"] = (p.loc[dup, "flags"] + ";duplicate").str.lstrip(";")
    return p.drop(columns=["peak"])


def usable(reviewed: pd.DataFrame) -> pd.DataFrame:
    """Records that count toward the demand signal: ok, or flagged only as implausible after review."""
    return reviewed[reviewed["status"] == "ok"]


def coverage(reviewed: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Pre-orders as a share of prior-season recorded sales, by district and product."""
    last = history["season"].max()
    prior = history[history["season"] == last].groupby(["district_code", "product_code"])["actual_qty"].sum()
    got = usable(reviewed).groupby(["district_code", "product_code"])["qty"].sum()
    out = pd.concat([got.rename("preorder_qty"), prior.rename("prior_season_qty")], axis=1).fillna(0.0)
    out["coverage"] = out["preorder_qty"] / out["prior_season_qty"].where(out["prior_season_qty"] > 0)
    return out.reset_index()
