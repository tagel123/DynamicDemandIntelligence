# DDI: District Demand Intelligence pilot system

Software for the DDI Pilot (KAMA Open Innovation Challenge EABC-01), built to the
*System Development and Implementation Plan v3.0*. It produces a **tested demand
number per district and product** before planting, turns it into an outlet
allocation and transfer worksheet, and measures stock-outs and carryover in
pilot and control districts the same way.

> Status: pilot MVP (releases R0–R3 of plan §7.1 in code form). Everything has
> been tested on **synthetic data only**. No EABC data has been used yet.

## What is in it

| Plan component | Module | What it does |
|---|---|---|
| Interface contracts (§6.6) | `ddi/contracts.py` | Validates every load; bad rows go to `quarantine_<table>` with a reason |
| C1 Demand capture (§6.3) | `ddi/capture.py`, `forms/` | Pre-order review: duplicates, out-of-scope, outside window, implausible quantities are flagged, never dropped. XLSForms for Kobo/ODK |
| History preparation (§6.4) | `ddi/history.py` | District crosswalk (renames and splits) and censoring correction of sales capped by stock-outs |
| C2 Forecast engine (§6.4) | `ddi/forecast.py` | Methods A (naive), P (plan), B (tested plan), C (pre-order adjusted, capped); rolling-origin backtest; WMAPE and bias; P50/P80; versioned runs with input hash; overrides with reasons |
| S5 Sign-off | `ddi/pipeline.py` | Locks one run per season; allocation refuses unsigned numbers |
| C3 Planner (§6.5) | `ddi/allocation.py` | Outlet targets at a service level between P50 and P80, rationing, capacity, issue-by and deliver-by dates from lead times, in-season top-ups (same district, then zone, then regional reserve), positioning error |
| C4 Monitoring (§8.4, §12) | `ddi/monitoring.py` | Stock-out incidence (M2), carryover ratio (M3), difference-in-differences with bootstrap interval, log completeness, weekly report |
| Synthetic world | `ddi/synthetic.py`, `ddi/demo.py` | Biased plans, censored sales, pre-orders, a simulated season for pilot and control |

## Quick start

```bash
pip install -e ".[dev]"
pytest -q                      # 18 tests
ddi demo --out demo-output     # whole season on synthetic data
```

Demo result (seed 42, synthetic):

```
Forecast method chosen: B+C (backtest WMAPE naive 0.146, plan 0.184, tested plan 0.088)
M1 coverage of pilot district-products: 100%
Accuracy vs true demand: tested P50 0.095 vs plan 0.210 WMAPE
M2 stock-out incidence: pilot 1.8%, control 14.8%  (effect -0.136, 90% CI -0.233 to -0.044)
M3 carryover ratio: pilot 0.12, control 0.12
```

M3 does not move in the demo because the pilot region receives the same total
stock as under the plan. As plan §2.4 explains, carryover falls only if the
region requests less stock (Lever 1); repositioning alone lowers stock-outs, not
carryover. The demo is deliberately set up this way so the trade-off is visible.

## Operating a season (plan steps S1–S11)

```bash
export DDI_DATABASE_URL=postgresql+psycopg://ddi:<password>@localhost:5432/ddi   # or sqlite:///ddi.db

ddi load districts districts.csv          # also: outlets, products, crosswalk, sales_history
ddi load sales_history history.csv
ddi prepare-history                       # crosswalk + censoring correction
ddi load assessment assessment_2027.csv   # S1
ddi load preorders preorders.csv          # S2 (Kobo export, see scripts/flatten_kobo.py)
ddi review-preorders --start 2027-03-08 --end 2027-04-04
ddi forecast --season 2027                # S3: backtest, draft P50/P80
ddi signoff --run-id <run_id> --by "Regional commercial lead"     # S5
ddi load opening_stock opening.csv
ddi load regional_stock regional.csv
ddi allocate --season 2027 --t0 2027-06-01 --service-level 0.5 \
             --plan-date 2027-04-12 --xlsx transfer_orders.xlsx  # S6
ddi load stock_observations logs.csv --append                    # S9
ddi load survey survey.csv --append
ddi topups --as-of 2027-06-21                                    # S10
ddi report --season 2027 --week 3 --start 2027-06-01 --end 2027-06-21 --out week3.md
ddi load season_end count.csv
ddi evaluate --season 2027                                       # S11
```

