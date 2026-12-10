"""End-to-end demo on SYNTHETIC data: capture -> forecast -> sign-off -> allocation ->
planting weeks with top-ups -> weekly report -> evaluation."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import allocation, forecast, pipeline, synthetic
from .store import Store


def run_demo(out: Path, seed: int = 42) -> str:
    out.mkdir(parents=True, exist_ok=True)
    db = out / "ddi_demo.db"
    if db.exists():
        db.unlink()
    store = Store(f"sqlite:///{db}")
    w = synthetic.make_world(seed=seed)
    inputs = out / "inputs"
    inputs.mkdir(exist_ok=True)
    loads = []
    for table in ("districts", "outlets", "products", "sales_history", "assessment", "preorders", "opening_stock", "regional_stock"):
        df = getattr(w, table)
        df.to_csv(inputs / f"{table}.csv", index=False)
        loads.append(pipeline.load(store, table, pd.read_csv(inputs / f"{table}.csv", dtype=str)))

    t0 = w.t0
    hist = pipeline.prepare_history(store)
    rev = pipeline.review_preorders(store, (t0 - pd.Timedelta(weeks=12)).date(), (t0 - pd.Timedelta(weeks=8)).date())
    numbers, rec = pipeline.run_forecast(store, w.target_season, preorder_weight=0.25)
    pipeline.signoff(store, rec["run_id"], "Demo commercial lead")
    ws, summary = pipeline.allocate(store, w.target_season, str(t0.date()), service_level=0.5,
                                    plan_date=str((t0 - pd.Timedelta(weeks=7)).date()))
    pipeline.export_worksheet(ws, summary, str(out / "allocation_worksheet.xlsx"))

    # regional stock left after the pre-season allocation is the in-season reserve
    reserve = w.regional_stock.set_index("product_code")["available_qty"] - ws.groupby("product_code")["allocated_qty"].sum()
    reserve_left = reserve.clip(lower=0).to_dict()
    reserve_start = dict(reserve_left)
    outlets_z = w.outlets.merge(w.districts[["district_code", "zone"]], on="district_code")
    pilot_outlets = set(w.outlets.loc[w.outlets["group"] == "pilot", "outlet_code"])

    def topup_fn(obs, as_of):
        if obs.empty:
            return pd.DataFrame(columns=["from", "to", "product_code", "qty", "scope"])
        reg = pd.DataFrame({"product_code": list(reserve_left), "available_qty": list(reserve_left.values())})
        moves = allocation.propose_topups(obs[obs["outlet_code"].isin(pilot_outlets)],
                                          outlets_z[outlets_z["group"] == "pilot"], as_of, reg)
        for _, m in moves[moves["from"] == "REGIONAL"].iterrows():
            reserve_left[m["product_code"]] -= m["qty"]
        return moves

    control_alloc = synthetic.control_positioning(w)
    obs, survey, end = synthetic.simulate_season(w, ws[["outlet_code", "product_code", "allocated_qty"]], control_alloc,
                                                 topup_fn=topup_fn, seed=seed)
    for table, df in (("stock_observations", obs), ("survey", survey), ("season_end", end)):
        df.to_csv(inputs / f"{table}.csv", index=False)
        loads.append(pipeline.load(store, table, pd.read_csv(inputs / f"{table}.csv", dtype=str)))

    wk4_end = t0 + pd.Timedelta(days=27)
    store.write(allocation.propose_topups(obs[(obs["date"] <= wk4_end) & obs["outlet_code"].isin(pilot_outlets)],
                                          outlets_z[outlets_z["group"] == "pilot"], wk4_end).assign(as_of=str(wk4_end.date())),
                "transfer_proposals")
    md = pipeline.weekly_report(store, w.target_season, 4, str(t0.date()), str(wk4_end.date()),
                                caveats=["Synthetic data: demonstration only."])
    (out / "weekly_report_week4.md").write_text(md)

    ev = pipeline.evaluate(store, w.target_season)
    # accuracy against the hidden truth (only possible on synthetic data)
    truth = w.true_demand.set_index(["district_code", "product_code"])["demand_qty"]
    signed = pipeline.signed_numbers(store, w.target_season).set_index(["district_code", "product_code"])
    plan = w.assessment.set_index(["district_code", "product_code"])["assessed_qty"].reindex(signed.index)
    t = truth.reindex(signed.index)
    ev["truth_wmape"] = {"tested_p50": round(forecast.wmape(signed["p50"], t), 4), "plan": round(forecast.wmape(plan, t), 4)}
    ev["regional_reserve"] = {"after_allocation": {k: round(v, 1) for k, v in reserve_start.items()},
                              "unused_at_season_end": {k: round(v, 1) for k, v in reserve_left.items()}}
    pilot_end = end[end["outlet_code"].isin(pilot_outlets)]
    ev["m3_pilot_ratio_incl_unused_reserve"] = round(
        (pilot_end["closing_qty"].sum() + sum(reserve_left.values())) / pilot_end["season_sales_qty"].sum(), 4)
    ev["loads"] = loads
    ev["preorder_review"] = rev["status"].value_counts().to_dict()
    ev["censored_history_rows"] = int(hist["censored"].sum())
    (out / "evaluation.json").write_text(json.dumps(ev, indent=2, default=str))
    numbers.to_csv(out / "tested_numbers.csv", index=False)
    return _summary(ev, rec)


def _summary(ev: dict, rec: dict) -> str:
    m2, m3 = ev["m2_incidence"], ev["m3_carryover_ratio"]
    bt = {r["method"]: r["wmape"] for r in rec["backtest"]}
    return "\n".join([
        "DDI demo on SYNTHETIC data",
        f"  Forecast method chosen: {rec['method']} (backtest WMAPE naive {bt['A']:.3f}, plan {bt['P']:.3f}, tested plan {bt['B']:.3f})",
        f"  M1 coverage of pilot district-products: {ev['m1_coverage']:.0%}",
        f"  Accuracy vs true demand: tested P50 {ev['truth_wmape']['tested_p50']:.3f} vs plan {ev['truth_wmape']['plan']:.3f} WMAPE",
        f"  M2 stock-out incidence: pilot {m2.get('pilot', float('nan')):.1%}, control {m2.get('control', float('nan')):.1%}"
        f"  (effect {ev['m2_effect']['effect']:+.3f}, 90% CI {ev['m2_effect']['ci90'][0]:+.3f} to {ev['m2_effect']['ci90'][1]:+.3f})",
        f"  M3 carryover ratio: pilot {m3.get('pilot', float('nan')):.2f}, control {m3.get('control', float('nan')):.2f}"
        f"  (pilot incl. unused regional reserve {ev['m3_pilot_ratio_incl_unused_reserve']:.2f})",
        f"  Positioning error (misplaced quintal-weeks, pilot): {ev.get('positioning_error_qty', 0):,.0f}",
    ])
