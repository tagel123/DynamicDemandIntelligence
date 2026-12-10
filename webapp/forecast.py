"""District demand forecast derived from the farmer demand registry.

Bridges the bottom-up registry (farmer registrations with land size) to
district-level fertilizer demand, using two independent methods:

1. Sample expansion: registered demand per district-product scaled by the
   ratio of estimated farming households to registered farmers.
2. Land-based intensity: estimated cultivated area per district (average
   registered land x household estimate) times the observed application
   intensity (quintals per hectare) per product.

The forecast P50 is the average of the two. When the DDI engine's tested
numbers (tested_numbers.csv) are available, they are joined in for
comparison. All household-count assumptions are demo values - mark them as
synthetic when presenting.
"""
from __future__ import annotations

from webapp.farmers import PLANTING_WEEKS

DEFAULT_HH_PER_DISTRICT = 5000  # demo assumption: farming households per pilot woreda


def _round(x: float | None, nd: int = 1) -> float | None:
    return round(x, nd) if x is not None else None


def _intensity(rows: list[dict], products: list[str]) -> dict[str, float | None]:
    """Application intensity (quintals per hectare) observed in the registry."""
    overall_q = overall_l = 0.0
    per: dict[str, list[float]] = {p: [0.0, 0.0] for p in products}  # [qty, land]
    for r in rows:
        land = r.get("land_size_ha")
        if not land or land <= 0:
            continue
        q = float(r["demand_qty"] or 0)
        overall_q += q
        overall_l += land
        if r["product_code"] in per:
            per[r["product_code"]][0] += q
            per[r["product_code"]][1] += land
    out = {p: (round(v[0] / v[1], 2) if v[1] > 0 else None) for p, v in per.items()}
    out["overall"] = round(overall_q / overall_l, 2) if overall_l > 0 else None
    return out


def forecast(rows: list[dict], known_districts: list[str], products: list[str],
             hh_per_district: int = DEFAULT_HH_PER_DISTRICT,
             tested: dict[tuple[str, str], float] | None = None) -> dict:
    hh = max(1, int(hh_per_district))
    tested = tested or {}
    intensity = _intensity(rows, products)
    overall_intensity = intensity["overall"]

    total_land_vals = [r["land_size_ha"] for r in rows if r.get("land_size_ha")]
    global_avg_land = (sum(total_land_vals) / len(total_land_vals)) if total_land_vals else None

    by_district: list[dict] = []
    tot = {"registered_qty": 0.0, "registered_farmers": 0,
           "projected_expansion": 0.0, "projected_land": 0.0, "forecast_p50": 0.0}
    week_qty: dict[str, float] = {w: 0.0 for w in PLANTING_WEEKS}

    for district in known_districts:
        rd = [r for r in rows if r["district_code"] == district]
        reg_total = sum(float(r["demand_qty"] or 0) for r in rd)
        n_reg = len(rd)
        reg_land = [r["land_size_ha"] for r in rd if r.get("land_size_ha")]
        avg_land_d = (sum(reg_land) / len(reg_land)) if reg_land else global_avg_land
        area_est = (avg_land_d * hh) if avg_land_d else None
        factor = (hh / n_reg) if n_reg > 0 else 0.0
        prod_rows: list[dict] = []
        for p in products:
            reg_p = sum(float(r["demand_qty"] or 0) for r in rd if r["product_code"] == p)
            share = (reg_p / reg_total) if reg_total > 0 else 1.0 / max(1, len(products))
            proj_exp = reg_p * factor
            proj_land = (area_est * share * intensity[p]) if (area_est and intensity[p]) else None
            if proj_land is None and intensity["overall"]:
                proj_land = (area_est * share * intensity["overall"]) if area_est else None
            if n_reg == 0:
                p50 = float(proj_land or 0.0)  # land method only: no sample to expand
            elif proj_land is None:
                p50 = float(proj_exp)
            else:
                p50 = (proj_exp + proj_land) / 2
            engine = tested.get((district, p))
            prod_rows.append({
                "product_code": p,
                "registered_qty": round(reg_p, 1),
                "projected_expansion_qty": _round(proj_exp or 0.0),
                "projected_land_qty": _round(proj_land),
                "forecast_p50_qty": _round(p50),
                "engine_tested_qty": _round(engine, 1) if engine else None,
                "ratio_to_engine": round(p50 / engine, 2) if engine and p50 else None,
            })
            tot["projected_expansion"] += proj_exp or 0.0
            tot["projected_land"] += proj_land or 0.0
            tot["forecast_p50"] += p50 or 0.0
            for r in rd:
                if r["product_code"] == p and r.get("planting_week") in week_qty:
                    week_qty[r["planting_week"]] += float(r["demand_qty"] or 0)
        tot["registered_qty"] += reg_total
        tot["registered_farmers"] += n_reg
        by_district.append({
            "district_code": district,
            "farmers_registered": n_reg,
            "avg_land_ha": _round(avg_land_d, 2),
            "area_est_ha": _round(area_est),
            "registered_qty": _round(reg_total),
            "forecast_p50_qty": _round(sum(pr["forecast_p50_qty"] or 0 for pr in prod_rows)),
            "products": prod_rows,
        })

    week_total = sum(week_qty.values())
    weekly = []
    for w in PLANTING_WEEKS:
        share = (week_qty[w] / week_total) if week_total > 0 else 1.0 / len(PLANTING_WEEKS)
        weekly.append({"week": w, "share": round(share, 4),
                       "projected_qty": _round(tot["forecast_p50"] * share)})
    share_sum = sum(x["share"] for x in weekly) or 1.0
    for x in weekly:
        x["share"] = round(x["share"] / share_sum, 4)

    return {
        "assumptions": {
            "hh_per_district": hh,
            "note": ("Demo assumption: farming households per pilot woreda; adjust via "
                     "?hh_per_district=. Districts with registrations average the expansion "
                     "and land-intensity methods; districts without registrations use the "
                     "land method only."),
        },
        "intensity_qtl_per_ha": intensity,
        "totals": {
            "registered_qty": _round(tot["registered_qty"]),
            "registered_farmers": tot["registered_farmers"],
            "projected_expansion_qty": _round(tot["projected_expansion"]),
            "projected_land_qty": _round(tot["projected_land"]) if tot["projected_land"] else None,
            "forecast_p50_qty": _round(tot["forecast_p50"]),
        },
        "weekly": weekly,
        "by_district": by_district,
    }


def load_tested_numbers(data_dir, csv_name: str = "tested_numbers.csv") -> dict:
    """Engine tested numbers as {(district, product): p50_qty} (empty if no run yet)."""
    import csv
    from pathlib import Path

    p = Path(data_dir) / csv_name
    if not p.exists():
        return {}
    out: dict[tuple[str, str], float] = {}
    try:
        with p.open(newline="") as f:
            for r in csv.DictReader(f):
                try:
                    key = (r["district_code"], r["product_code"])
                    out[key] = float(r["p50"])
                except (KeyError, TypeError, ValueError):
                    continue
    except OSError:
        return {}
    return out
