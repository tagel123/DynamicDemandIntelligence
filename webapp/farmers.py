"""Farmer demand registry: synthetic seed data, validation and storage.

The dashboard's "Register farmer demand" button writes into a SQLite registry
(`$DDI_DATA_DIR/farmers.db`, table `farmer_demand`). On a cold start the
registry is seeded with a deterministic synthetic cohort so the dashboard has
data to show. All data is SYNTHETIC - no EABC data is loaded.
"""
from __future__ import annotations

import os
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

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
    registered_at TEXT NOT NULL
)
"""

FIELDS = ("id", "farmer_id", "farmer_name", "phone", "district_code", "kebele",
          "product_code", "demand_qty", "planting_week", "channel", "status",
          "notes", "registered_at")


def data_dir() -> Path:
    return Path(os.environ.get("DDI_DATA_DIR", "/tmp/ddi-data"))


def db_path() -> Path:
    return data_dir() / "farmers.db"


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_db(path: Path | None = None) -> None:
    with _connect(path or db_path()) as conn:
        conn.execute(_SCHEMA)


def count_rows(path: Path | None = None) -> int:
    with _connect(path or db_path()) as conn:
        conn.execute(_SCHEMA)
        return conn.execute("SELECT COUNT(*) AS n FROM farmer_demand").fetchone()["n"]


def insert_farmer(fields: dict, path: Path | None = None) -> int:
    with _connect(path or db_path()) as conn:
        conn.execute(_SCHEMA)
        cur = conn.execute(
            "INSERT INTO farmer_demand (farmer_id, farmer_name, phone, district_code, kebele,"
            " product_code, demand_qty, planting_week, channel, status, notes, registered_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (fields.get("farmer_id"), fields["farmer_name"], fields.get("phone"),
             fields["district_code"], fields.get("kebele"), fields["product_code"],
             float(fields["demand_qty"]), fields.get("planting_week"), fields.get("channel"),
             fields.get("status", "registered"), fields.get("notes"),
             fields.get("registered_at", datetime.now().isoformat(timespec="seconds"))),
        )
        return int(cur.lastrowid)


def list_farmers(path: Path | None = None) -> list[dict]:
    with _connect(path or db_path()) as conn:
        conn.execute(_SCHEMA)
        rows = conn.execute(
            "SELECT * FROM farmer_demand ORDER BY registered_at DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def stats(rows: list[dict]) -> dict:
    by_district: dict[str, float] = {}
    by_product: dict[str, dict] = {}
    total = 0.0
    for r in rows:
        qty = float(r["demand_qty"] or 0)
        total += qty
        by_district[r["district_code"]] = by_district.get(r["district_code"], 0.0) + qty
        p = by_product.setdefault(r["product_code"], {"count": 0, "qty": 0.0})
        p["count"] += 1
        p["qty"] = round(p["qty"] + qty, 1)
    return {
        "count": len(rows),
        "total_qty": round(total, 1),
        "districts_covered": len(by_district),
        "avg_qty": round(total / len(rows), 1) if rows else 0.0,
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
    }
    return clean, ""


def to_csv(rows: list[dict]) -> str:
    import csv
    import io
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(FIELDS))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def generate_cohort(seed: int = 42, per_district: tuple[int, int] = (6, 10)) -> list[dict]:
    """Deterministic synthetic farmer cohort across the pilot districts."""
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
            farmers.append({
                "farmer_id": f"F-{n:04d}",
                "farmer_name": name,
                "phone": f"+251 9{rng.randint(10, 99)} {rng.randint(100, 999)} "
                         f"{rng.randint(100, 999)}",
                "district_code": district,
                "kebele": rng.choice(KEBELES),
                "product_code": rng.choice(PRODUCTS),
                "demand_qty": round(rng.uniform(2, 40) * 2) / 2,  # half-quintal steps
                "planting_week": rng.choice(PLANTING_WEEKS),
                "channel": rng.choices(CHANNELS, weights=[2, 5, 4, 1])[0],
                "status": "registered",
                "notes": "",
                "registered_at": (base + timedelta(minutes=rng.randint(0, 14 * 24 * 60))
                                  ).isoformat(timespec="seconds"),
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
