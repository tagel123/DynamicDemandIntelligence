"""Pipeline steps that read from and write to the store (process steps S1-S11)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from . import allocation, capture, forecast, history, monitoring
from .contracts import validate
from .store import Store


class PipelineError(RuntimeError):
    pass


# ── S1/S2 loading ──────────────────────────────────────────────────────────
def load(store: Store, table: str, df: pd.DataFrame, mode: str = "replace") -> dict:
    ok, rej = validate(df, table)
    store.write(ok, table, mode=mode)
    if len(rej):
        rej = rej.assign(table=table, rejected_at=datetime.now(timezone.utc).isoformat())
        store.write(rej.astype(str), f"quarantine_{table}", mode="append")
    return {"table": table, "accepted": len(ok), "rejected": len(rej)}


# ── S3 history and forecast ────────────────────────────────────────────────
def prepare_history(store: Store, threshold: float = 0.95) -> pd.DataFrame:
    h = history.apply_crosswalk(store.read("sales_history"), store.read_or_empty("crosswalk"))
    h = history.correct_censoring(h, store.read("districts"), threshold)
    store.write(h, "history_prepared")
    return h


def review_preorders(store: Store, window_start=None, window_end=None) -> pd.DataFrame:
    rev = capture.review_preorders(store.read("preorders"), store.read("districts"), store.read("outlets"),
                                   store.read("sales_history"), window_start, window_end)
    store.write(rev, "preorders_reviewed")
    return rev


def run_forecast(store: Store, season: int, preorder_weight: float = 0.25, n_backtest: int = 2,
                 overrides: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    h = store.read("history_prepared") if store.has("history_prepared") else prepare_history(store)
    districts = store.read("districts")
    pilot = districts.loc[districts["group"] == "pilot", "district_code"].tolist()
    assess = store.read("assessment")
    assess = assess[assess["season"] == season]
    if assess.empty:
        raise PipelineError(f"no assessment loaded for season {season}")
    pre = None
    if store.has("preorders_reviewed"):
        ok = capture.usable(store.read("preorders_reviewed"))
        pre = ok.groupby(["district_code", "product_code"])["qty"].sum()
    numbers, record = forecast.forecast_season(h, assess, season, pre, preorder_weight, n_backtest, districts=pilot)
    numbers = forecast.apply_overrides(numbers, overrides)
    numbers["status"] = "draft"
    numbers["signed_by"] = None
    numbers["signed_at"] = None
    store.write(numbers, "tested_numbers", mode="append")
    store.write(forecast.run_record_frame(record), "forecast_runs", mode="append")
    return numbers, record


# ── S5 sign-off ────────────────────────────────────────────────────────────
def signoff(store: Store, run_id: str, by: str) -> int:
    t = store.read("tested_numbers")
    run = t["run_id"] == run_id
    if not run.any():
        raise PipelineError(f"run {run_id} not found")
    season = t.loc[run, "season"].iloc[0]
    if ((t["season"] == season) & (t["status"] == "signed") & ~run).any():
        raise PipelineError(f"season {season} already has a signed run; numbers are locked")
    if (t.loc[run, "status"] == "signed").all():
        raise PipelineError(f"run {run_id} is already signed")
    t = t.astype({"signed_by": object, "signed_at": object})
    t.loc[run, "status"] = "signed"
    t.loc[run, "signed_by"] = by
    t.loc[run, "signed_at"] = datetime.now(timezone.utc).isoformat()
    store.write(t, "tested_numbers")
    return int(run.sum())


def signed_numbers(store: Store, season: int) -> pd.DataFrame:
    t = store.read("tested_numbers")
    s = t[(t["season"] == season) & (t["status"] == "signed")]
    if s.empty:
        raise PipelineError(f"no signed numbers for season {season}; run `ddi signoff` first")
    return s


# ── S6 allocation ──────────────────────────────────────────────────────────
def allocate(store: Store, season: int, t0: str, service_level: float = 0.5, plan_date: str | None = None):
    numbers = signed_numbers(store, season)
    ws, summary = allocation.plan_allocation(numbers, store.read("outlets"), store.read("opening_stock"),
                                             store.read("regional_stock"), t0, service_level, plan_date=plan_date)
    problems = allocation.check_reconciliation(ws, store.read("regional_stock"))
    if problems:
        raise PipelineError("; ".join(problems))
    ws["run_id"] = numbers["run_id"].iloc[0]
    ws["service_level"] = service_level
    store.write(ws, "allocation_worksheet")
    store.write(summary, "allocation_summary")
    return ws, summary


def export_worksheet(ws: pd.DataFrame, summary: pd.DataFrame, path: str) -> None:
    with pd.ExcelWriter(path) as xl:
        out = ws.copy()
        for c in ("issue_by", "deliver_by"):
            out[c] = pd.to_datetime(out[c]).dt.date
        out.to_excel(xl, sheet_name="Transfer orders", index=False)
        summary.to_excel(xl, sheet_name="Reconciliation", index=False)


# ── S10 monitoring ─────────────────────────────────────────────────────────
def topups(store: Store, as_of: str) -> pd.DataFrame:
    o = store.read("outlets")
    obs = store.read("stock_observations")
    pilot_obs = obs[obs["outlet_code"].isin(o.loc[o["group"] == "pilot", "outlet_code"])]
    districts = store.read("districts")[["district_code", "zone"]]
    moves = allocation.propose_topups(pilot_obs, o.merge(districts, on="district_code"), as_of,
                                      store.read_or_empty("regional_stock"))
    moves["as_of"] = as_of
    store.write(moves, "transfer_proposals", mode="append")
    return moves


def weekly_report(store: Store, season: int, week: int, start: str, end: str, caveats=None, asks=None) -> str:
    o, p = store.read("outlets"), store.read("products")
    survey = store.read("survey")
    inc = monitoring.stockout_incidence(survey[survey["week"] <= week], o, p)
    obs = store.read("stock_observations")
    obs = obs[obs["date"] <= pd.Timestamp(end)]
    fu = monitoring.forecast_follow_up(signed_numbers(store, season), obs, o)
    moves = store.read_or_empty("transfer_proposals", ["from", "to", "product_code", "qty", "scope"])
    if "as_of" in moves:
        moves = moves[moves["as_of"] == moves["as_of"].max()]
    comp = monitoring.log_completeness(obs, o, start, end)
    return monitoring.weekly_report(f"season {season}, week {week}", inc, fu, moves, comp, caveats, asks)


# ── S11 evaluation ─────────────────────────────────────────────────────────
def evaluate(store: Store, season: int) -> dict:
    o, p = store.read("outlets"), store.read("products")
    numbers = signed_numbers(store, season)
    res: dict = {"season": season}
    inc = monitoring.stockout_incidence(store.read("survey"), o, p)
    res["m2_incidence"] = inc.set_index("group")["incidence"].round(4).to_dict()
    dinc = monitoring.district_incidence(store.read("survey"), o, p)
    res["m2_effect"] = monitoring.diff_in_diff(dinc, "incidence")
    d, g = monitoring.carryover(store.read("season_end"), o)
    res["m3_carryover_ratio"] = g.set_index("group")["carryover_ratio"].round(4).to_dict()
    res["m3_effect"] = monitoring.diff_in_diff(d, "carryover_ratio")
    dist = store.read("districts")
    pilot = set(dist.loc[dist["group"] == "pilot", "district_code"])
    primary = set(p.loc[p["primary"].astype(bool), "product_code"])
    got = numbers[numbers["district_code"].isin(pilot) & numbers["product_code"].isin(primary) & numbers["p50"].notna()]
    res["m1_coverage"] = round(len(got[["district_code", "product_code"]].drop_duplicates()) / (len(pilot) * len(primary)), 4)
    runs = store.read("forecast_runs")
    res["m1_backtest"] = json.loads(runs.loc[runs["run_id"] == numbers["run_id"].iloc[0], "backtest"].iloc[0])
    if store.has("stock_observations"):
        err = allocation.positioning_error(store.read("stock_observations"), o)
        res["positioning_error_qty"] = float(err["misplaced_qty"].sum())
    return res
