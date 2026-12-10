import json

import numpy as np
import pandas as pd
import pytest

from ddi import allocation, capture, contracts, forecast, history, monitoring, pipeline, synthetic
from ddi.store import Store


@pytest.fixture(scope="module")
def world():
    return synthetic.make_world(seed=3)


@pytest.fixture()
def store(tmp_path):
    return Store(f"sqlite:///{tmp_path / 't.db'}")


# contracts -----------------------------------------------------------------
def test_validate_quarantines_bad_rows_and_keeps_good():
    df = pd.DataFrame({"season": ["2024", "x", "2024", "2024"], "district_code": ["D1", "D1", "D2", "D2"],
                       "product_code": ["NPS"] * 4, "plan_qty": ["10", "10", "-1", "5"], "actual_qty": ["9"] * 4})
    ok, rej = contracts.validate(df, "sales_history")
    assert sorted(ok["district_code"]) == ["D1", "D2"] and ok["season"].dtype == "Int64"
    reasons = " | ".join(rej["reject_reason"])
    assert "season: not a valid int" in reasons and "plan_qty: below 0" in reasons


def test_validate_rejects_load_with_missing_columns():
    ok, rej = contracts.validate(pd.DataFrame({"season": [1]}), "sales_history")
    assert ok.empty and "missing columns" in rej["reject_reason"].iloc[0]


def test_validate_flags_duplicate_keys():
    df = pd.DataFrame({"product_code": ["NPS", "NPS"], "available_qty": ["1", "2"]})
    ok, rej = contracts.validate(df, "regional_stock")
    assert len(ok) == 1 and "duplicate key" in rej["reject_reason"].iloc[0]


# history -------------------------------------------------------------------
def test_crosswalk_splits_quantities_by_share():
    h = pd.DataFrame({"season": [2021], "district_code": ["OLD"], "product_code": ["NPS"], "plan_qty": [100.0], "actual_qty": [80.0]})
    cw = pd.DataFrame({"season": [2021, 2021], "old_code": ["OLD", "OLD"], "district_code": ["A", "B"], "share": [0.25, 0.75]})
    out = history.apply_crosswalk(h, cw).set_index("district_code")
    assert out.loc["A", "actual_qty"] == 20 and out.loc["B", "plan_qty"] == 75


def test_censored_rows_are_corrected_upward_only(world):
    h = history.correct_censoring(world.sales_history, world.districts)
    assert h["censored"].any()
    assert (h["corrected_qty"] >= h["actual_qty"] - 1e-9).all()
    assert (h.loc[~h["censored"], "corrected_qty"] == h.loc[~h["censored"], "actual_qty"]).all()


# capture -------------------------------------------------------------------
def test_preorder_review_flags_without_dropping(world):
    rev = capture.review_preorders(world.preorders, world.districts, world.outlets, world.sales_history)
    assert len(rev) == len(world.preorders)
    assert (rev["status"] == "duplicate").sum() == 1
    assert "out_of_scope_district" in rev.loc[rev["record_id"] == "PO99999", "flags"].iloc[0]


# forecast ------------------------------------------------------------------
def test_wmape_and_bias():
    f, a = pd.Series([110.0, 90.0]), pd.Series([100.0, 100.0])
    assert forecast.wmape(f, a) == pytest.approx(0.1) and forecast.bias(f, a) == pytest.approx(0.0)


def test_backtest_uses_only_past_data(world):
    h = history.correct_censoring(world.sales_history, world.districts)
    a_2025 = forecast.method_a(h, 2025)
    expected = h[h["season"] == 2024].set_index(["district_code", "product_code"])["corrected_qty"]
    pd.testing.assert_series_equal(a_2025.sort_index(), expected.rename("A").sort_index())
    bt = forecast.backtest(h, n_seasons=2)
    assert bt.seasons == [2024, 2025]


