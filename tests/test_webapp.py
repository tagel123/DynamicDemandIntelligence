"""Tests for the web wrapper (Flask) and the farmer demand registry."""
from __future__ import annotations

import pytest


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DDI_DATA_DIR", str(tmp_path))
    import importlib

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


def test_register_and_list(client):
    payload = {"farmer_name": "Test Farmer", "district_code": "P01",
               "product_code": "UREA", "demand_qty": "12.5",
               "planting_week": "Week 2", "channel": "web"}
    r = client.post("/api/farmers/register", json=payload)
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True
    assert body["farmer"]["farmer_id"].startswith("R-")
    data = client.get("/api/farmers").get_json()
    assert data["stats"]["count"] >= 1
    assert data["stats"]["by_product"]["UREA"]["count"] >= 1
    assert any(row["farmer_name"] == "Test Farmer" for row in data["rows"])


def test_register_validation(client):
    base = {"farmer_name": "X", "district_code": "P01", "product_code": "NPS", "demand_qty": 5}
    bad_district = dict(base, district_code="P99")
    bad_name = dict(base, farmer_name="  ")
    bad_qty = dict(base, demand_qty=-3)
    for payload in (bad_district, bad_name, bad_qty):
        r = client.post("/api/farmers/register", json=payload)
        assert r.status_code == 400
        assert "error" in r.get_json()


def test_export_csv(client):
    client.post("/api/farmers/register", json={"farmer_name": "CSV Farmer",
                "district_code": "P03", "product_code": "NPS", "demand_qty": 4})
    r = client.get("/api/farmers/export.csv")
    assert r.status_code == 200
    assert r.mimetype == "text/csv"
    assert "farmer_id" in r.get_data(as_text=True)
