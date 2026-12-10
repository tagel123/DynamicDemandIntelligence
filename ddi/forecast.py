"""Forecast engine (component C2, plan §6.4).

Methods
  A  seasonal naive: last season's corrected sales                (baseline 1)
  P  raw plan / assessment for the target season                  (baseline 2)
  B  tested plan: assessment x district actual-to-plan ratio, shrunk to zone
  C  B adjusted by pre-orders, weight capped (applied at publish time only,
     because pre-orders have no history to backtest in season one)

Backtest: rolling origin over the last `n_seasons` complete seasons, each using
only data available before that season. Score = WMAPE and bias at
district-product level against censoring-corrected sales.

Output per district-product: P50 and P80. P80 = P50 x the 80th percentile of
actual/forecast ratios seen in the backtest for the chosen method and product.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd

METHOD_VERSION = "ddi-forecast-1.0"
DP = ["district_code", "product_code"]


# ── metrics ────────────────────────────────────────────────────────────────
def wmape(forecast: pd.Series, actual: pd.Series) -> float:
    denom = actual.abs().sum()
    return float((forecast - actual).abs().sum() / denom) if denom > 0 else float("nan")


def bias(forecast: pd.Series, actual: pd.Series) -> float:
    denom = actual.abs().sum()
    return float((forecast - actual).sum() / denom) if denom > 0 else float("nan")


# ── methods ────────────────────────────────────────────────────────────────
def method_a(hist: pd.DataFrame, target: int) -> pd.Series:
    past = hist[hist["season"] < target]
    if past.empty:
        return pd.Series(dtype=float)
    last = past[past["season"] == past["season"].max()]
    return last.set_index(DP)["corrected_qty"].rename("A")


def method_plan(plan: pd.DataFrame) -> pd.Series:
    return plan.set_index(DP)["plan_qty"].rename("P")


def plan_ratios(hist: pd.DataFrame, target: int, shrink_k: float = 2.0) -> pd.Series:
    """Shrunk actual-to-plan ratio per district-product using seasons before `target`."""
    past = hist[(hist["season"] < target) & (hist["plan_qty"] > 0)].copy()
    if past.empty:
        return pd.Series(dtype=float)
    past["ratio"] = past["corrected_qty"] / past["plan_qty"]
    d = past.groupby(DP).agg(r=("ratio", "mean"), n=("ratio", "size"), zone=("zone", "first"))
    zone_sum = past.groupby(["zone", "product_code"])[["corrected_qty", "plan_qty"]].sum()
    zone_r = (zone_sum["corrected_qty"] / zone_sum["plan_qty"]).rename("rz")
    d = d.join(zone_r, on=["zone", "product_code"])
    shrunk = (d["n"] * d["r"] + shrink_k * d["rz"]) / (d["n"] + shrink_k)
    return shrunk.rename("ratio")


def method_b(hist: pd.DataFrame, plan: pd.DataFrame, target: int, shrink_k: float = 2.0) -> pd.Series:
    p = method_plan(plan)
    r = plan_ratios(hist, target, shrink_k)
    out = (p * r.reindex(p.index)).rename("B")
    # districts with no usable history: fall back to the zone ratio, then to the plan itself
    return out.fillna(p)


def method_c(b: pd.Series, preorders: pd.Series, weight: float = 0.25, clip: tuple[float, float] = (0.5, 2.0)) -> pd.Series:
    """Shift B toward the pre-order signal within bounds.

    rel = (preorder/B) / median(preorder/B) measures whether a district pre-ordered
    more or less than typical relative to its forecast. C = B x (1 + w x (rel - 1)),
    rel clipped, so a single district cannot move more than w x (clip - 1).
    """
    pre = preorders.reindex(b.index)
    cov = pre / b.where(b > 0)
    if cov.notna().sum() == 0 or weight == 0:
        return b.rename("C")
    med = cov.groupby(level="product_code").transform("median")
    rel = (cov / med.where(med > 0)).clip(*clip)
    return (b * (1 + weight * (rel - 1))).fillna(b).rename("C")


# ── backtest ───────────────────────────────────────────────────────────────
@dataclass
class Backtest:
    scores: pd.DataFrame            # season x method -> wmape, bias
    errors: pd.DataFrame            # per district-product-season actual and forecasts
    summary: pd.DataFrame           # method -> mean wmape, mean bias
    chosen: str = ""
    beats_baselines: bool = False
    seasons: list[int] = field(default_factory=list)


def backtest(hist: pd.DataFrame, n_seasons: int = 2, shrink_k: float = 2.0) -> Backtest:
    seasons = sorted(hist["season"].unique())
    targets = [s for s in seasons[-n_seasons:] if s > seasons[0]]
    if not targets:
        raise ValueError("need at least two seasons of history to backtest")
    frames, rows = [], []
    for s in targets:
        cur = hist[hist["season"] == s]
        actual = cur.set_index(DP)["corrected_qty"]
        f = pd.concat([method_a(hist, s), method_plan(cur), method_b(hist, cur, s, shrink_k)], axis=1).reindex(actual.index)
        f["actual"] = actual
        f["season"] = s
        frames.append(f.reset_index())
        for m in ("A", "P", "B"):
            ok = f[m].notna()
            rows.append({"season": s, "method": m, "wmape": wmape(f.loc[ok, m], f.loc[ok, "actual"]),
                         "bias": bias(f.loc[ok, m], f.loc[ok, "actual"])})
    scores = pd.DataFrame(rows)
    summary = scores.groupby("method")[["wmape", "bias"]].mean()
    b = summary.loc["B", "wmape"]
    beats = bool(b < summary.loc["A", "wmape"] and b < summary.loc["P", "wmape"])
    chosen = "B" if beats else str(summary.loc[["A", "P"], "wmape"].idxmin())
    return Backtest(scores, pd.concat(frames, ignore_index=True), summary.reset_index(), chosen, beats, targets)


def p80_factor(errors: pd.DataFrame, method: str, q: float = 0.8) -> pd.Series:
    e = errors[(errors[method] > 0) & errors["actual"].notna()]
    ratio = e["actual"] / e[method]
    return ratio.groupby(e["product_code"]).quantile(q).clip(lower=1.0).rename("p80_factor")


# ── publish ────────────────────────────────────────────────────────────────
def inputs_hash(*frames: pd.DataFrame) -> str:
    h = hashlib.sha256()
    for f in frames:
        h.update(pd.util.hash_pandas_object(f.reset_index(drop=True), index=False).values.tobytes())
    return h.hexdigest()[:16]


def forecast_season(
    hist: pd.DataFrame,
    assessment: pd.DataFrame,
    target: int,
    preorders: pd.Series | None = None,
    preorder_weight: float = 0.25,
    n_backtest: int = 2,
    shrink_k: float = 2.0,
    districts: list[str] | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Produce the tested numbers for `target` season.

    `assessment` has district_code, product_code, assessed_qty for the target season.
    `preorders` is a Series indexed by (district_code, product_code).
    Returns (numbers, run record).
    """
    bt = backtest(hist, n_backtest, shrink_k)
    plan = assessment.rename(columns={"assessed_qty": "plan_qty"})
    if districts is not None:
        plan = plan[plan["district_code"].isin(districts)]
    base = {"A": method_a(hist, target), "P": method_plan(plan), "B": method_b(hist, plan, target, shrink_k)}[bt.chosen]
    base = base.reindex(method_plan(plan).index)
    if base.isna().any():  # e.g. naive chosen but a district has no history: use the plan
        base = base.fillna(method_plan(plan))
    p50 = method_c(base, preorders, preorder_weight) if preorders is not None and len(preorders) else base.rename("C")
    method = bt.chosen + ("+C" if preorders is not None and len(preorders) and preorder_weight > 0 else "")
    fac = p80_factor(bt.errors, bt.chosen)
    out = p50.rename("p50").reset_index()
    out["p80"] = out["p50"] * out["product_code"].map(fac).fillna(1.25)
    out["season"] = target
    out["method"] = method
    created = datetime.now(timezone.utc)
    ih = inputs_hash(hist[["season", *DP, "plan_qty", "corrected_qty"]], plan[[*DP, "plan_qty"]])
    run_id = f"{target}-{created:%Y%m%d%H%M%S}-{ih[:6]}"
    out["run_id"] = run_id
    record = {
        "run_id": run_id, "created_at": created.isoformat(), "season": int(target), "method": method,
        "method_version": METHOD_VERSION, "inputs_hash": ih, "preorder_weight": preorder_weight,
        "shrink_k": shrink_k, "backtest_seasons": [int(s) for s in bt.seasons],
        "backtest": bt.summary.round(4).to_dict(orient="records"), "beats_baselines": bt.beats_baselines,
    }
    return out[["run_id", "season", *DP, "p50", "p80", "method"]], record


def run_record_frame(record: dict) -> pd.DataFrame:
    r = dict(record)
    r["backtest"] = json.dumps(r["backtest"])
    r["backtest_seasons"] = json.dumps(r["backtest_seasons"])
    return pd.DataFrame([r])


def apply_overrides(numbers: pd.DataFrame, overrides: pd.DataFrame | None) -> pd.DataFrame:
    """Outlet/union review (S4): overrides carry district_code, product_code, p50, reason, by.

    P80 is scaled with P50. Every override must carry a reason.
    """
    if overrides is None or overrides.empty:
        return numbers.assign(override_reason=None, override_by=None)
    if overrides["reason"].isna().any() or (overrides["reason"].astype(str).str.strip() == "").any():
        raise ValueError("every override needs a reason")
    n = numbers.merge(overrides.rename(columns={"p50": "p50_override", "reason": "override_reason", "by": "override_by"}),
                      on=DP, how="left")
    has = n["p50_override"].notna()
    n.loc[has, "p80"] = n.loc[has, "p80"] * n.loc[has, "p50_override"] / n.loc[has, "p50"].replace(0, np.nan)
    n.loc[has, "p50"] = n.loc[has, "p50_override"]
    return n.drop(columns=["p50_override"])