def test_tested_plan_beats_both_baselines_on_biased_plan(world):
    h = history.correct_censoring(world.sales_history, world.districts)
    bt = forecast.backtest(h, n_seasons=2)
    assert bt.beats_baselines and bt.chosen == "B"


def test_method_c_is_bounded():
    idx = pd.MultiIndex.from_tuples([("D1", "NPS"), ("D2", "NPS"), ("D3", "NPS")], names=["district_code", "product_code"])
    b = pd.Series([100.0, 100.0, 100.0], index=idx)
    pre = pd.Series([50.0, 50.0, 5000.0], index=idx)
    c = forecast.method_c(b, pre, weight=0.25, clip=(0.5, 2.0))
    assert c.max() <= 125.0 + 1e-9 and c.min() >= 87.5 - 1e-9


def test_forecast_season_outputs_p80_above_p50(world):
    h = history.correct_censoring(world.sales_history, world.districts)
    pilot = world.districts.loc[world.districts["group"] == "pilot", "district_code"].tolist()
    nums, rec = forecast.forecast_season(h, world.assessment, world.target_season, districts=pilot)
    assert len(nums) == len(pilot) * 2
    assert (nums["p80"] >= nums["p50"]).all()
    assert rec["inputs_hash"] and rec["method_version"] == forecast.METHOD_VERSION


def test_override_requires_reason():
    n = pd.DataFrame({"district_code": ["D1"], "product_code": ["NPS"], "p50": [100.0], "p80": [120.0]})
    with pytest.raises(ValueError):
        forecast.apply_overrides(n, pd.DataFrame({"district_code": ["D1"], "product_code": ["NPS"], "p50": [90.0],
                                                  "reason": [""], "by": ["x"]}))
    out = forecast.apply_overrides(n, pd.DataFrame({"district_code": ["D1"], "product_code": ["NPS"], "p50": [90.0],
                                                    "reason": ["new irrigation scheme"], "by": ["x"]}))
    assert out["p50"].iloc[0] == 90 and out["p80"].iloc[0] == pytest.approx(108)


# allocation ----------------------------------------------------------------
def _numbers():
    return pd.DataFrame({"district_code": ["D1", "D2"], "product_code": ["NPS", "NPS"], "p50": [100.0, 300.0], "p80": [140.0, 360.0]})


def _outlets():
    return pd.DataFrame({"outlet_code": ["A", "B", "C"], "district_code": ["D1", "D1", "D2"], "group": ["pilot"] * 3,
                         "sales_share": [1, 3, 1], "lead_time_days": [7, 21, 10], "capacity_qtl": [None, None, 200.0]})


def test_allocation_rations_to_available_stock():
    opening = pd.DataFrame({"outlet_code": ["A", "B", "C"], "product_code": ["NPS"] * 3, "on_hand_qty": [0.0, 0.0, 0.0]})
    regional = pd.DataFrame({"product_code": ["NPS"], "available_qty": [200.0]})
    ws, summary = allocation.plan_allocation(_numbers(), _outlets(), opening, regional, "2027-06-01", service_level=0.0)
    assert allocation.check_reconciliation(ws, regional) == []
    assert ws["allocated_qty"].sum() == pytest.approx(200, abs=0.5)
    assert summary["shortfall_qty"].iloc[0] > 0 and ws["flags"].str.contains("rationed").all()
    c = ws.set_index("outlet_code").loc["C"]
    assert "capacity_limit" in c["flags"]  # D2 target 300 > capacity 200


def test_allocation_service_level_and_dates():
    opening = pd.DataFrame({"outlet_code": ["A", "B", "C"], "product_code": ["NPS"] * 3, "on_hand_qty": [10.0, 0.0, 0.0]})
    regional = pd.DataFrame({"product_code": ["NPS"], "available_qty": [10_000.0]})
    ws, _ = allocation.plan_allocation(_numbers(), _outlets(), opening, regional, "2027-06-01", service_level=1.0,
                                       plan_date="2027-05-08")
    a = ws.set_index("outlet_code")
    assert a.loc["A", "target_qty"] == pytest.approx(35) and a.loc["A", "allocated_qty"] == pytest.approx(25)
    assert a.loc["B", "deliver_by"] == pd.Timestamp("2027-05-18")
    assert a.loc["B", "issue_by"] == pd.Timestamp("2027-04-27") and "lead_time_too_short" in a.loc["B", "flags"]


