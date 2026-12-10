"""Dashboard interface: UI configuration and the page template.

Everything visible is driven by the config dicts below (sections, endpoints,
stat cards, table columns, chart palette) - the template and the client-side
renderer only consume config, so adding a column, card, endpoint or menu item
is a one-line change here. All data stays SYNTHETIC - no EABC data is loaded.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# UI configuration (single source of truth for the interface)
# ---------------------------------------------------------------------------

THEME = {
    "palette": ["#0f766e", "#d97706", "#475569", "#94a3b8", "#0369a1", "#b91c1c"],
}

SECTIONS = [
    {"id": "overview", "label": "Overview"},
    {"id": "registry", "label": "Farmer registry"},
    {"id": "forecast", "label": "Demand forecast"},
    {"id": "api", "label": "API"},
]

# Server-rendered config (nav menu); the rest reaches the client via UI_JS.
UI = {"sections": SECTIONS}

ENDPOINTS = [
    {"method": "GET", "path": "/health", "desc": "Liveness probe"},
    {"method": "POST", "path": "/demo/run?seed=42", "desc": "Re-run the full synthetic season (S1-S11)"},
    {"method": "GET", "path": "/api/farmers", "desc": "Farmer registry: stats + rows (JSON)"},
    {"method": "POST", "path": "/api/farmers/register", "desc": "Register farmer demand (JSON body, validated)"},
    {"method": "GET", "path": "/api/farmers/export.csv", "desc": "Registry as CSV download"},
    {"method": "GET", "path": "/api/forecast", "desc": "District demand forecast from the registry; ?hh_per_district= adjusts the household assumption"},
    {"method": "GET", "path": "/api/summary", "desc": "Last run summary (text)"},
    {"method": "GET", "path": "/api/eval", "desc": "Evaluation JSON (M1-M3, backtests, loads)"},
    {"method": "GET", "path": "/api/numbers", "desc": "Tested demand numbers per district-product"},
    {"method": "GET", "path": "/api/report", "desc": "Weekly monitoring report, week 4 (markdown)"},
    {"method": "GET", "path": "/worksheet", "desc": "Allocation worksheet XLSX download"},
]

STAT_CARDS = [
    {"key": "count", "label": "Farmers registered", "sub": "cohort + dashboard entries", "dec": 0},
    {"key": "total_qty", "label": "Total demand", "sub": "quintals registered", "dec": 1},
    {"key": "districts_covered", "label": "Districts covered", "sub": "pilot districts with demand", "dec": 0},
    {"key": "avg_qty", "label": "Average demand", "sub": "quintals per farmer", "dec": 1},
    {"key": "total_land_ha", "label": "Land registered", "sub": "hectares cultivated, total", "dec": 1},
    {"key": "avg_land_ha", "label": "Average plot", "sub": "hectares per farmer", "dec": 2},
    {"key": "irrigated_land_ha", "label": "Irrigated area", "sub": "hectares reported irrigated", "dec": 1},
    {"key": "intensity_qtl_per_ha", "label": "Application intensity", "sub": "quintals per hectare", "dec": 2},
]

REG_COLUMNS = [
    {"key": "farmer_id", "label": "ID", "type": "code"},
    {"key": "farmer_name", "label": "Farmer"},
    {"key": "phone", "label": "Phone"},
    {"key": "district_code", "label": "District"},
    {"key": "kebele", "label": "Kebele"},
    {"key": "product_code", "label": "Product", "type": "product"},
    {"key": "demand_qty", "label": "Demand (qtl)", "num": 1},
    {"key": "land_size_ha", "label": "Land (ha)", "num": 2},
    {"key": "land_irrigated_ha", "label": "Irrigated (ha)", "num": 2},
    {"key": "planting_week", "label": "Planting"},
    {"key": "channel", "label": "Channel", "type": "channel"},
    {"key": "status", "label": "Status", "type": "status"},
    {"key": "registered_at", "label": "Registered", "type": "ts"},
]

FC_COLUMNS = [
    {"key": "district", "label": "District"},
    {"key": "product", "label": "Product", "type": "product"},
    {"key": "registered_qty", "label": "Registered (qtl)", "num": 1},
    {"key": "projected_expansion_qty", "label": "Expansion (qtl)", "num": 0},
    {"key": "projected_land_qty", "label": "Land-based (qtl)", "num": 0},
    {"key": "forecast_p50_qty", "label": "Forecast P50 (qtl)", "num": 0, "strong": True},
    {"key": "engine_tested_qty", "label": "Engine tested (qtl)", "num": 0},
    {"key": "ratio_to_engine", "label": "P50 / engine", "num": 2},
]

CHARTS = {
    "overview": [
        {"id": "stockouts", "title": "Stock-out incidence, pilot vs control (%)", "color": 2, "dec": 1, "slot": 96},
        {"id": "backtest", "title": "Backtest WMAPE by forecast method", "color": 4, "dec": 3, "slot": 110},
    ],
    "registry": [
        {"id": "district", "title": "Farmer demand by district (quintals)", "color": 0, "dec": 0, "slot": 68},
        {"id": "product", "title": "Demand by product (quintals)", "color": 1, "dec": 0, "slot": 96},
    ],
    "forecast": [
        {"id": "forecast", "title": "Forecast demand by district (P50, quintals)", "color": 0, "dec": 0, "slot": 68},
        {"id": "weekly", "title": "Weekly uptake forecast (quintals)", "color": 1, "dec": 0, "slot": 80},
    ],
}

HH_OPTIONS = [1000, 2500, 5000, 10000, 20000]
HH_DEFAULT = 5000

# Config consumed by the client-side renderer (injected as JSON into the page).
UI_JS = {
    "palette": THEME["palette"],
    "sections": SECTIONS,
    "endpoints": ENDPOINTS,
    "stat_cards": STAT_CARDS,
    "reg_columns": REG_COLUMNS,
    "fc_columns": FC_COLUMNS,
    "charts": CHARTS,
    "hh_options": HH_OPTIONS,
    "hh_default": HH_DEFAULT,
}

# ---------------------------------------------------------------------------
# Page template
# ---------------------------------------------------------------------------

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DDI Pilot &mdash; District Demand Intelligence</title>
<style>
  :root {
    color-scheme: light;
    --bg:#f4f6f4; --surface:#ffffff; --ink:#16211b; --muted:#5d6b62; --line:#e3e8e3;
    --brand:#0f766e; --brand-strong:#0b5d56; --brand-soft:#eaf4f2; --accent:#d97706;
    --accent-soft:#fdf1e0; --header-bg:#14201a; --header-ink:#e9efe9; --header-muted:#9fb3a6;
    --ok:#15803d; --ok-soft:#e8f5ec; --info:#0369a1; --warn:#b45309; --warn-soft:#fdf1e0;
    --danger:#b91c1c; --danger-soft:#fbeaea; --chip-ink:#334155; --chip-soft:#eef2f6;
    --radius:12px; --radius-sm:9px;
    --shadow:0 1px 2px rgba(20,32,26,.05), 0 10px 30px -18px rgba(20,32,26,.25);
    --ring:0 0 0 3px rgba(15,118,110,.22);
    --font:-apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body { margin:0; background:var(--bg); color:var(--ink);
         font: 16px/1.55 var(--font); -webkit-font-smoothing: antialiased; }
  a { color: var(--brand); }

  /* ---------- header ---------- */
  header.top { position:sticky; top:0; z-index:40; background:var(--header-bg); color:var(--header-ink);
               box-shadow:0 2px 12px rgba(20,32,26,.28); }
  .topbar { max-width:1080px; margin:0 auto; padding:10px clamp(14px,3vw,28px);
            display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
  .brand { display:flex; align-items:center; gap:10px; font-weight:700; letter-spacing:.01em; }
  .brand .dot { width:13px; height:13px; border-radius:4px;
                background:linear-gradient(135deg,#2dd4bf,#0f766e);
                box-shadow:0 0 0 3px rgba(45,212,191,.18); }
  .season { background:rgba(255,255,255,.08); border:1px solid rgba(255,255,255,.16);
            color:var(--header-muted); padding:3px 11px; border-radius:999px;
            font-size:.72rem; font-weight:600; letter-spacing:.05em; }
  .spacer { flex:1 1 auto; }

  /* ---------- buttons: every control is interactive ---------- */
  .btn { position:relative; display:inline-flex; align-items:center; gap:8px; padding:9px 16px;
         border-radius:10px; border:1px solid transparent; background:var(--brand); color:#fff;
         font:inherit; font-weight:600; font-size:.92rem; cursor:pointer; text-decoration:none;
         transition:transform .15s ease, box-shadow .15s ease, background .15s ease, border-color .15s ease; }
  .btn:hover { background:var(--brand-strong); transform:translateY(-1px);
               box-shadow:0 6px 16px -6px rgba(15,118,110,.55); }
  .btn:active { transform:translateY(0) scale(.98); box-shadow:none; }
  .btn:focus-visible { outline:none; box-shadow:var(--ring); }
  .btn:disabled { opacity:.55; cursor:not-allowed; transform:none; box-shadow:none; }
  .btn.ghost { background:var(--surface); color:var(--brand); border-color:rgba(15,118,110,.45); }
  .btn.ghost:hover { background:var(--brand-soft); }
  .btn.small { padding:7px 12px; font-size:.84rem; border-radius:var(--radius-sm); }
  .btn.on-dark { background:rgba(255,255,255,.08); color:var(--header-ink);
                 border-color:rgba(255,255,255,.22); }
  .btn.on-dark:hover { background:rgba(255,255,255,.16); box-shadow:none; }
  .btn.loading { pointer-events:none; }
  .btn.loading::after { content:""; width:14px; height:14px; border-radius:50%; flex:none;
                        border:2px solid rgba(255,255,255,.4); border-top-color:#fff;
                        animation:spin .7s linear infinite; }
  .btn.ghost.loading::after { border-color:rgba(15,118,110,.3); border-top-color:var(--brand); }
  @keyframes spin { to { transform:rotate(360deg); } }
  .caret { width:7px; height:7px; border-right:1.7px solid currentColor; border-bottom:1.7px solid currentColor;
           transform:rotate(45deg) translate(-1px,-1px); display:inline-block; flex:none; }

  /* ---------- dropdown menu ---------- */
  .menu { position:relative; }
  .menu-panel { position:absolute; right:0; top:calc(100% + 8px); min-width:236px; background:var(--surface);
                color:var(--ink); border:1px solid var(--line); border-radius:12px; box-shadow:var(--shadow);
                padding:6px; display:none; z-index:70; }
  .menu.open .menu-panel { display:block; animation:pop .16s ease; }
  @keyframes pop { from { opacity:0; transform:translateY(-4px); } to { opacity:1; transform:none; } }
  .menu-panel .mi { display:flex; width:100%; align-items:center; gap:10px; padding:9px 12px; border:0;
                    background:none; border-radius:8px; font:inherit; font-size:.9rem; color:var(--ink);
                    cursor:pointer; text-decoration:none; transition:background .12s ease; }
  .menu-panel .mi:hover { background:var(--brand-soft); }
  .menu-panel .mi:focus-visible { outline:none; box-shadow:var(--ring); }
  .menu-label { padding:7px 12px 3px; font-size:.68rem; text-transform:uppercase; letter-spacing:.09em;
                color:var(--muted); font-weight:700; }
  .menu-sep { height:1px; background:var(--line); margin:6px 4px; }

  /* ---------- layout ---------- */
  main { max-width:1080px; margin:0 auto; padding:0 clamp(14px,3vw,28px) clamp(18px,3.5vw,36px); }
  section { margin-top:clamp(30px,5vw,46px); scroll-margin-top:78px; }
  .overline { font-size:.72rem; font-weight:700; text-transform:uppercase; letter-spacing:.13em; color:var(--brand); }
  h1 { font-size:clamp(1.5rem,4.5vw,2.1rem); margin:6px 0 0; letter-spacing:-.02em; }
  h2 { font-size:clamp(1.15rem,2.4vw,1.4rem); margin:4px 0 6px; letter-spacing:-.01em; }
  h3.subhead { font-size:.95rem; margin:26px 0 10px; }
  .sec-head { margin-bottom:16px; }
  .sec-head p { margin:0; color:var(--muted); font-size:.92rem; max-width:72ch; }
  .notice { background:var(--accent-soft);
            border:1px solid #f0d9b4; color:#7c4a03; border-radius:12px; padding:12px 16px;
            font-size:.88rem; margin-top:16px; }
  .tag { color:var(--muted); font-size:.86rem; }

  /* ---------- cards ---------- */
  .grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(160px, 1fr)); gap:12px; }
  .charts { display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:12px; }
  .card { background:var(--surface); border:1px solid var(--line); border-radius:var(--radius);
          padding:16px; box-shadow:var(--shadow);
          transition:transform .18s ease, box-shadow .18s ease; }
  .card:hover { transform:translateY(-2px);
                box-shadow:0 2px 4px rgba(20,32,26,.06), 0 14px 34px -16px rgba(20,32,26,.32); }
  .card .k { font-size:.71rem; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); font-weight:600; }
  .card .v { font-size:1.45rem; font-weight:750; margin-top:6px; letter-spacing:-.02em; }
  .card .s { font-size:.78rem; color:var(--muted); margin-top:3px; }
  .chartcard h3 { margin:0 0 10px; font-size:.9rem; font-weight:650; }
  .chart-scroll { overflow-x:auto; }
  .chart-scroll svg { max-width:none; display:block; }

  /* ---------- toolbar + inputs ---------- */
  .toolbar { display:flex; flex-wrap:wrap; gap:8px; margin:14px 0; align-items:center; }
  .toolbar input[type="search"] { flex:1 1 210px; padding:10px 14px; border:1px solid var(--line);
      border-radius:10px; font:inherit; font-size:.92rem; background:var(--surface);
      transition:border-color .15s ease, box-shadow .15s ease; }
  .toolbar input[type="search"]:focus { outline:none; border-color:var(--brand); box-shadow:var(--ring); }
  .select { position:relative; display:inline-flex; align-items:center; }
  .select select { appearance:none; -webkit-appearance:none; padding:9px 32px 9px 13px;
      border:1px solid var(--line); border-radius:10px; background:var(--surface); font:inherit;
      font-size:.88rem; color:var(--ink); cursor:pointer;
      transition:border-color .15s ease, box-shadow .15s ease; }
  .select select:hover { border-color:#c6d1c9; }
  .select select:focus { outline:none; border-color:var(--brand); box-shadow:var(--ring); }
  .select::after { content:""; position:absolute; right:13px; top:calc(50% - 4px); width:7px; height:7px;
      border-right:1.6px solid var(--muted); border-bottom:1.6px solid var(--muted);
      transform:rotate(45deg); pointer-events:none; }

  /* ---------- tables ---------- */
  .table-scroll { overflow-x:auto; border:1px solid var(--line); border-radius:var(--radius);
                  background:var(--surface); box-shadow:var(--shadow); }
  table { width:100%; border-collapse:collapse; font-size:.87rem; min-width:760px; }
  table.narrow { min-width:0; }
  th, td { text-align:left; padding:10px 14px; border-top:1px solid var(--line); white-space:nowrap;
           vertical-align:top; }
  thead th { background:#eef3ef; color:var(--ink); border-top:none; font-size:.71rem;
             text-transform:uppercase; letter-spacing:.06em; position:sticky; top:0; }
  tbody tr { transition:background .12s ease; }
  tbody tr:hover { background:#f6faf7; }
  td code { background:var(--chip-soft); padding:2px 7px; border-radius:6px; font-size:.82rem; }
  .m { font-weight:700; letter-spacing:.02em; }
  .m.get { color:var(--brand); } .m.post { color:var(--accent); }

  /* ---------- chips + badges (status color coding) ---------- */
  .chip { display:inline-block; padding:2px 9px; border-radius:999px; font-size:.74rem; font-weight:600; }
  .chip.product-NPS { background:var(--brand-soft); color:var(--brand-strong); }
  .chip.product-UREA { background:var(--warn-soft); color:var(--warn); }
  .chip.channel { background:var(--chip-soft); color:var(--chip-ink); }
  .badge { display:inline-block; padding:2px 9px; border-radius:999px; font-size:.74rem; font-weight:600;
           background:var(--ok-soft); color:var(--ok); border:1px solid rgba(21,128,61,.25); }
  .badge.pending { background:var(--warn-soft); color:var(--warn); border-color:rgba(180,83,9,.25); }
  .badge.cancelled { background:var(--danger-soft); color:var(--danger); border-color:rgba(185,28,28,.25); }

  /* ---------- modal ---------- */
  .modal-backdrop { position:fixed; inset:0; background:rgba(16,26,21,.5); backdrop-filter:blur(2px);
      display:none; align-items:flex-start; justify-content:center; padding:5vh 14px; z-index:80; }
  .modal-backdrop.open { display:flex; animation:fade .18s ease; }
  @keyframes fade { from { opacity:0; } to { opacity:1; } }
  .modal { background:var(--surface); border-radius:16px; width:100%; max-width:600px; max-height:90vh;
      overflow-y:auto; padding:24px; box-shadow:0 24px 60px -20px rgba(20,32,26,.5); animation:pop .2s ease; }
  .modal h2 { margin-top:0; }
  .fgrid { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  .field { display:flex; flex-direction:column; gap:4px; }
  .field.full { grid-column:1 / -1; }
  .field label { font-size:.8rem; font-weight:600; color:var(--muted); }
  .field input, .field select, .field textarea { padding:9px 11px; border:1px solid var(--line);
      border-radius:var(--radius-sm); font:inherit; width:100%; background:var(--surface);
      transition:border-color .15s ease, box-shadow .15s ease; }
  .field input:focus, .field select:focus, .field textarea:focus { outline:none;
      border-color:var(--brand); box-shadow:var(--ring); }
  .req::after { content:" *"; color:var(--accent); }
  #r-error { color:var(--danger); font-size:.88rem; margin:8px 0 0; display:none; }

  /* ---------- toast ---------- */
  #toast { position:fixed; left:50%; bottom:26px; transform:translateX(-50%) translateY(16px);
      background:var(--ink); color:#fff; padding:11px 20px; border-radius:999px; font-size:.88rem;
      opacity:0; pointer-events:none; transition:all .28s ease; z-index:90; box-shadow:var(--shadow); }
  #toast.show { opacity:1; transform:translateX(-50%) translateY(0); }

  footer { margin-top:44px; padding-top:18px; border-top:1px solid var(--line);
           color:var(--muted); font-size:.82rem; }
  @media (prefers-reduced-motion: reduce) {
    * { animation:none !important; transition:none !important; }
    html { scroll-behavior:auto; }
  }
  @media (max-width: 640px) {
    .fgrid { grid-template-columns:1fr; }
    .season { display:none; }
    .btn { font-size:.88rem; }
  }
</style>
</head>
<body>
<header class="top">
  <div class="topbar">
    <div class="brand"><span class="dot"></span><span>DDI Pilot</span>
      <small class="season">SEASON {{ season }} &middot; SYNTHETIC</small></div>
    <span class="spacer"></span>
    <div class="menu" id="nav-menu">
      <button class="btn on-dark small" id="menu-btn" type="button" aria-haspopup="true"
              aria-expanded="false" aria-controls="menu-panel">Menu <span class="caret"></span></button>
      <div class="menu-panel" id="menu-panel" role="menu" aria-label="Dashboard menu">
        <div class="menu-label">Sections</div>
        {% for s in ui.sections %}<a class="mi" role="menuitem" href="#{{ s.id }}">{{ s.label }}</a>{% endfor %}
        <div class="menu-sep"></div>
        <div class="menu-label">Actions</div>
        <button class="mi" type="button" id="menu-register">+ Register farmer demand</button>
        <button class="mi" type="button" id="menu-rerun">Re-run demo season</button>
        <a class="mi" role="menuitem" href="/api/farmers/export.csv" download>Export registry CSV</a>
      </div>
    </div>
    <button class="btn" id="open-register" type="button">+ Register farmer demand</button>
  </div>
</header>

<main>
  <div style="margin-top:clamp(22px,4vw,36px)">
    <span class="overline">District Demand Intelligence</span>
    <h1>Season {{ season }} pilot dashboard</h1>
    <div class="notice">All figures are <strong>synthetic</strong> &mdash; no EABC data is loaded.
      The farmer registry collects demonstration demand (with cultivated land size) and feeds
      the district demand forecast below.</div>
  </div>

  <section id="overview">
    <div class="sec-head"><span class="overline">Season results</span>
      <h2>Headline metrics</h2>
      <p>Evaluation of the synthetic season (M1&ndash;M3), backtests against ground truth and
        allocation positioning, per the pilot implementation plan.</p></div>
    {% if ev %}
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
    <div class="charts" style="margin-top:12px" id="charts-overview"></div>
    {% else %}
    <p class="tag">No demo run found. Use <em>Menu &rarr; Re-run demo season</em> or
      <code>POST /demo/run</code> to execute the synthetic season.</p>
    {% endif %}
  </section>

  <section id="registry">
    <div class="sec-head"><span class="overline">Capture</span>
      <h2>Farmer demand registry</h2>
      <p>Pre-season registrations with cultivated land size and irrigated area &mdash; the base
        for the stats, charts and district forecast on this page.</p></div>
    <div class="grid" id="stat-cards"></div>
    <div class="charts" style="margin-top:12px" id="charts-registry"></div>
    <h3 class="subhead">Registry entries</h3>
    <div class="toolbar">
      <input type="search" id="search" placeholder="Search name, district, product, phone&hellip;"
             aria-label="Search registry">
      <label class="select"><select id="f-district" aria-label="Filter by district"></select></label>
      <label class="select"><select id="f-product" aria-label="Filter by product"></select></label>
      <button class="btn ghost small" id="refresh" type="button" title="Reload data from the server">Refresh</button>
      <a class="btn ghost small" href="/api/farmers/export.csv" download title="Download the registry as CSV">Export CSV</a>
      <a class="btn ghost small" href="/api/farmers" target="_blank" rel="noopener" title="Raw registry JSON">JSON</a>
    </div>
    <div class="table-scroll">
      <table id="registry">
        <thead id="reg-head"></thead>
        <tbody id="reg-body"></tbody>
      </table>
    </div>
    <p class="tag" id="reg-empty" style="display:none">No entries match the current filters.</p>
    <p class="tag" id="reg-count" style="margin-top:8px"></p>
  </section>

  <section id="forecast">
    <div class="sec-head"><span class="overline">Projection</span>
      <h2>Demand forecast (from registry)</h2>
      <p>Bottom-up district forecast: sample expansion and land-based intensity averaged into a
        P50 per district-product, with weekly uptake and the engine&rsquo;s tested numbers for
        comparison.</p></div>
    <div class="toolbar">
      <label class="select" title="Farming households assumed per pilot district">
        <select id="f-hh" aria-label="Households per district"></select></label>
      <span class="tag" id="fc-note">Loading assumptions&hellip;</span>
    </div>
    <div class="charts" id="charts-forecast"></div>
    <div class="table-scroll" style="margin-top:12px">
      <table id="forecast">
        <thead id="fc-head"></thead>
        <tbody id="fc-body"></tbody>
      </table>
    </div>
    <p class="tag" style="margin-top:10px">The expansion method scales the registered sample to the
      district household estimate; the land method multiplies the estimated cultivated area by the
      observed application intensity (quintals per hectare). Districts without registrations use
      the land method only. Engine tested numbers come from the DDI forecasting engine run
      (<code>tested_numbers.csv</code>).</p>
  </section>

  <section id="api">
    <div class="sec-head"><span class="overline">Developers</span>
      <h2>API</h2>
      <p>Every endpoint below is live on this instance; responses are JSON unless noted.</p></div>
    <div class="table-scroll"><table class="narrow" id="api-table"></table></div>
  </section>

  <footer>DDI Pilot &middot; KAMA Open Innovation Challenge EABC-01 &middot; seeds the demo season and a
  synthetic farmer cohort at startup; on ephemeral hosts the data re-seeds after each restart.
  Farmer registrations collected here are stored in the instance database; the district demand
  forecast derived from them uses demo household assumptions.</footer>
</main>

<div class="modal-backdrop" id="modal">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
    <h2 id="modal-title">Register farmer demand</h2>
    <p class="tag" style="margin-top:0">Pre-season demand capture for a single farmer. Entries are
      validated against the pilot district and product lists; land size feeds the district
      demand forecast below.</p>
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
      <div style="margin-top:16px; display:flex; gap:10px; justify-content:flex-end">
        <button class="btn ghost" type="button" id="cancel-register">Cancel</button>
        <button class="btn" type="submit" id="save-register">Save registration</button>
      </div>
    </form>
  </div>
</div>
<div id="toast" role="status" aria-live="polite"></div>

<script>
const UI = {{ ui_js|tojson }};
const DISTRICTS = {{ districts|tojson }};
const PRODUCTS = {{ products|tojson }};
const WEEKS = {{ weeks|tojson }};
const CHANNELS = {{ channels|tojson }};
const EV = {{ ev|tojson }};

const STAT_CARDS = UI.stat_cards;
const REG_COLUMNS = UI.reg_columns;
const FC_COLUMNS = UI.fc_columns;
const CHARTS = UI.charts;
const PALETTE = UI.palette;

let ROWS = null, STATS = null, FC = null;
const filters = { q: "", district: "", product: "" };

/* ---------- helpers ---------- */
function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g,
    c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function fmt(x, dec) {
  return Number(x).toLocaleString("en-US",
    dec == null ? {} : {minimumFractionDigits: dec, maximumFractionDigits: dec});
}
function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove("show"), 2600);
}

/* ---------- svg bar chart (colors from UI.palette) ---------- */
function barChart(labels, values, dec, color, slot) {
  slot = slot || 72;
  color = color || PALETTE[0];
  const max = Math.max.apply(null, values.concat(0.0001));
  const W = Math.max(labels.length * slot + 24, 240), H = 240, plot = 168, y0 = 10,
        bw = Math.min(44, slot - 24);
  let s = '<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H +
          '" viewBox="0 0 ' + W + " " + H + '" role="img">';
  s += '<line x1="8" y1="' + (y0 + plot) + '" x2="' + (W - 8) + '" y2="' + (y0 + plot) +
       '" stroke="#dfe6df"/>';
  labels.forEach((lb, i) => {
    const h = Math.max(3, (values[i] / max) * (plot - 30));
    const x = 8 + i * slot + (slot - bw) / 2, y = y0 + plot - h;
    s += '<rect x="' + x + '" y="' + y + '" width="' + bw + '" height="' + h + '" rx="4" fill="' +
         color + '"></rect>';
    s += '<text x="' + (x + bw / 2) + '" y="' + (y - 5) + '" text-anchor="middle" font-size="11" fill="#16211b">' +
         fmt(values[i], dec) + '</text>';
    s += '<text x="' + (x + bw / 2) + '" y="' + (y0 + plot + 14) + '" text-anchor="middle" font-size="10" fill="#5d6b62">' +
         esc(lb) + '</text>';
  });
  return s + '</svg>';
}

/* ---------- chart cards + series, all from config ---------- */
function renderChartCards() {
  for (const gid of Object.keys(CHARTS)) {
    const host = document.getElementById("charts-" + gid);
    if (!host) continue;
    host.innerHTML = CHARTS[gid].map(c =>
      '<div class="card chartcard"><h3>' + esc(c.title) +
      '</h3><div class="chart-scroll" id="c-' + c.id + '"></div></div>').join("");
  }
}
const CHART_BUILDERS = {
  district: () => { const d = (STATS || {}).by_district || {};
    return { labels: Object.keys(d), values: Object.keys(d).map(k => d[k]) }; },
  product: () => { const p = (STATS || {}).by_product || {}; const ks = Object.keys(p);
    return { labels: ks, values: ks.map(k => p[k].qty) }; },
  stockouts: () => (EV && EV.m2_incidence)
    ? { labels: ["Pilot", "Control"], values: [EV.m2_incidence.pilot * 100, EV.m2_incidence.control * 100] }
    : null,
  backtest: () => {
    if (!(EV && EV.m1_backtest)) return null;
    const names = { A: "Naive (A)", P: "Plan (P)", B: "Tested (B)" };
    return { labels: EV.m1_backtest.map(r => names[r.method] || r.method),
             values: EV.m1_backtest.map(r => r.wmape) };
  },
  forecast: () => FC
    ? { labels: FC.by_district.map(d => d.district_code), values: FC.by_district.map(d => d.forecast_p50_qty || 0) }
    : null,
  weekly: () => FC
    ? { labels: FC.weekly.map(w => w.week.replace("Week ", "W")), values: FC.weekly.map(w => w.projected_qty || 0) }
    : null,
};
function drawCharts() {
  for (const gid of Object.keys(CHARTS)) for (const c of CHARTS[gid]) {
    const el = document.getElementById("c-" + c.id);
    if (!el) continue;
    const s = CHART_BUILDERS[c.id]();
    el.innerHTML = s ? barChart(s.labels, s.values, c.dec, PALETTE[c.color], c.slot) : "";
  }
}

/* ---------- stat cards from config ---------- */
function renderStats(st) {
  document.getElementById("stat-cards").innerHTML = STAT_CARDS.map(c => {
    const v = st[c.key];
    const shown = (v == null || v === "") ? "&ndash;" : fmt(v, c.dec);
    return '<div class="card"><div class="k">' + esc(c.label) + '</div><div class="v">' + shown +
           '</div><div class="s">' + esc(c.sub) + '</div></div>';
  }).join("");
}

/* ---------- registry table from column config ---------- */
function cellHtml(r, c) {
  const v = r[c.key];
  if (c.type === "code") return "<code>" + esc(v) + "</code>";
  if (c.type === "product") {
    const cls = (v === "NPS" || v === "UREA") ? "product-" + v : "channel";
    return '<span class="chip ' + cls + '">' + esc(v) + "</span>";
  }
  if (c.type === "channel") return '<span class="chip channel">' + esc(v || "web") + "</span>";
  if (c.type === "status") return '<span class="badge ' + esc(v) + '">' + esc(v) + "</span>";
  if (c.type === "ts") return esc(String(v || "").replace("T", " "));
  if (c.num != null) {
    if (v == null || v === "") return "&ndash;";
    return c.strong ? "<strong>" + fmt(v, c.num) + "</strong>" : fmt(v, c.num);
  }
  return (v == null || v === "") ? "&ndash;" : esc(v);
}
function buildHead(id, cols) {
  document.getElementById(id).innerHTML = "<tr>" +
    cols.map(c => '<th scope="col">' + esc(c.label) + "</th>").join("") + "</tr>";
}
function renderTable() {
  const rows = ROWS || [];
  const f = filters.q.trim().toLowerCase();
  const view = rows.filter(r =>
    (!f || REG_COLUMNS.map(c => String(r[c.key] == null ? "" : r[c.key])).join(" ").toLowerCase().includes(f)) &&
    (!filters.district || r.district_code === filters.district) &&
    (!filters.product || r.product_code === filters.product));
  document.getElementById("reg-body").innerHTML =
    view.map(r => "<tr>" + REG_COLUMNS.map(c => "<td>" + cellHtml(r, c) + "</td>").join("") + "</tr>").join("");
  document.getElementById("reg-empty").style.display = view.length ? "none" : "block";
  document.getElementById("reg-count").textContent =
    rows.length ? "Showing " + view.length + " of " + rows.length + " entries." : "";
}

/* ---------- forecast ---------- */
function renderForecast(data) {
  FC = data;
  document.getElementById("fc-note").textContent = data.assumptions.note +
    " Household estimate: " + fmt(data.assumptions.hh_per_district) + " per district.";
  drawCharts();
  document.getElementById("fc-body").innerHTML = FC.by_district.map(d => d.products.map(pr =>
    "<tr>" + FC_COLUMNS.map(c => "<td>" + cellHtml(
      Object.assign({}, pr, { district: d.district_code, product: pr.product_code }), c) + "</td>").join("") +
    "</tr>").join("")).join("");
}
async function loadForecast(hh) {
  const url = "/api/forecast?hh_per_district=" + encodeURIComponent(hh || UI.hh_default);
  const res = await fetch(url);
  renderForecast(await res.json());
}

/* ---------- api table from config ---------- */
function renderApiTable() {
  document.getElementById("api-table").innerHTML =
    "<thead><tr><th>Endpoint</th><th>Purpose</th></tr></thead><tbody>" +
    UI.endpoints.map(e =>
      '<tr><td><code><span class="m ' + e.method.toLowerCase() + '">' + esc(e.method) +
      "</span> " + esc(e.path) + "</code></td><td>" + esc(e.desc) + "</td></tr>").join("") +
    "</tbody>";
}

/* ---------- dropdown menu ---------- */
const menu = document.getElementById("nav-menu"), menuBtn = document.getElementById("menu-btn");
function closeMenu() {
  menu.classList.remove("open");
  menuBtn.setAttribute("aria-expanded", "false");
}
menuBtn.addEventListener("click", e => {
  e.stopPropagation();
  const open = menu.classList.toggle("open");
  menuBtn.setAttribute("aria-expanded", String(open));
});
document.addEventListener("click", e => { if (!menu.contains(e.target)) closeMenu(); });
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { closeMenu(); closeModal(); }
});

/* ---------- modal ---------- */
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
  closeMenu();
  setTimeout(() => document.getElementById("r-name").focus(), 60);
}
function closeModal() { modal.classList.remove("open"); }
document.getElementById("open-register").addEventListener("click", openModal);
document.getElementById("menu-register").addEventListener("click", openModal);
document.getElementById("cancel-register").addEventListener("click", closeModal);
modal.addEventListener("click", e => { if (e.target === modal) closeModal(); });

/* ---------- form submit: loading state + validation ---------- */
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
  const saveBtn = document.getElementById("save-register");
  saveBtn.classList.add("loading");
  saveBtn.disabled = true;
  try {
    const res = await fetch("/api/farmers/register", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) {
      err.textContent = data.error || "Registration failed.";
      err.style.display = "block";
      return;
    }
    form.reset();
    closeModal();
    toast("Farmer demand registered: " + data.farmer.farmer_id);
    load();
  } catch (ex) {
    err.textContent = "Network error: " + ex;
    err.style.display = "block";
  } finally {
    saveBtn.classList.remove("loading");
    saveBtn.disabled = false;
  }
});

/* ---------- data actions ---------- */
async function load() {
  const res = await fetch("/api/farmers");
  const data = await res.json();
  ROWS = data.rows;
  STATS = data.stats;
  renderStats(STATS);
  renderTable();
  drawCharts();
  loadForecast(document.getElementById("f-hh").value);
}
async function withLoading(btn, fn) {
  btn.classList.add("loading");
  btn.disabled = true;
  try { await fn(); } finally { btn.classList.remove("loading"); btn.disabled = false; }
}
document.getElementById("refresh").addEventListener("click", e => withLoading(e.currentTarget, async () => {
  await load();
  toast("Data refreshed");
}));
document.getElementById("menu-rerun").addEventListener("click", e => {
  const btn = e.currentTarget;
  if (!confirm("Re-run the synthetic demo season? Season outputs are regenerated; farmer registrations are kept.")) return;
  withLoading(btn, async () => {
    const res = await fetch("/demo/run?seed=42", { method: "POST" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    toast("Demo season re-run complete");
    load();
  }).catch(ex => toast("Re-run failed: " + ex));
});

/* ---------- filters ---------- */
document.getElementById("search").addEventListener("input", e => { filters.q = e.target.value; renderTable(); });
document.getElementById("f-district").addEventListener("change", e => { filters.district = e.target.value; renderTable(); });
document.getElementById("f-product").addEventListener("change", e => { filters.product = e.target.value; renderTable(); });
document.getElementById("f-hh").addEventListener("change", e => loadForecast(e.target.value));

/* ---------- init ---------- */
function fillFilterSelects() {
  document.getElementById("f-district").innerHTML =
    '<option value="">All districts</option>' +
    DISTRICTS.map(d => '<option value="' + esc(d) + '">' + esc(d) + "</option>").join("");
  document.getElementById("f-product").innerHTML =
    '<option value="">All products</option>' +
    PRODUCTS.map(p => '<option value="' + esc(p) + '">' + esc(p) + "</option>").join("");
  document.getElementById("f-hh").innerHTML =
    UI.hh_options.map(n =>
      '<option value="' + n + '"' + (n === UI.hh_default ? " selected" : "") + ">" +
      fmt(n) + " households</option>").join("");
}
fillFilterSelects();
buildHead("reg-head", REG_COLUMNS);
buildHead("fc-head", FC_COLUMNS);
renderApiTable();
renderChartCards();
load();
</script>
</body>
</html>
"""
