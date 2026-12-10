"""Tests for the web wrapper (Flask), the farmer demand registry and forecast."""
from __future__ import annotations

import importlib

import pytest


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DDI_DATA_DIR", str(tmp_path))

    from webapp import app as appmod
    importlib.reload(appmod)
    appmod.app.config["TESTING"] = True
    return appmod.app.test_client()


def test_health(client):
    assert client.get("/health").status_code == 200


def test_dashboard_ok(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"DDI Pilot" in r.data
    assert b"Register farmer demand" in r.data
    assert b"Demand forecast (from registry)" in r.data
    assert b"Land (ha)" in r.data


def test_synthetic_cohort_deterministic(tmp_path):
    from webapp import farmers as fm

    p1, p2 = tmp_path / "a.db", tmp_path / "b.db"
    n1 = fm.seed_synthetic(p1, seed=42)
    n2 = fm.seed_synthetic(p2, seed=42)
    assert n1 == n2 and n1 >= 60
    assert fm.seed_synthetic(p1, seed=42) == 0  # idempotent
    rows = fm.list_farmers(p1)
    assert {r["district_code"] for r in rows} <= set(fm.PILOT_DISTRICTS)
    assert {r["product_code"] for r in rows} == set(fm.PRODUCTS)
    assert all(0 < r["demand_qty"] <= 40 for r in rows)
    assert all(r["land_size_ha"] and 0 < r["land_size_ha"] <= 5 for r in rows)
    assert all((r["land_irrigated_ha"] or 0) <= r["land_size_ha"] for r in rows)
    # demand should scale with land: mean qtl/ha within a plausible band
    tot_l = sum(r["land_size_ha"] for r in rows)
    tot_q = sum(r["demand_qty"] for r in rows)
    assert 0.5 < tot_q / tot_l < 3.5
    st = fm.stats(rows)
    assert st["farmers_with_land"] == len(rows)
    assert st["intensity_qtl_per_ha"] == pytest.approx(tot_q / tot_l, abs=0.01)


def test_schema_migration(tmp_path):
    """A registry created by the pre-land release gains the new columns on open."""
    import sqlite3

    from webapp import farmers as fm

    p = tmp_path / "old.db"
    conn = sqlite3.connect(p)
    conn.execute(
        "CREATE TABLE farmer_demand (id INTEGER PRIMARY KEY AUTOINCREMENT, farmer_id TEXT,"
        " farmer_name TEXT NOT NULL, phone TEXT, district_code TEXT NOT NULL, kebele TEXT,"
        " product_code TEXT NOT NULL, demand_qty REAL NOT NULL, planting_week TEXT,"
        " channel TEXT, status TEXT NOT NULL DEFAULT 'registered', notes TEXT,"
        " registered_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO farmer_demand (farmer_id, farmer_name, district_code, product_code,"
        " demand_qty, registered_at) VALUES ('F-0001', 'Old Row', 'P01', 'NPS', 5, '2026-01-01')"
    )
    conn.commit()
    conn.close()
    rows = fm.list_farmers(p)
    assert len(rows) == 1 and rows[0]["land_size_ha"] is None
    fm.insert_farmer({"farmer_name": "New Row", "district_code": "P02",
                      "product_code": "UREA", "demand_qty": 7,
                      "land_size_ha": 1.5, "land_irrigated_ha": 0.25}, p)
    rows = fm.list_farmers(p)
    assert {r["land_size_ha"] for r in rows} == {None, 1.5}


def test_register_and_list(client):
    payload = {"farmer_name": "Test Farmer", "district_code": "P01",
               "product_code": "UREA", "demand_qty": "12.5",
               "planting_week": "Week 2", "channel": "web",
               "land_size_ha": "2.5", "land_irrigated_ha": "0.5"}
    r = client.post("/api/farmers/register", json=payload)
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True
    assert body["farmer"]["farmer_id"].startswith("R-")
    assert body["farmer"]["land_size_ha"] == 2.5
    assert body["farmer"]["land_irrigated_ha"] == 0.5
    data = client.get("/api/farmers").get_json()
    assert data["stats"]["count"] >= 1
    assert data["stats"]["by_product"]["UREA"]["count"] >= 1
    assert data["stats"]["total_land_ha"] >= 2.5
    assert any(row["farmer_name"] == "Test Farmer" for row in data["rows"])


def test_register_validation(client):
    base = {"farmer_name": "X", "district_code": "P01", "product_code": "NPS", "demand_qty": 5}
    bad_district = dict(base, district_code="P99")
    bad_name = dict(base, farmer_name="  ")
    bad_qty = dict(base, demand_qty=-3)
    bad_irr = dict(base, land_size_ha=2, land_irrigated_ha=3)
    big_land = dict(base, land_size_ha=80)
    for payload in (bad_district, bad_name, bad_qty, bad_irr, big_land):
        r = client.post("/api/farmers/register", json=payload)
        assert r.status_code == 400
        assert "error" in r.get_json()


def test_export_csv(client):
    client.post("/api/farmers/register", json={"farmer_name": "CSV Farmer",
                "district_code": "P03", "product_code": "NPS", "demand_qty": 4,
                "land_size_ha": 1.25})
    r = client.get("/api/farmers/export.csv")
    assert r.status_code == 200
    assert r.mimetype == "text/csv"
    text = r.get_data(as_text=True)
    assert "farmer_id" in text and "land_size_ha" in text


def test_forecast_endpoint(client):
    from webapp import farmers as fm

    fm.seed_synthetic()  # deterministic cohort into the client's DATA_DIR
    data = client.get("/api/forecast").get_json()
    assert data["assumptions"]["hh_per_district"] == 5000
    assert set(data["intensity_qtl_per_ha"]) == {"NPS", "UREA", "overall"}
    assert data["totals"]["registered_farmers"] >= 60
    total = data["totals"]["forecast_p50_qty"]
    assert total > 0
    weekly_sum = sum(w["projected_qty"] for w in data["weekly"])
    assert weekly_sum == pytest.approx(total, abs=1.0)
    assert sum(w["share"] for w in data["weekly"]) == pytest.approx(1.0, abs=0.01)
    d1 = data["by_district"][0]
    assert d1["district_code"] == "P01"
    assert d1["farmers_registered"] > 0
    for pr in d1["products"]:
        assert pr["engine_tested_qty"] is None  # no engine run in the test DATA_DIR
    assert d1["forecast_p50_qty"] == pytest.approx(
        sum(pr["forecast_p50_qty"] for pr in d1["products"]), abs=0.3)
    assert d1["forecast_p50_qty"] > 0
    # every known district appears, even without registrations
    assert len(data["by_district"]) == len(fm.PILOT_DISTRICTS)


def test_forecast_hh_param_and_empty(client):
    data = client.get("/api/forecast?hh_per_district=1000").get_json()
    assert data["assumptions"]["hh_per_district"] == 1000
    empty = client.get("/api/forecast").get_json()  # this test's fresh DATA_DIR: no cohort
    assert empty["totals"]["registered_farmers"] == 0
    assert empty["totals"]["forecast_p50_qty"] == 0
    # clamped bounds
    clamped = client.get("/api/forecast?hh_per_district=5").get_json()
    assert clamped["assumptions"]["hh_per_district"] == 100


def test_forecast_module_unit():
    from webapp import farmers as fm
    from webapp.forecast import forecast

    cohort = fm.generate_cohort(seed=42)
    out1 = forecast(cohort, fm.PILOT_DISTRICTS, fm.PRODUCTS, tested={})
    out2 = forecast(cohort, fm.PILOT_DISTRICTS, fm.PRODUCTS, tested={})
    assert out1 == out2
    assert forecast([], fm.PILOT_DISTRICTS, fm.PRODUCTS, tested={})["totals"]["forecast_p50_qty"] == 0
