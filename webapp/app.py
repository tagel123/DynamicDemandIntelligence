"""Web wrapper serving the DDI pilot system over HTTP (Render / ZCode Sites deployment).

The container seeds the synthetic demo season at startup (webapp/seed.py); these
endpoints expose the results plus a farmer demand registry that the dashboard's
"Register farmer demand" button fills, and a district demand forecast derived
from the registry. The interface itself lives in webapp/page.py (config-driven
template). All data is SYNTHETIC - no EABC data is loaded.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import pandas as pd
from flask import Flask, Response, jsonify, render_template_string, request, send_file

from ddi.demo import run_demo
from webapp import farmers as fm
from webapp import forecast as fc
from webapp.page import PAGE, UI, UI_JS

DATA_DIR = Path(os.environ.get("DDI_DATA_DIR", "/tmp/ddi-data"))
SEASON = 2026

app = Flask(__name__)


def _read_text(name: str) -> str | None:
    p = DATA_DIR / name
    return p.read_text() if p.exists() else None


def _eval() -> dict:
    raw = _read_text("evaluation.json")
    return json.loads(raw) if raw else {}


def _known_districts() -> list[str]:
    p = DATA_DIR / "inputs" / "districts.csv"
    if p.exists():
        try:
            with p.open(newline="") as f:
                codes = [r["district_code"] for r in csv.DictReader(f)
                         if r.get("group") == "pilot" and r.get("district_code")]
            if codes:
                return codes
        except Exception:
            pass
    return fm.PILOT_DISTRICTS


def _known_products() -> list[str]:
    p = DATA_DIR / "inputs" / "products.csv"
    if p.exists():
        try:
            with p.open(newline="") as f:
                codes = [r["product_code"] for r in csv.DictReader(f) if r.get("product_code")]
            if codes:
                return codes
        except Exception:
            pass
    return fm.PRODUCTS


@app.get("/health")
def health():
    return "ok", 200


@app.route("/demo/run", methods=["POST", "GET"])
def demo_run():
    seed = request.args.get("seed", default=42, type=int)
    summary = run_demo(DATA_DIR, seed=seed)
    (DATA_DIR / "summary.txt").write_text(summary)
    return jsonify({"status": "ok", "seed": seed, "summary": summary.splitlines()})


@app.get("/")
def index():
    return Response(render_template_string(
        PAGE, season=SEASON, ev=_eval(), districts=_known_districts(),
        products=_known_products(), weeks=fm.PLANTING_WEEKS, channels=fm.CHANNELS,
        ui=UI, ui_js=UI_JS,
    ), mimetype="text/html")


@app.get("/api/summary")
def api_summary():
    s = _read_text("summary.txt")
    if not s:
        return Response("No run yet. POST /demo/run to execute the synthetic season.",
                        mimetype="text/plain")
    return Response(s, mimetype="text/plain")


@app.get("/api/eval")
def api_eval():
    ev = _eval()
    if not ev:
        return jsonify({"error": "no evaluation yet; POST /demo/run first"}), 404
    return jsonify(ev)


@app.get("/api/numbers")
def api_numbers():
    p = DATA_DIR / "tested_numbers.csv"
    if not p.exists():
        return jsonify({"error": "no run yet; POST /demo/run first"}), 404
    df = pd.read_csv(p)
    return jsonify(json.loads(df.to_json(orient="records")))


@app.get("/api/report")
def api_report():
    s = _read_text("weekly_report_week4.md")
    if not s:
        return Response("No report yet; POST /demo/run first.", mimetype="text/plain")
    return Response(s, mimetype="text/plain; charset=utf-8")


@app.get("/api/farmers")
def api_farmers():
    rows = fm.list_farmers()
    return jsonify({"stats": fm.stats(rows), "rows": rows})


@app.post("/api/farmers/register")
def api_register():
    payload = request.get_json(silent=True) or {}
    clean, error = fm.validate_registration(payload, _known_districts(), _known_products())
    if error:
        return jsonify({"error": error}), 400
    n = fm.count_rows() + 1
    clean["farmer_id"] = payload.get("farmer_id") or f"R-{n:04d}"
    fid = fm.insert_farmer(clean)
    row = fm.list_farmers()
    new = next((r for r in row if r["id"] == fid), clean)
    return jsonify({"ok": True, "id": fid, "farmer": new})


@app.get("/api/farmers/export.csv")
def api_farmers_csv():
    payload = fm.to_csv(fm.list_farmers())
    return Response(payload, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=farmer_demand.csv"})


@app.get("/api/forecast")
def api_forecast():
    hh = request.args.get("hh_per_district", default=fc.DEFAULT_HH_PER_DISTRICT, type=int)
    hh = min(max(hh, 100), 100_000)
    tested = fc.load_tested_numbers(DATA_DIR)
    return jsonify(fc.forecast(fm.list_farmers(), _known_districts(),
                               _known_products(), hh_per_district=hh, tested=tested))


@app.get("/worksheet")
def worksheet():
    p = DATA_DIR / "allocation_worksheet.xlsx"
    if not p.exists():
        return jsonify({"error": "no run yet; POST /demo/run first"}), 404
    return send_file(p, as_attachment=True, download_name="allocation_worksheet.xlsx")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