Each table's columns are defined in `ddi/contracts.py`. Example files are
written to `demo-output/inputs/` by `ddi demo`.

## Field forms

`python scripts/build_forms.py forms/` writes three XLSForms (pre-order, daily
stock log, weekly stock survey for pilot and control). Lists of outlets and
products come from CSV attachments: `python scripts/export_form_lists.py forms/`.
Labels are English; Amharic or regional-language labels are to be added and
checked by EABC staff during UAT (NFR8).

## Deployment

`docker compose` runs PostgreSQL, Metabase (port 3000) and the `ddi` command:

```bash
echo "POSTGRES_PASSWORD=<choose one>" > .env
docker compose up -d db metabase
docker compose run --rm ddi demo --out /data/demo
```

Nightly backups: `scripts/backup.sh` (restore-test it before the capture window
and before planting, NFR5). Host on an EABC server or an in-country host by
default (plan §11.2, Proclamation 1321/2024).

## Deploy on Render

The repo ships a Render blueprint (`render.yaml` + `Dockerfile.web`) that runs the
system as a web service: the container seeds the synthetic demo season and a
synthetic farmer cohort at startup, then serves a dashboard (headline metrics,
SVG charts, farmer demand registry) plus the API below. The production store
stays the docker compose stack above; the Render service is the hosted
demo/report view.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/tagel123/DynamicDemandIntelligence)

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness probe |
| `POST /demo/run?seed=42` | Re-run the full synthetic season (S1–S11) |
| `GET /api/farmers` | Farmer registry: stats + rows (JSON) |
| `POST /api/farmers/register` | Register farmer demand (JSON body, validated against districts/products) |
| `GET /api/farmers/export.csv` | Registry as CSV download |
| `GET /api/forecast` | District demand forecast derived from the registry (`?hh_per_district=` adjusts the household assumption) |
| `GET /api/summary` | Last run summary (text) |
| `GET /api/eval` | Evaluation JSON (M1–M3, backtests, loads) |
| `GET /api/numbers` | Tested demand numbers per district-product |
| `GET /api/report` | Weekly monitoring report, week 4 (markdown) |
| `GET /worksheet` | Allocation worksheet XLSX download |

The dashboard's **Register farmer demand** button opens a validated form (name,
district, product, quintals, planting week, channel, **land size in hectares and
irrigated area**); entries land in the `farmer_demand` SQLite table
(`$DDI_DATA_DIR/farmers.db`) and refresh the stats and charts in place.

The registry feeds a bottom-up demand forecast (`webapp/forecast.py`,
`GET /api/forecast`): registered demand per district-product is projected with
two methods — sample expansion (registered farmers vs an assumed household
count per woreda, demo default 5,000) and land-based intensity (estimated
cultivated area × observed quintals-per-hectare). Their average is the forecast
P50, shown per district-product next to the engine's tested numbers
(`tested_numbers.csv`) and split over planting weeks. Aggregating
registrations into district pre-orders (`assessment` / `preorders`) for the
core forecasting engine is future work.

On the free plan the disk is ephemeral: the store and the registry re-seed after
every restart. For real pilot data, attach a persistent disk or point
`DDI_DATABASE_URL` at a Render PostgreSQL database (then use `ddi load ...` as
in "Operating a season").

## Not built or not verified yet

- Docker images and the PostgreSQL path have not been run here (no Docker
  daemon in the build environment). Code is tested on SQLite.
- XLSForms convert with pyxform but have not been loaded into a Kobo/ODK server.
- Review screens for outlet managers (FR9) and the transfer-tracking view (FR13)
  are tables plus Metabase questions, not a custom UI.
- SMS confirmation (FR20) is not built.
- Thresholds (censoring 0.95, plausibility 50% of peak, pre-order weight 0.25,
  cover thresholds) are defaults to confirm with EABC at MS0.
