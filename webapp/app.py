"""Web wrapper serving the DDI pilot system over HTTP (Render / ZCode Sites deployment).

The container seeds the synthetic demo season at startup (webapp/seed.py); these
endpoints expose the results plus a farmer demand registry that the dashboard's
"Register farmer demand" button fills. All data is SYNTHETIC - no EABC data is loaded.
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


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DDI Pilot &mdash; District Demand Intelligence</title>
<style>
  :root { color-scheme: light; --ink:#1a2330; --muted:#5a6b76; --line:#e3ddd5;
          --brand:#b45f2f; --accent:#d4875a; --bg:#f5f3ef; }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--ink);
         font: 16px/1.55 -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  main { max-width: 1000px; margin: 0 auto; padding: clamp(16px, 4vw, 40px); }
  h1 { font-size: clamp(1.4rem, 5vw, 2rem); margin: 0 0 4px; }
  h2 { font-size: 1.05rem; margin: 30px 0 10px; }
  .tag { color: var(--muted); margin: 0 0 20px; }
  .accent { border-left: 4px solid var(--accent); padding-left: 12px; }
  .rowflex { display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
             justify-content: space-between; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
  .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }
  .card { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .card .k { font-size: .74rem; text-transform: uppercase; letter-spacing: .05em; color: #8a6a55; }
  .card .v { font-size: 1.35rem; font-weight: 700; margin-top: 4px; }
  .card .s { font-size: .8rem; color: var(--muted); margin-top: 2px; }
  .chartcard h3 { margin: 0 0 8px; font-size: .92rem; }
  .chart-scroll { overflow-x: auto; }
  .chart-scroll svg { max-width: none; display: block; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
  .toolbar input[type="search"] { flex: 1 1 220px; padding: 9px 12px; border: 1px solid var(--line);
      border-radius: 8px; font-size: .95rem; background: #fff; }
  .btn { display: inline-block; padding: 10px 16px; border-radius: 8px; border: 1px solid var(--brand);
      background: var(--brand); color: #fff; font-weight: 600; font-size: .95rem; cursor: pointer;
      text-decoration: none; }
  .btn:hover { filter: brightness(1.08); }
  .btn.ghost { background: #fff; color: var(--brand); }
  .btn.small { padding: 7px 12px; font-size: .85rem; }
  .table-scroll { overflow-x: auto; border: 1px solid var(--line); border-radius: 10px; background: #fff; }
  table { width: 100%; border-collapse: collapse; font-size: .88rem; min-width: 760px; }
  th, td { text-align: left; padding: 9px 12px; border-top: 1px solid #eee7de; vertical-align: top;
           white-space: nowrap; }
  th { background: var(--accent); color: #fff; border-top: none; position: sticky; top: 0; }
  td code { background: #f4ede7; padding: 2px 6px; border-radius: 5px; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: .75rem;
           background: #eef4ee; color: #2e6b34; border: 1px solid #cfe3d1; }
  .modal-backdrop { position: fixed; inset: 0; background: rgba(26, 35, 48, .45); display: none;
      align-items: flex-start; justify-content: center; padding: 4vh 12px; z-index: 50; }
  .modal-backdrop.open { display: flex; }
  .modal { background: #fff; border-radius: 12px; width: 100%; max-width: 580px;
      max-height: 92vh; overflow-y: auto; padding: 20px; }
  .modal h2 { margin-top: 0; }
  .fgrid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .field { display: flex; flex-direction: column; gap: 4px; }
  .field.full { grid-column: 1 / -1; }
  .field label { font-size: .82rem; font-weight: 600; color: var(--muted); }
  .field input, .field select, .field textarea { padding: 9px 11px; border: 1px solid var(--line);
      border-radius: 8px; font: inherit; width: 100%; background: #fff; }
  .req::after { content: " *"; color: var(--brand); }
  #r-error { color: #a33; font-size: .88rem; margin: 8px 0 0; display: none; }
  #toast { position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%) translateY(20px);
      background: var(--ink); color: #fff; padding: 10px 18px; border-radius: 999px; font-size: .9rem;
      opacity: 0; pointer-events: none; transition: all .25s; z-index: 60; }
  #toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
  footer { margin-top: 30px; color: var(--muted); font-size: .82rem; }
  a { color: var(--brand); }
  @media (max-width: 560px) { .fgrid { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<main>
  <h1>DDI Pilot &mdash; District Demand Intelligence</h1>
  <p class="tag accent">Season {{ season }} demo on <strong>synthetic data only</strong> &mdash; no EABC data loaded.
     The farmer registry below collects demonstration demand for the pilot districts.</p>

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
  {% else %}
  <p>No demo run found. <code>POST /demo/run</code> to execute the synthetic season.</p>
  {% endif %}

  <div class="rowflex" style="margin-top:34px">
    <h2 style="margin:0">Farmer demand registry</h2>
    <button class="btn" id="open-register" type="button">+ Register farmer demand</button>
  </div>
  <div class="grid" style="margin-top:12px" id="farmer-stats">
    <div class="card"><div class="k">Farmers registered</div><div class="v" id="f-count">&ndash;</div>
      <div class="s">synthetic cohort + dashboard entries</div></div>
    <div class="card"><div class="k">Total demand</div><div class="v" id="f-total">&ndash;</div>
      <div class="s">quintals registered</div></div>
    <div class="card"><div class="k">Districts covered</div><div class="v" id="f-districts">&ndash;</div>
      <div class="s">of {{ districts|length }} pilot districts</div></div>
    <div class="card"><div class="k">Average demand</div><div class="v" id="f-avg">&ndash;</div>
      <div class="s">quintals per farmer</div></div>
    <div class="card"><div class="k">Land registered</div><div class="v" id="f-land">&ndash;</div>
      <div class="s">hectares cultivated, total</div></div>
    <div class="card"><div class="k">Average plot</div><div class="v" id="f-avg-land">&ndash;</div>
      <div class="s">hectares per farmer</div></div>
    <div class="card"><div class="k">Irrigated area</div><div class="v" id="f-irr">&ndash;</div>
      <div class="s">hectares reported irrigated</div></div>
    <div class="card"><div class="k">Application intensity</div><div class="v" id="f-intensity">&ndash;</div>
      <div class="s">quintals per hectare</div></div>
  </div>

  <div class="charts" style="margin-top:14px">
    <div class="card chartcard"><h3>Farmer demand by district (quintals)</h3>
      <div class="chart-scroll" id="c-district"></div></div>
    <div class="card chartcard"><h3>Demand by product (quintals)</h3>
      <div class="chart-scroll" id="c-product"></div></div>
    <div class="card chartcard"><h3>Stock-out incidence, pilot vs control (%)</h3>
      <div class="chart-scroll" id="c-stockouts"></div></div>
    <div class="card chartcard"><h3>Backtest WMAPE by forecast method</h3>
      <div class="chart-scroll" id="c-backtest"></div></div>
    <div class="card chartcard"><h3>Forecast demand by district (P50, quintals)</h3>
      <div class="chart-scroll" id="c-forecast"></div></div>
    <div class="card chartcard"><h3>Weekly uptake forecast (quintals)</h3>
      <div class="chart-scroll" id="c-weekly"></div></div>
  </div>

  <h2>Registry entries</h2>
  <div class="toolbar">
    <input type="search" id="search" placeholder="Search name, district, product, phone&hellip;" aria-label="Search registry">
    <a class="btn ghost small" href="/api/farmers/export.csv" download>Export CSV</a>
    <a class="btn ghost small" href="/api/farmers" target="_blank" rel="noopener">JSON</a>
  </div>
  <div class="table-scroll">
    <table id="registry">
      <thead><tr><th>ID</th><th>Farmer</th><th>Phone</th><th>District</th><th>Kebele</th>
        <th>Product</th><th>Demand (qtl)</th><th>Land (ha)</th><th>Irrigated (ha)</th>
        <th>Planting</th><th>Channel</th><th>Status</th><th>Registered</th></tr></thead>
      <tbody id="reg-body"></tbody>
    </table>
  </div>
  <p class="tag" id="reg-empty" style="display:none">No entries match the search.</p>

  <h2>Demand forecast (from registry)</h2>
  <p class="tag" style="margin-top:0" id="fc-note">Loading assumptions&hellip;</p>
  <div class="table-scroll">
    <table id="forecast">
      <thead><tr><th>District</th><th>Product</th><th>Registered (qtl)</th>
        <th>Expansion (qtl)</th><th>Land-based (qtl)</th><th>Forecast P50 (qtl)</th>
        <th>Engine tested (qtl)</th><th>P50 / engine</th></tr></thead>
      <tbody id="fc-body"></tbody>
    </table>
  </div>
  <p class="tag">The expansion method scales the registered sample to the district household
    estimate; the land method multiplies the estimated cultivated area by the observed
    application intensity (quintals per hectare). The forecast P50 is their average
    (land method only for districts without registrations). Engine tested numbers come
    from the DDI forecasting engine run (<code>tested_numbers.csv</code>).</p>

  <h2>API</h2>
  <table style="min-width:0">
    <tr><th>Endpoint</th><th>Purpose</th></tr>
    <tr><td><code>GET /health</code></td><td>Liveness probe</td></tr>
    <tr><td><code>POST /demo/run?seed=42</code></td><td>Re-run the full synthetic season (S1&ndash;S11)</td></tr>
    <tr><td><code>GET /api/farmers</code></td><td>Farmer registry: stats + rows (JSON)</td></tr>
    <tr><td><code>POST /api/farmers/register</code></td><td>Register farmer demand (JSON body, validated)</td></tr>
    <tr><td><code>GET /api/farmers/export.csv</code></td><td>Registry as CSV download</td></tr>
    <tr><td><code>GET /api/forecast</code></td><td>District demand forecast from the registry (JSON; <code>?hh_per_district=</code> adjusts the household assumption)</td></tr>
    <tr><td><code>GET /api/summary</code></td><td>Last run summary (text)</td></tr>
    <tr><td><code>GET /api/eval</code></td><td>Evaluation JSON (M1&ndash;M3, backtests, loads)</td></tr>
    <tr><td><code>GET /api/numbers</code></td><td>Tested demand numbers per district-product</td></tr>
    <tr><td><code>GET /api/report</code></td><td>Weekly monitoring report, week 4 (markdown)</td></tr>
    <tr><td><code>GET /worksheet</code></td><td>Allocation worksheet XLSX download</td></tr>
  </table>

  <footer>DDI Pilot &middot; KAMA Open Innovation Challenge EABC-01 &middot; seeds the demo season and a
  synthetic farmer cohort at startup; on ephemeral hosts the data re-seeds after each restart.
  Farmer registrations collected here are stored in the instance database; the district
  demand forecast derived from them uses demo household assumptions.</footer>
</main>

<div class="modal-backdrop" id="modal">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
    <h2 id="modal-title">Register farmer demand</h2>
    <p class="tag" style="margin-top:0">Pre-season demand capture for a single farmer. Entries are
      validated against the pilot district and product lists; land size feeds the
      district demand forecast below.</p>
    <form id="reg-form">
      <div class="fgrid">
        <div class="field"><label class="req" for="r-name">Farmer name</label>
          <input id="r-name" name="farmer_name" maxlength="120" required placeholder="e.g. Abebe Kebede"></div>
        <div class="field"><label for="r-phone">Phone</label>
          <input id="r-phone" name="phone" placeholder="+251 9xx xxx xxx"></div>
        <div class="field"><label class="req" for="r-district">District (woreda)</label>
          <select id="r-district" name="district_code" required></select></div>
        <div class="field"><label for="r-kebele">Kebele</label>
          <input id="r-kebele" name="kebele" maxlength="80" placeholder="e.g. Kebele 02"></div>
        <div class="field"><label class="req" for="r-product">Product</label>
          <select id="r-product" name="product_code" required></select></div>
        <div class="field"><label class="req" for="r-qty">Demand (quintals)</label>
          <input id="r-qty" name="demand_qty" type="number" min="0.5" max="1000" step="0.5" required placeholder="e.g. 12.5"></div>
        <div class="field"><label for="r-land">Land size (ha)</label>
          <input id="r-land" name="land_size_ha" type="number" min="0.25" max="50" step="0.25" placeholder="e.g. 1.5"></div>
        <div class="field"><label for="r-irr">Irrigated area (ha)</label>
          <input id="r-irr" name="land_irrigated_ha" type="number" min="0" step="0.25" placeholder="0 if rainfed"></div>
        <div class="field"><label for="r-week">Preferred planting week</label>
          <select id="r-week" name="planting_week"><option value="">Not set</option></select></div>
        <div class="field"><label for="r-channel">Capture channel</label>
          <select id="r-channel" name="channel"><option value="web">web</option></select></div>
        <div class="field full"><label for="r-notes">Notes</label>
          <textarea id="r-notes" name="notes" rows="2" maxlength="400" placeholder="Optional context"></textarea></div>
      </div>
      <p id="r-error"></p>
      <div class="rowflex" style="margin-top:16px; justify-content:flex-end">
        <button class="btn ghost" type="button" id="cancel-register">Cancel</button>
        <button class="btn" type="submit" id="save-register">Save registration</button>
      </div>
    </form>
  </div>
</div>
<div id="toast" role="status"></div>

<script>
const DISTRICTS = {{ districts|tojson }};
const PRODUCTS = {{ products|tojson }};
const WEEKS = {{ weeks|tojson }};
const CHANNELS = {{ channels|tojson }};
const EV = {{ ev|tojson }};

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g,
    c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function fmt(x, dec) {
  return Number(x).toLocaleString("en-US",
    dec == null ? {} : {minimumFractionDigits: dec, maximumFractionDigits: dec});
}
function barChart(labels, values, dec, slot) {
  slot = slot || 72;
  const max = Math.max(...values, 0.0001);
  const W = Math.max(labels.length * slot + 24, 240), H = 240, plot = 168, y0 = 10, bw = Math.min(44, slot - 24);
  let s = '<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H +
          '" viewBox="0 0 ' + W + " " + H + '" role="img">';
  s += '<line x1="8" y1="' + (y0 + plot) + '" x2="' + (W - 8) + '" y2="' + (y0 + plot) + '" stroke="#e3ddd5"/>';
  labels.forEach((lb, i) => {
    const h = Math.max(3, (values[i] / max) * (plot - 30));
    const x = 8 + i * slot + (slot - bw) / 2, y = y0 + plot - h;
    s += '<rect x="' + x + '" y="' + y + '" width="' + bw + '" height="' + h + '" rx="4" fill="#d4875a"></rect>';
    s += '<text x="' + (x + bw / 2) + '" y="' + (y - 5) + '" text-anchor="middle" font-size="11" fill="#1a2330">' +
         fmt(values[i], dec) + '</text>';
    s += '<text x="' + (x + bw / 2) + '" y="' + (y0 + plot + 14) + '" text-anchor="middle" font-size="10" fill="#5a6b76">' +
         esc(lb) + '</text>';
  });
  return s + '</svg>';
}
function drawCharts(st) {
  const d = st.by_district || {};
  document.getElementById("c-district").innerHTML =
    barChart(Object.keys(d), Object.keys(d).map(k => d[k]), 0, 68);
  const pr = st.by_product || {};
  const pl = Object.keys(pr);
  document.getElementById("c-product").innerHTML =
    barChart(pl, pl.map(k => pr[k].qty), 0, 96);
  if (EV && EV.m2_incidence) {
    document.getElementById("c-stockouts").innerHTML =
      barChart(["Pilot", "Control"], [EV.m2_incidence.pilot * 100, EV.m2_incidence.control * 100], 1, 96);
  }
  if (EV && EV.m1_backtest) {
    const names = {A: "Naive (A)", P: "Plan (P)", B: "Tested (B)"};
    document.getElementById("c-backtest").innerHTML =
      barChart(EV.m1_backtest.map(r => names[r.method] || r.method),
               EV.m1_backtest.map(r => r.wmape), 3, 100);
  }
}
function renderTable(rows, filter) {
  const body = document.getElementById("reg-body");
  const f = (filter || "").trim().toLowerCase();
  const view = rows.filter(r => !f || [r.farmer_id, r.farmer_name, r.phone, r.district_code,
    r.kebele, r.product_code, r.channel].join(" ").toLowerCase().includes(f));
  body.innerHTML = view.map(r =>
    "<tr><td><code>" + esc(r.farmer_id) + "</code></td>" +
    "<td>" + esc(r.farmer_name) + "</td>" +
    "<td>" + (r.phone ? esc(r.phone) : "&ndash;") + "</td>" +
    "<td>" + esc(r.district_code) + "</td>" +
    "<td>" + (r.kebele ? esc(r.kebele) : "&ndash;") + "</td>" +
    "<td>" + esc(r.product_code) + "</td>" +
    "<td>" + fmt(r.demand_qty, 1) + "</td>" +
    "<td>" + (r.land_size_ha ? fmt(r.land_size_ha, 2) : "&ndash;") + "</td>" +
    "<td>" + (r.land_irrigated_ha ? fmt(r.land_irrigated_ha, 2) : "&ndash;") + "</td>" +
    "<td>" + (r.planting_week ? esc(r.planting_week) : "&ndash;") + "</td>" +
    "<td>" + esc(r.channel || "web") + "</td>" +
    '<td><span class="badge">' + esc(r.status) + "</span></td>" +
    "<td>" + esc(String(r.registered_at || "").replace("T", " ")) + "</td></tr>").join("");
  document.getElementById("reg-empty").style.display = view.length ? "none" : "block";
}
function renderStats(st) {
  document.getElementById("f-count").textContent = fmt(st.count);
  document.getElementById("f-total").textContent = fmt(st.total_qty, 1);
  document.getElementById("f-districts").textContent = st.districts_covered;
  document.getElementById("f-avg").textContent = fmt(st.avg_qty, 1);
  document.getElementById("f-land").textContent = fmt(st.total_land_ha, 1);
  document.getElementById("f-avg-land").textContent = fmt(st.avg_land_ha, 2);
  document.getElementById("f-irr").textContent = fmt(st.irrigated_land_ha, 1);
  document.getElementById("f-intensity").textContent =
    st.intensity_qtl_per_ha == null ? "\u2013" : fmt(st.intensity_qtl_per_ha, 2);
}
function renderForecast(data) {
  document.getElementById("fc-note").textContent = data.assumptions.note +
    " Household estimate: " + fmt(data.assumptions.hh_per_district) + " per district.";
  const bd = data.by_district || [];
  document.getElementById("c-forecast").innerHTML =
    barChart(bd.map(d => d.district_code), bd.map(d => d.forecast_p50_qty || 0), 0, 68);
  const wk = data.weekly || [];
  document.getElementById("c-weekly").innerHTML =
    barChart(wk.map(w => w.week.replace("Week ", "W")), wk.map(w => w.projected_qty || 0), 0, 80);
  document.getElementById("fc-body").innerHTML = bd.map(d => d.products.map(pr =>
    "<tr><td>" + esc(d.district_code) + "</td>" +
    "<td>" + esc(pr.product_code) + "</td>" +
    "<td>" + fmt(pr.registered_qty, 1) + "</td>" +
    "<td>" + fmt(pr.projected_expansion_qty, 0) + "</td>" +
    "<td>" + (pr.projected_land_qty == null ? "&ndash;" : fmt(pr.projected_land_qty, 0)) + "</td>" +
    "<td><strong>" + fmt(pr.forecast_p50_qty, 0) + "</strong></td>" +
    "<td>" + (pr.engine_tested_qty == null ? "&ndash;" : fmt(pr.engine_tested_qty, 0)) + "</td>" +
    "<td>" + (pr.ratio_to_engine == null ? "&ndash;" : fmt(pr.ratio_to_engine, 2)) + "</td></tr>"
  ).join("")).join("");
}
async function loadForecast() {
  const res = await fetch("/api/forecast");
  renderForecast(await res.json());
}
async function load() {
  const res = await fetch("/api/farmers");
  const data = await res.json();
  renderStats(data.stats);
  renderTable(data.rows, document.getElementById("search").value);
  drawCharts(data.stats);
  loadForecast();
}
const modal = document.getElementById("modal");
function fillSelect(id, values, placeholder) {
  const sel = document.getElementById(id);
  sel.innerHTML = (placeholder ? '<option value="">' + esc(placeholder) + "</option>" : "") +
    values.map(v => '<option value="' + esc(v) + '">' + esc(v) + "</option>").join("");
}
function openModal() {
  fillSelect("r-district", DISTRICTS);
  fillSelect("r-product", PRODUCTS);
  fillSelect("r-week", WEEKS, "Not set");
  fillSelect("r-channel", CHANNELS);
  document.getElementById("r-error").style.display = "none";
  modal.classList.add("open");
  document.getElementById("r-name").focus();
}
document.getElementById("open-register").addEventListener("click", openModal);
document.getElementById("cancel-register").addEventListener("click", () => modal.classList.remove("open"));
modal.addEventListener("click", e => { if (e.target === modal) modal.classList.remove("open"); });
function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 2600);
}
document.getElementById("reg-form").addEventListener("submit", async e => {
  e.preventDefault();
  const err = document.getElementById("r-error");
  err.style.display = "none";
  const form = e.target;
  const payload = Object.fromEntries(new FormData(form).entries());
  const land = parseFloat(payload.land_size_ha), irr = parseFloat(payload.land_irrigated_ha);
  if (!isNaN(land) && !isNaN(irr) && irr > land) {
    err.textContent = "Irrigated area cannot exceed total land size.";
    err.style.display = "block";
    return;
  }
  try {
    const res = await fetch("/api/farmers/register", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) { err.textContent = data.error || "Registration failed."; err.style.display = "block"; return; }
    form.reset();
    modal.classList.remove("open");
    toast("Farmer demand registered: " + data.farmer.farmer_id);
    load();
  } catch (ex) {
    err.textContent = "Network error: " + ex;
    err.style.display = "block";
  }
});
document.getElementById("search").addEventListener("input", async e => {
  const res = await fetch("/api/farmers");
  const data = await res.json();
  renderTable(data.rows, e.target.value);
});
load();
</script>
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
    return Response(render_template_string(
        PAGE, season=SEASON, ev=_eval(), districts=_known_districts(),
        products=_known_products(), weeks=fm.PLANTING_WEEKS, channels=fm.CHANNELS,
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
