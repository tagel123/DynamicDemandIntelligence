"""Allocation and transfer planner (component C3, plan §6.5).

Pre-season: outlet targets from signed numbers at a chosen service level,
minus opening stock, rationed to the stock EABC controls for the region, with
issue-by dates from lead times. In season: top-ups and surplus-to-deficit
transfers from weekly sales velocity. Every output is a proposal; EABC
approves and executes.
"""
from __future__ import annotations

import pandas as pd

DP = ["district_code", "product_code"]


def district_targets(numbers: pd.DataFrame, service_level: float) -> pd.DataFrame:
    """target = P50 + service_level x (P80 - P50). service_level 0 = P50, 1 = P80."""
    if not 0 <= service_level <= 1:
        raise ValueError("service_level must be between 0 and 1")
    t = numbers[[*DP, "p50", "p80"]].copy()
    t["target_qty"] = t["p50"] + service_level * (t["p80"] - t["p50"])
    return t


def outlet_shares(outlets: pd.DataFrame) -> pd.DataFrame:
    o = outlets.copy()
    if "sales_share" not in o or o["sales_share"].isna().all():
        o["sales_share"] = 1.0
    o["sales_share"] = o["sales_share"].fillna(o["sales_share"].mean())
    o["share"] = o["sales_share"] / o.groupby("district_code")["sales_share"].transform("sum")
    return o


