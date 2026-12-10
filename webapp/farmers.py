"""Farmer demand registry: synthetic seed data, validation and storage.

The dashboard's "Register farmer demand" button writes into a SQLite registry
(`$DDI_DATA_DIR/farmers.db`, table `farmer_demand`). Each registration records
the farm's cultivated land size (ha) and irrigated share, which feed the
land-based demand forecast (webapp/forecast.py). On a cold start the registry
is seeded with a deterministic synthetic cohort so the dashboard has data to
show. All data is SYNTHETIC - no EABC data is loaded.
"""
from __future__ import annotations

import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator

PRODUCTS = ["NPS", "UREA"]
PILOT_DISTRICTS = [f"P{i:02d}" for i in range(1, 11)]
KEBELES = ["Kebele 01", "Kebele 02", "Kebele 03", "Kebele 04", "Kebele 05"]
CHANNELS = ["web", "SMS", "agent", "phone"]
PLANTING_WEEKS = [f"Week {i}" for i in range(1, 7)]

FIRST_NAMES = [
    "Abebe", "Kebede", "Tigist", "Hanna", "Dawit", "Selam", "Meron", "Yonas",
    "Bekele", "Alemayehu", "Fikadu", "Girma", "Hirut", "Marta", "Chaltu",
    "Bontu", "Tesfaye", "Sisay", "Aster", "Genet", "Mulugeta", "Zewditu",
    "Berhane", "Kalkidan", "Nahom", "Rahel", "Solomon", "Tewodros", "Wubet",
    "Eyob",
]
LAST_NAMES = [
    "Kebede", "Bekele", "Desta", "Gebre", "Haile", "Lemma", "Mengistu",
    "Tadesse", "Wolde", "Alemu", "Belay", "Dagne", "Fisseha", "Girma",
    "Hailu", "Jiru", "Kassa", "Mekonnen", "Negash", "Olide", "Tsegaye",
    "Worku", "Yohannes", "Zeleke", "Assefa", "Bogale", "Chala", "Debela",
    "Endale", "Gudeta",
]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS farmer_demand (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    farmer_id TEXT UNIQUE,
    farmer_name TEXT NOT NULL,
    phone TEXT,
    district_code TEXT NOT NULL,
    kebele TEXT,
    product_code TEXT NOT NULL,
    demand_qty REAL NOT NULL,
    planting_week TEXT,
    channel TEXT,
    status TEXT NOT NULL DEFAULT 'registered',
    notes TEXT,
    registered_at TEXT NOT NULL,
    land_size_ha REAL,
    land_irrigated_ha REAL
)
"""

# Columns added after the first release; applied to databases created earlier.
_MIGRATIONS = (
    ("land_size_ha", "ALTER TABLE farmer_demand ADD COLUMN land_size_ha REAL"),
    ("land_irrigated_ha", "ALTER TABLE farmer_demand ADD COLUMN land_irrigated_ha REAL"),
)

FIELDS = ("id", "farmer_id", "farmer_name", "phone", "district_code", "kebele",
          "product_code", "demand_qty", "planting_week", "channel", "status",
          "notes", "registered_at", "land_size_ha", "land_irrigated_ha")


def data_dir() -> Path:
    return Path(os.environ.get("DDI_DATA_DIR", "/tmp/ddi-data"))


def db_path() -> Path:
    return data_dir() / "farmers.db"


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _db(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = _connect(path or db_path())
    try:
        conn.execute(_SCHEMA)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(farmer_demand)")}
        for col, ddl in _MIGRATIONS:
            if col not in cols:
                conn.execute(ddl)
        conn.commit()
        yield conn
        conn.commit()
    finally:
        conn.close()


def ensure_db(path: Path | None = None) -> None:
    with _db(path):
        pass


def count_rows(path: Path | None = None) -> int:
    with _db(path) as conn:
        return conn.execute("SELECT COUNT(*) AS n FROM farmer_demand").fetchone()["n"]


def insert_farmer(fields: dict, path: Path | None = None) -> int:
    with _db(path) as conn:
        cur = conn.execute(
            "INSERT INTO farmer_demand (farmer_id, farmer_name, phone, district_code, kebele,"
            " product_code, demand_qty, planting_week, channel, status, notes, registered_at,"
            " land_size_ha, land_irrigated_ha)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fields.get("farmer_id"), fields["farmer_name"], fields.get("phone"),
             fields["district_code"], fields.get("kebele"), fields["product_code"],
             float(fields["demand_qty"]), fields.get("planting_week"), fields.get("channel"),
             fields.get("status", "registered"), fields.get("notes"),
             fields.get("registered_at", datetime.now().isoformat(timespec="seconds")),
             fields.get("land_size_ha"), fields.get("land_irrigated_ha")),
        )
        return int(cur.lastrowid)


def list_farmers(path: Path | None = None) -> list[dict]:
    with _db(path) as conn:
        rows = conn.execute(
            "SELECT * FROM farmer_demand ORDER BY registered_at DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def stats(rows: list[dict]) -> dict:
    by_district: dict[str, float] = {}
    by_product: dict[str, dict] = {}
    total = 0.0
    land_vals: list[float] = []
    irr_vals: list[float] = []
    for r in rows:
        qty = float(r["demand_qty"] or 0)
        total += qty
        by_district[r["district_code"]] = by_district.get(r["district_code"], 0.0) + qty
        p = by_product.setdefault(r["product_code"], {"count": 0, "qty": 0.0})
        p["count"] += 1
        p["qty"] = round(p["qty"] + qty, 1)
        if r.get("land_size_ha"):
            land_vals.append(float(r["land_size_ha"]))
            if r.get("land_irrigated_ha"):
                irr_vals.append(float(r["land_irrigated_ha"]))
    land_total = sum(land_vals)
    return {
        "count": len(rows),
        "total_qty": round(total, 1),
        "districts_covered": len(by_district),
        "avg_qty": round(total / len(rows), 1) if rows else 0.0,
        "farmers_with_land": len(land_vals),
        "total_land_ha": round(land_total, 1),
        "avg_land_ha": round(land_total / len(land_vals), 2) if land_vals else 0.0,
        "irrigated_land_ha": round(sum(irr_vals), 1),
        "intensity_qtl_per_ha": round(total / land_total, 2) if land_total > 0 else None,
        "by_district": {k: round(v, 1) for k, v in sorted(by_district.items())},
        "by_product": by_product,
        "by_channel": {k: sum(1 for r in rows if r["channel"] == k)
                       for k in sorted({r["channel"] for r in rows if r["channel"]})},
    }


def validate_registration(payload: dict, known_districts: list[str],
                          known_products: list[str]) -> tuple[dict | None, str]:
    """Return (clean_fields, error). Exactly one of the two is truthy."""
    name = (payload.get("farmer_name") or "").strip()
    if not name or len(name) > 120:
        return None, "Farmer name is required (max 120 characters)."
    district = (payload.get("district_code") or "").strip().upper()
    if not district:
        return None, "District is required."
    if known_districts and district not in known_districts:
        return None, f"Unknown district '{district}'. Known: {', '.join(known_districts)}."
    product = (payload.get("product_code") or "").strip().upper()
    if not product:
        return None, "Product is required."
    if known_products and product not in known_products:
        return None, f"Unknown product '{product}'. Known: {', '.join(known_products)}."
    try:
        qty = float(payload.get("demand_qty"))
    except (TypeError, ValueError):
        return None, "Demand quantity must be a number (quintals)."
    if not 0 < qty <= 1000:
        return None, "Demand quantity must be between 0 and 1000 quintals."
    phone = (payload.get("phone") or "").strip()
    if phone and (len(phone) < 9 or any(c not in "+0123456789 -" for c in phone)):
        return None, "Phone number looks invalid; use digits, spaces, '+' or '-'."
    week = (payload.get("planting_week") or "").strip()
    if week and week not in PLANTING_WEEKS:
        week = ""  # tolerate free text but drop implausible values
    channel = (payload.get("channel") or "web").strip().lower()
    if channel not in CHANNELS:
        channel = "web"

    land = _opt_float(payload.get("land_size_ha"), "Land size")
    if isinstance(land, str):
        return None, land
    irr = _opt_float(payload.get("land_irrigated_ha"), "Irrigated area")
    if isinstance(irr, str):
        return None, irr
    if land is not None and not 0 < land <= 50:
        return None, "Land size must be between 0 and 50 hectares."
    if irr is not None and irr < 0:
        return None, "Irrigated area cannot be negative."
    if land is not None and irr is not None and irr > land:
        return None, "Irrigated area cannot exceed total land size."

    clean = {
        "farmer_name": name,
        "phone": phone,
        "district_code": district,
        "kebele": (payload.get("kebele") or "").strip()[:80],
        "product_code": product,
        "demand_qty": round(qty, 2),
        "planting_week": week,
        "channel": channel,
        "notes": (payload.get("notes") or "").strip()[:400],
        "status": "registered",
        "land_size_ha": round(land, 2) if land is not None else None,
        "land_irrigated_ha": round(irr, 2) if irr is not None else None,
    }
    return clean, ""


def _opt_float(value, label: str) -> float | None | str:
    """Parse an optional number; returns None when blank, or an error string."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return f"{label} must be a number (hectares) or left blank."