def test_topups_prefer_same_district_then_regional():
    d = pd.Timestamp("2027-06-14")
    obs = pd.DataFrame([
        {"date": d, "outlet_code": "A", "product_code": "NPS", "on_hand_qty": 0.0, "sales_qty": 10.0, "stockout": True, "source": "log"},
        {"date": d, "outlet_code": "B", "product_code": "NPS", "on_hand_qty": 100.0, "sales_qty": 2.0, "stockout": False, "source": "log"},
    ])
    outlets = pd.DataFrame({"outlet_code": ["A", "B"], "district_code": ["D1", "D1"]})
    moves = allocation.propose_topups(obs, outlets, d, pd.DataFrame({"product_code": ["NPS"], "available_qty": [1000.0]}))
    first = moves.iloc[0]
    assert first["from"] == "B" and first["to"] == "A" and first["scope"] == "district"


# monitoring ----------------------------------------------------------------
def test_stockout_incidence_and_did():
    survey = pd.DataFrame({"week": [1, 1, 1, 1], "outlet_code": ["A", "B", "C", "D"], "product_code": ["NPS"] * 4,
                           "stock_band": ["enough", "none", "some", "enough"], "days_out": [0, 3, 1, 0]})
    outlets = pd.DataFrame({"outlet_code": list("ABCD"), "district_code": ["D1", "D2", "C1", "C2"],
                            "group": ["pilot", "pilot", "control", "control"]})
    products = pd.DataFrame({"product_code": ["NPS"], "primary": [True]})
    inc = monitoring.stockout_incidence(survey, outlets, products).set_index("group")["incidence"]
    assert inc["pilot"] == 0.5 and inc["control"] == 0.5
    did = monitoring.diff_in_diff(pd.DataFrame({"group": ["pilot", "pilot", "control", "control"], "v": [0.1, 0.2, 0.3, 0.4],
                                                "base": [0.2, 0.2, 0.3, 0.3]}), "v", "base")
    assert did["effect"] == pytest.approx(-0.1)


# pipeline ------------------------------------------------------------------
def test_signoff_locks_season(world, store):
    for t in ("districts", "outlets", "products", "sales_history", "assessment", "opening_stock", "regional_stock"):
        pipeline.load(store, t, getattr(world, t).astype(str).replace({"None": ""}))
    pipeline.prepare_history(store)
    _, r1 = pipeline.run_forecast(store, world.target_season)
    _, r2 = pipeline.run_forecast(store, world.target_season)
    with pytest.raises(pipeline.PipelineError):
        pipeline.allocate(store, world.target_season, "2027-06-01")  # nothing signed yet
    pipeline.signoff(store, r1["run_id"], "lead")
    with pytest.raises(pipeline.PipelineError):
        pipeline.signoff(store, r2["run_id"], "lead")
    ws, _ = pipeline.allocate(store, world.target_season, "2027-06-01")
    assert (ws["run_id"] == r1["run_id"]).all()


def test_demo_runs_end_to_end(tmp_path):
    from ddi.demo import run_demo
    text = run_demo(tmp_path / "demo", seed=5)
    ev = json.loads((tmp_path / "demo" / "evaluation.json").read_text())
    assert ev["m1_coverage"] == 1.0
    assert all(load["rejected"] == 0 for load in ev["loads"]), ev["loads"]
    assert ev["m2_incidence"]["control"] > 0
    assert ev["truth_wmape"]["tested_p50"] < ev["truth_wmape"]["plan"]
    assert (tmp_path / "demo" / "allocation_worksheet.xlsx").exists()
    assert "SYNTHETIC" in text
