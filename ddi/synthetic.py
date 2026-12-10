"""Synthetic pilot data for demos and tests. NOT real EABC data.

Generates a pilot zone and a matched control zone with five seasons of history
in which the plan has a persistent district bias and recorded sales are capped
by supply (censoring), then the current season's assessment, pre-orders,
opening stock and regional stock. `simulate_season` plays the planting weeks
for both groups so the whole pipeline can be exercised end to end.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

PRODUCTS = pd.DataFrame({"product_code": ["NPS", "UREA"], "name": ["NPS blend", "Urea"], "primary": [True, True]})


@dataclass
class World:
    districts: pd.DataFrame
    outlets: pd.DataFrame
    products: pd.DataFrame
    sales_history: pd.DataFrame
    assessment: pd.DataFrame
    preorders: pd.DataFrame
    opening_stock: pd.DataFrame
    regional_stock: pd.DataFrame
    true_demand: pd.DataFrame  # hidden truth for the target season, used only by the simulator
    target_season: int
    t0: pd.Timestamp


def make_world(n_districts: int = 10, seasons: tuple[int, ...] = (2021, 2022, 2023, 2024, 2025), seed: int = 42,
               t0: str = "2027-06-01") -> World:
    rng = np.random.default_rng(seed)
    target = seasons[-1] + 1
    rows = []
    for g, zone, prefix in (("pilot", "Z1", "P"), ("control", "Z2", "C")):
        for i in range(1, n_districts + 1):
            rows.append({"district_code": f"{prefix}{i:02d}", "name": f"{'Pilot' if g == 'pilot' else 'Control'} woreda {i}",
                         "zone": zone, "region": "R1", "group": g, "matched_to": f"P{i:02d}" if g == "control" else None})
    districts = pd.DataFrame(rows)

    base = {}
    bias = {}
    for _, d in districts.iterrows():
        k = int(d.district_code[1:])  # matched pairs share their scale
        scale = 2000 + 1000 * ((k * 7) % 10) + rng.normal(0, 300)
        for p, mult in (("NPS", 1.0), ("UREA", 0.6)):
            base[(d.district_code, p)] = max(500.0, scale * mult)
        bias[d.district_code] = rng.uniform(0.7, 1.45)  # persistent over/under-statement in the plan

    season_factor = {s: rng.normal(1.0, 0.06) for s in (*seasons, target)}
    hist, truth, assess = [], [], []
    for (dc, p), b in base.items():
        for s in (*seasons, target):
            demand = b * season_factor[s] * rng.lognormal(0, 0.12)
            plan = demand * bias[dc] * rng.lognormal(0, 0.10)
            if s == target:
                truth.append({"district_code": dc, "product_code": p, "demand_qty": demand})
                assess.append({"season": s, "district_code": dc, "product_code": p, "assessed_qty": round(plan, 1)})
                continue
            supplied = plan * rng.lognormal(0, 0.15)
            actual = min(demand, supplied)
            hist.append({"season": s, "district_code": dc, "product_code": p, "plan_qty": round(plan, 1),
                         "actual_qty": round(actual, 1), "supplied_qty": round(supplied, 1),
                         "stockout_reported": bool(demand > supplied * 1.02)})
    sales_history = pd.DataFrame(hist)
    true_demand = pd.DataFrame(truth)
    assessment = pd.DataFrame(assess)

    orows = []
    for _, d in districts.iterrows():
        n = 2 + (int(d.district_code[1:]) % 2)
        shares = rng.dirichlet(np.ones(n) * 4)
        for j in range(n):
            orows.append({"outlet_code": f"{d.district_code}-O{j + 1}", "outlet_type": "branch" if j == 0 else "union",
                          "district_code": d.district_code, "group": d.group, "capacity_qtl": None,
                          "sales_share": round(float(shares[j]), 3), "lead_time_days": int(rng.integers(5, 22))})
    outlets = pd.DataFrame(orows)

    # pre-orders: about half of true demand, noisy, pilot districts only
    pre, rid = [], 0
    window = pd.date_range(pd.Timestamp(t0) - pd.Timedelta(weeks=12), periods=28, freq="D")
    for _, t in true_demand[true_demand["district_code"].str.startswith("P")].iterrows():
        goal = t.demand_qty * rng.uniform(0.35, 0.65)
        outs = outlets[outlets["district_code"] == t.district_code]
        got = 0.0
        while got < goal:
            q = float(min(goal - got + 1, rng.uniform(80, 400)))
            o = outs.sample(1, random_state=int(rng.integers(1e9))).iloc[0]
            rid += 1
            pre.append({"record_id": f"PO{rid:05d}", "date": window[int(rng.integers(len(window)))].date().isoformat(),
                        "district_code": t.district_code, "outlet_code": o.outlet_code,
                        "buyer_type": rng.choice(["primary_cooperative", "union", "commercial_farm"], p=[.8, .1, .1]),
                        "buyer_name": f"Coop-{t.district_code}-{int(rng.integers(1, 30))}",
                        "product_code": t.product_code, "qty": round(q, 1), "intended_week": int(rng.integers(0, 4)),
                        "channel": rng.choice(["form", "phone", "paper"], p=[.6, .25, .15]),
                        "captured_by": "agent", "contact_phone": None, "consent": True})
            got += q
    preorders = pd.DataFrame(pre)
    # realistic noise: one exact duplicate and one out-of-scope record
    if len(preorders):
        dup = preorders.iloc[[0]].copy()
        dup["record_id"] = "PO99998"
        oos = preorders.iloc[[1]].copy()
        oos["record_id"], oos["district_code"], oos["outlet_code"] = "PO99999", "C01", "C01-O1"
        preorders = pd.concat([preorders, dup, oos], ignore_index=True)

    # opening stock: last season's leftovers, 10-30% of each outlet's share of plan
    op = outlets.merge(assessment, on="district_code")
    op["on_hand_qty"] = (op["assessed_qty"] * op["sales_share"] * rng.uniform(0.1, 0.3, len(op))).round(1)
    op["in_transit_qty"] = 0.0
    opening_stock = op[["outlet_code", "product_code", "on_hand_qty", "in_transit_qty"]]

    # the region gets the same stock it would have under the plan: assessment minus opening stock
    pa = assessment[assessment["district_code"].str.startswith("P")].groupby("product_code")["assessed_qty"].sum()
    po = opening_stock[opening_stock["outlet_code"].str.startswith("P")].groupby("product_code")["on_hand_qty"].sum()
    regional_stock = (pa - po).clip(lower=0).round(1).rename("available_qty").reset_index()

    return World(districts, outlets, PRODUCTS.copy(), sales_history, assessment, preorders, opening_stock,
                 regional_stock, true_demand, target, pd.Timestamp(t0))


def control_positioning(world: World) -> pd.DataFrame:
    """Business as usual: position the assessment, split by outlet share."""
    o = world.outlets[world.outlets["group"] == "control"].merge(world.assessment, on="district_code")
    share = o["sales_share"] / o.groupby(["district_code", "product_code"])["sales_share"].transform("sum")
    o["target_qty"] = o["assessed_qty"] * share
    o = o.merge(world.opening_stock, on=["outlet_code", "product_code"])
    o["allocated_qty"] = (o["target_qty"] - o["on_hand_qty"]).clip(lower=0)
    return o[["outlet_code", "product_code", "allocated_qty"]]


def simulate_season(world: World, pilot_alloc: pd.DataFrame, control_alloc: pd.DataFrame, topup_fn=None,
                    weeks: int = 8, seed: int = 1) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Play the planting weeks. Returns (stock_observations, survey, season_end).

    `topup_fn(obs_so_far, as_of)` may return transfer proposals for the pilot,
    which are applied at the start of the next week.
    """
    rng = np.random.default_rng(seed)
    o = world.outlets.merge(world.true_demand, on="district_code")
    share = o["sales_share"] / o.groupby(["district_code", "product_code"])["sales_share"].transform("sum")
    o["demand_qty"] = o["demand_qty"] * share
    stock = world.opening_stock.set_index(["outlet_code", "product_code"])["on_hand_qty"].to_dict()
    for a in (pilot_alloc, control_alloc):
        for _, r in a.iterrows():
            stock[(r.outlet_code, r.product_code)] = stock.get((r.outlet_code, r.product_code), 0) + r.allocated_qty
    profile = np.array([0.08, 0.14, 0.18, 0.18, 0.15, 0.12, 0.09, 0.06])[:weeks]
    profile = profile / profile.sum()
    sold = {k: 0.0 for k in stock}
    obs, survey = [], []
    start = world.t0
    for w in range(weeks):
        days_out = {k: 0 for k in stock}
        for day in range(7):
            date = start + pd.Timedelta(days=7 * w + day)
            for _, r in o.iterrows():
                k = (r.outlet_code, r.product_code)
                want = r.demand_qty * profile[w] / 7 * rng.lognormal(0, 0.25)
                s = min(want, stock.get(k, 0))
                stock[k] = stock.get(k, 0) - s
                sold[k] += s
                out = stock[k] <= 0.5 and want > s
                days_out[k] += int(out)
                if r.group == "pilot":
                    obs.append({"date": date, "outlet_code": r.outlet_code, "product_code": r.product_code,
                                "on_hand_qty": round(stock[k], 1), "sales_qty": round(s, 1), "stockout": bool(out), "source": "log"})
        for k, n in days_out.items():
            band = "none" if stock[k] <= 0.5 else ("some" if n > 0 else "enough")
            survey.append({"week": w + 1, "outlet_code": k[0], "product_code": k[1], "stock_band": band,
                           "days_out": n, "reported_by": "survey"})
        if topup_fn is not None:
            moves = topup_fn(pd.DataFrame(obs), start + pd.Timedelta(days=7 * w + 6))
            for _, m in moves.iterrows():
                if m["from"] in ("UNMET",):
                    continue
                if m["from"] != "REGIONAL":
                    stock[(m["from"], m["product_code"])] -= m["qty"]
                stock[(m["to"], m["product_code"])] = stock.get((m["to"], m["product_code"]), 0) + m["qty"]
    end = [{"season": world.target_season, "outlet_code": k[0], "product_code": k[1], "closing_qty": round(v, 1),
            "season_sales_qty": round(sold[k], 1)} for k, v in stock.items()]
    return pd.DataFrame(obs), pd.DataFrame(survey), pd.DataFrame(end)