def to_csv(rows: list[dict]) -> str:
    import csv
    import io
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(FIELDS))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


# Smallholder land holding (hectares), skewed toward 0.5-2.5 ha.
LAND_SIZES = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
LAND_WEIGHTS = [2, 6, 8, 10, 9, 8, 6, 5, 3, 2, 1, 0.5]
# Fertilizer application intensity (quintals per hectare) by product.
INTENSITY = {"NPS": (1.0, 2.0), "UREA": (1.0, 2.2)}


def generate_cohort(seed: int = 42, per_district: tuple[int, int] = (6, 10)) -> list[dict]:
    """Deterministic synthetic farmer cohort across the pilot districts.

    Demand is derived from land size (application intensity x area x noise), so
    the registry supports the land-based forecast in webapp/forecast.py.
    """
    rng = random.Random(seed)
    base = datetime(2026, 3, 9, 8, 0, 0)  # pre-season capture window start
    farmers: list[dict] = []
    seen_names: set[str] = set()
    n = 0
    for district in PILOT_DISTRICTS:
        for _ in range(rng.randint(*per_district)):
            n += 1
            while True:
                name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
                if name not in seen_names:
                    seen_names.add(name)
                    break
            land = rng.choices(LAND_SIZES, weights=LAND_WEIGHTS)[0]
            irr = (round(land * rng.uniform(0.1, 0.6) * 4) / 4
                   if rng.random() < 0.35 else 0.0)
            product = rng.choice(PRODUCTS)
            lo, hi = INTENSITY[product]
            qty = round(land * rng.uniform(lo, hi) * rng.uniform(0.75, 1.25) * 2) / 2
            farmers.append({
                "farmer_id": f"F-{n:04d}",
                "farmer_name": name,
                "phone": f"+251 9{rng.randint(10, 99)} {rng.randint(100, 999)} "
                         f"{rng.randint(100, 999)}",
                "district_code": district,
                "kebele": rng.choice(KEBELES),
                "product_code": product,
                "demand_qty": min(qty, 40.0),  # half-quintal steps, capped
                "planting_week": rng.choice(PLANTING_WEEKS),
                "channel": rng.choices(CHANNELS, weights=[2, 5, 4, 1])[0],
                "status": "registered",
                "notes": "",
                "registered_at": (base + timedelta(minutes=rng.randint(0, 14 * 24 * 60))
                                  ).isoformat(timespec="seconds"),
                "land_size_ha": land,
                "land_irrigated_ha": irr,
            })
    return farmers


def seed_synthetic(path: Path | None = None, seed: int = 42) -> int:
    """Fill the registry with the synthetic cohort if it is empty; return rows added."""
    ensure_db(path)
    if count_rows(path) > 0:
        return 0
    added = 0
    for fields in generate_cohort(seed=seed):
        insert_farmer(fields, path)
        added += 1
    return added
