"""Web wrapper serving the DDI pilot system over HTTP (Render deployment).

The container seeds the synthetic demo season at startup (webapp/seed.py); these
endpoints expose the results. All data is SYNTHETIC - no EABC data is loaded.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
from flask import Flask, Response, jsonify, render_template_string, request, send_file

from ddi.demo import run_demo

DATA_DIR = Path(os.environ.get("DDI_DATA_DIR", "/tmp/ddi-data"))
SEASON = 2026

app = Flask(__name__)


def _read_text(name: str) -> str | None:
    p = DATA_DIR / name
    return p.read_text() if p.exists() else None


def _eval() -> dict:
    raw = _read_text("evaluation.json")
    return json.loads(raw) if raw else {}


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DDI Pilot &mdash; District Demand Intelligence</title>
<style>
  :root { color-scheme: light; }
  body { margin: 0; background: #f5f3ef; color: #1a2330;
         font: 16px/1.55 -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  main { max-width: 900px; margin: 0 auto; padding: clamp(16px, 4vw, 40px); }
  h1 { font-size: clamp(1.4rem, 5vw, 2rem); margin: 0 0 4px; }
  h2 { font-size: 1.05rem; margin: 28px 0 10px; }
  .tag { color: #5a6b76; margin: 0 0 24px; }
  .accent { border-left: 4px solid #d4875a; padding-left: 12px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }
  .card { background: #fff; border: 1px solid #e3ddd5; border-radius: 10px; padding: 14px 16px; }
  .card .k { font-size: .78rem; text-transform: uppercase; letter-spacing: .04em; color: #8a6a55; }
  .card .v { font-size: 1.3rem; font-weight: 700; margin-top: 4px; }
  .card .s { font-size: .8rem; color: #5a6b76; margin-top: 2px; }
  table { width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e3ddd5;
          border-radius: 10px; overflow: hidden; font-size: .9rem; }
  th, td { text-align: left; padding: 9px 12px; border-top: 1px solid #eee7de; vertical-align: top; }
  th { background: #d4875a; color: #fff; border-top: none; }
  td code { background: #f4ede7; padding: 2px 6px; border-radius: 5px; white-space: nowrap; }
  footer { margin-top: 28px; color: #5a6b76; font-size: .82rem; }
  a { color: #b45f2f; }
</style>
</head>
<body>
<main>
  <h1>DDI Pilot &mdash; District Demand Intelligence</h1>
  <p class="tag accent">Season {{ season }} demo on <strong>synthetic data only</strong> &mdash; no EABC data loaded.</p>

  {% if ev %}
  <h2>Headline results</h2>
  <div class="grid">
    <div class="card"><div class="k">M1 coverage</div><div class="v">{{ "%.0f%%"|format(ev.m1_coverage * 100) }}</div>
      <div class="s">pilot district-products with a tested number</div></div>
    <div class="card"><div class="k">M2 stock-outs</div><div class="v">{{ "%.1f%%"|format(ev.m2_incidence.pilot * 100) }}</div>
      <div class="s">pilot &middot; control {{ "%.1f%%"|format(ev.m2_incidence.control * 100) }}</div></div>
    <div class="card"><div class="k">M2 effect</div><div class="v">{{ "%+.3f"|format(ev.m2_effect.effect) }}</div>
      <div class="s">90% CI {{ "%+.3f"|format(ev.m2_effect.ci90[0]) }} to {{ "%+.3f"|format(ev.m2_effect.ci90[1]) }}</div></div>
    <div class="card"><div class="k">M3 carryover</div><div class="v">{{ "%.2f"|format(ev.m3_carryover_ratio.pilot) }}</div>
      <div class="s">pilot &middot; control {{ "%.2f"|format(ev.m3_carryover_ratio.control) }}</div></div>
    <div class="card"><div class="k">WMAPE vs truth</div><div class="v">{{ "%.3f"|format(ev.truth_wmape.tested_p50) }}</div>
      <div class="s">tested P50 &middot; plan {{ "%.3f"|format(ev.truth_wmape.plan) }}</div></div>
    <div class="card"><div class="k">Positioning error</div><div class="v">{{ "{:,.0f}".format(ev.positioning_error_qty) }}</div>
      <div class="s">misplaced quintal-weeks (pilot)</div></div>
  </div>

  <h2>Backtest (rolling origin, WMAPE)</h2>
  <table><tr><th>Method</th><th>WMAPE</th><th>Bias</th></tr>
  {% for r in ev.m1_backtest %}
    <tr><td>{{ r.method }}</td><td>{{ "%.3f"|format(r.wmape) }}</td><td>{{ "%+.4f"|format(r.bias) }}</td></tr>
  {% endfor %}</table>
  {% else %}
  <p>No demo run found. <code>POST /demo/run</code> to execute the synthetic season.</p>
  {% endif %}

  <h2>API</h2>
  <table>
    <tr><th>Endpoint</th><th>Purpose</th></tr>
    <tr><td><code>GET /health</code></td><td>Liveness probe</td></tr>
    <tr><td><code>POST /demo/run?seed=42</code></td><td>Re-run the full synthetic season (S1&ndash;S11)</td></tr>
    <tr><td><code>GET /api/summary</code></td><td>Last run summary (text)</td></tr>
    <tr><td><code>GET /api/eval</code></td><td>Evaluation JSON (M1&ndash;M3, backtests, loads)</td></tr>
    <tr><td><code>GET /api/numbers</code></td><td>Tested demand numbers per district-product</td></tr>
    <tr><td><code>GET /api/report</code></td><td>Weekly monitoring report, week 4 (markdown)</td></tr>
    <tr><td><code>GET /worksheet</code></td><td>Allocation worksheet XLSX download</td></tr>
  </table>

  <footer>DDI Pilot &middot; KAMA Open Innovation Challenge EABC-01 &middot; container seeds the demo season at startup;
  on ephemeral hosts the store re-seeds after each restart.</footer>
</main>
</body>
</html>
"""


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
    return Response(render_template_string(PAGE, season=SEASON, ev=_eval()), mimetype="text/html")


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


@app.get("/worksheet")
def worksheet():
    p = DATA_DIR / "allocation_worksheet.xlsx"
    if not p.exists():
        return jsonify({"error": "no run yet; POST /demo/run first"}), 404
    return send_file(p, as_attachment=True, download_name="allocation_worksheet.xlsx")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