def plan_allocation(
    numbers: pd.DataFrame,
    outlets: pd.DataFrame,
    opening: pd.DataFrame,
    regional: pd.DataFrame,
    t0: str | pd.Timestamp,
    service_level: float = 0.5,
    positioning_buffer_days: int = 14,
    plan_date: str | pd.Timestamp | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (worksheet, summary).

    worksheet: one row per outlet-product with target, opening, need, allocated
    transfer quantity, issue-by and deliver-by dates and flags.
    summary: per product, total need, available and rationing factor.
    Rationing is proportional to need when need exceeds available stock.
    """
    t = district_targets(numbers, service_level)
    o = outlet_shares(outlets[outlets["district_code"].isin(t["district_code"])])
    ws = o[["outlet_code", "district_code", "share", *[c for c in ("capacity_qtl", "lead_time_days") if c in o]]].merge(
        t, on="district_code")
    ws["target_qty"] = ws["target_qty"] * ws["share"]
    op = opening.copy()
    op["in_transit_qty"] = op.get("in_transit_qty", 0)
    op["in_transit_qty"] = op["in_transit_qty"].fillna(0)
    ws = ws.merge(op[["outlet_code", "product_code", "on_hand_qty", "in_transit_qty"]], on=["outlet_code", "product_code"], how="left")
    ws["flags"] = ""
    missing = ws["on_hand_qty"].isna()
    ws.loc[missing, "flags"] += "missing_opening_stock;"
    ws[["on_hand_qty", "in_transit_qty"]] = ws[["on_hand_qty", "in_transit_qty"]].fillna(0)
    ws["need_qty"] = (ws["target_qty"] - ws["on_hand_qty"] - ws["in_transit_qty"]).clip(lower=0)

    if "capacity_qtl" in ws:
        room = (ws["capacity_qtl"] - ws["on_hand_qty"] - ws["in_transit_qty"]).clip(lower=0)
        over = ws["capacity_qtl"].notna() & (ws["need_qty"] > room)
        ws.loc[over, "flags"] += "capacity_limit;"
        ws.loc[over, "need_qty"] = room[over]

    avail = regional.set_index("product_code")["available_qty"]
    need_tot = ws.groupby("product_code")["need_qty"].sum()
    factor = (avail.reindex(need_tot.index).fillna(0) / need_tot.where(need_tot > 0)).clip(upper=1).fillna(1)
    ws["ration_factor"] = ws["product_code"].map(factor)
    ws["allocated_qty"] = (ws["need_qty"] * ws["ration_factor"]).round(1)
    ws.loc[ws["ration_factor"] < 1, "flags"] += "rationed;"

    t0 = pd.Timestamp(t0)
    ws["deliver_by"] = t0 - pd.Timedelta(days=positioning_buffer_days)
    lead = ws["lead_time_days"].fillna(7) if "lead_time_days" in ws else 7
    ws["issue_by"] = ws["deliver_by"] - pd.to_timedelta(lead, unit="D")
    if plan_date is not None:
        late = (ws["allocated_qty"] > 0) & (ws["issue_by"] < pd.Timestamp(plan_date))
        ws.loc[late, "flags"] += "lead_time_too_short;"
    ws["flags"] = ws["flags"].str.rstrip(";")
    ws["status"] = "proposed"

    summary = pd.DataFrame({"need_qty": need_tot, "available_qty": avail.reindex(need_tot.index).fillna(0),
                            "ration_factor": factor}).reset_index()
    summary["shortfall_qty"] = (summary["need_qty"] - summary["available_qty"]).clip(lower=0)
    cols = ["outlet_code", "district_code", "product_code", "target_qty", "on_hand_qty", "in_transit_qty",
            "need_qty", "ration_factor", "allocated_qty", "issue_by", "deliver_by", "flags", "status"]
    return ws[cols].sort_values(["district_code", "outlet_code", "product_code"]).reset_index(drop=True), summary


def check_reconciliation(worksheet: pd.DataFrame, regional: pd.DataFrame, tol: float = 1.0) -> list[str]:
    """Acceptance test for C3: allocations never exceed available stock."""
    problems = []
    alloc = worksheet.groupby("product_code")["allocated_qty"].sum()
    avail = regional.set_index("product_code")["available_qty"]
    for p, a in alloc.items():
        if a > avail.get(p, 0) + tol:
            problems.append(f"{p}: allocated {a:.1f} > available {avail.get(p, 0):.1f}")
    return problems


# ── in season ──────────────────────────────────────────────────────────────
def cover_weeks(obs: pd.DataFrame, as_of: str | pd.Timestamp, window_days: int = 14) -> pd.DataFrame:
    """Latest stock and weeks of cover per outlet-product from stock observations."""
    as_of = pd.Timestamp(as_of)
    o = obs[obs["date"] <= as_of]
    recent = o[o["date"] > as_of - pd.Timedelta(days=window_days)]
    vel = recent.groupby(["outlet_code", "product_code"])["sales_qty"].sum() / (window_days / 7)
    last = o.sort_values("date").groupby(["outlet_code", "product_code"]).tail(1).set_index(["outlet_code", "product_code"])
    out = pd.DataFrame({"on_hand_qty": last["on_hand_qty"], "stockout": last["stockout"], "weekly_sales": vel}).fillna(
        {"weekly_sales": 0})
    out["cover_weeks"] = out["on_hand_qty"] / out["weekly_sales"].where(out["weekly_sales"] > 0)
    return out.reset_index()


def propose_topups(
    obs: pd.DataFrame,
    outlets: pd.DataFrame,
    as_of: str | pd.Timestamp,
    regional: pd.DataFrame | None = None,
    low_cover: float = 1.0,
    target_cover: float = 3.0,
    surplus_cover: float = 4.0,
) -> pd.DataFrame:
    """Transfers from surplus outlets (same district first, then zone) and the region to low-cover outlets."""
    c = cover_weeks(obs, as_of).merge(outlets[["outlet_code", "district_code"]], on="outlet_code")
    if "zone" in outlets:
        c = c.merge(outlets[["outlet_code", "zone"]], on="outlet_code")
    c["deficit"] = 0.0
    low = (c["stockout"].astype(bool)) | (c["cover_weeks"].fillna(99) < low_cover)
    c.loc[low, "deficit"] = (target_cover * c["weekly_sales"] - c["on_hand_qty"]).clip(lower=0)[low]
    c["surplus"] = 0.0
    hi = c["cover_weeks"].fillna(0) > surplus_cover
    c.loc[hi, "surplus"] = (c["on_hand_qty"] - surplus_cover * c["weekly_sales"])[hi]
    regional_left = regional.set_index("product_code")["available_qty"].to_dict() if regional is not None else {}

    moves = []
    for _, d in c[c["deficit"] > 0].sort_values("cover_weeks", na_position="first").iterrows():
        need = d["deficit"]
        scopes = [("district", c["district_code"] == d["district_code"])]
        if "zone" in c:
            scopes.append(("zone", c["zone"] == d["zone"]))
        for scope, mask in scopes:
            donors = c[mask & (c["product_code"] == d["product_code"]) & (c["surplus"] > 0) & (c["outlet_code"] != d["outlet_code"])]
            for j, s in donors.sort_values("surplus", ascending=False).iterrows():
                if need <= 0:
                    break
                q = min(need, c.at[j, "surplus"])
                c.at[j, "surplus"] -= q
                need -= q
                moves.append({"from": s["outlet_code"], "to": d["outlet_code"], "product_code": d["product_code"],
                              "qty": round(q, 1), "scope": scope})
        if need > 0 and regional_left.get(d["product_code"], 0) > 0:
            q = min(need, regional_left[d["product_code"]])
            regional_left[d["product_code"]] -= q
            need -= q
            moves.append({"from": "REGIONAL", "to": d["outlet_code"], "product_code": d["product_code"],
                          "qty": round(q, 1), "scope": "regional"})
        if need > 0:
            moves.append({"from": "UNMET", "to": d["outlet_code"], "product_code": d["product_code"],
                          "qty": round(need, 1), "scope": "escalate"})
    return pd.DataFrame(moves, columns=["from", "to", "product_code", "qty", "scope"])


def positioning_error(obs: pd.DataFrame, outlets: pd.DataFrame, surplus_cover: float = 4.0) -> pd.DataFrame:
    """Per district-product-week: stock held at outlets with > surplus_cover weeks of cover
    while another outlet in the same district reported a stock-out that week."""
    o = obs.merge(outlets[["outlet_code", "district_code"]], on="outlet_code")
    o["week"] = o["date"].dt.to_period("W").dt.start_time
    wk = o.groupby(["week", "outlet_code", "district_code", "product_code"]).agg(
        on_hand=("on_hand_qty", "last"), sales=("sales_qty", "sum"), out=("stockout", "max")).reset_index()
    wk["cover"] = wk["on_hand"] / wk["sales"].where(wk["sales"] > 0)
    wk["surplus"] = wk["cover"].fillna(float("inf")).gt(surplus_cover) & (wk["on_hand"] > 0)
    g = wk.groupby(["week", "district_code", "product_code"])
    res = pd.DataFrame({"any_stockout": g["out"].max(),
                        "surplus_stock": g.apply(lambda x: x.loc[x["surplus"], "on_hand"].sum(), include_groups=False)})
    res["misplaced_qty"] = res["surplus_stock"].where(res["any_stockout"].astype(bool), 0.0)
    return res.reset_index()
