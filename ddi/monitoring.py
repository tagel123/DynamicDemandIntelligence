"""Monitoring, weekly report and evaluation (component C4, plan §8.4, §12).

M2  stock-out incidence: share of surveyed outlet-weeks with any day out of stock
    of a primary product, measured the same way in pilot and control.
M3  carryover ratio: closing stock / season sales, by district and group.
Difference-in-differences with a district bootstrap interval.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def stockout_incidence(survey: pd.DataFrame, outlets: pd.DataFrame, products: pd.DataFrame,
                       weeks: list[int] | None = None) -> pd.DataFrame:
    s = survey.merge(outlets[["outlet_code", "district_code", "group"]], on="outlet_code")
    primary = set(products.loc[products["primary"].astype(bool), "product_code"])
    s = s[s["product_code"].isin(primary)]
    if weeks is not None:
        s = s[s["week"].isin(weeks)]
    s["out"] = (s["days_out"] > 0) | (s["stock_band"].str.lower() == "none")
    by_group = s.groupby("group").agg(outlet_weeks=("out", "size"), stockout_weeks=("out", "sum"))
    by_group["incidence"] = by_group["stockout_weeks"] / by_group["outlet_weeks"]
    return by_group.reset_index()


def district_incidence(survey: pd.DataFrame, outlets: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    s = survey.merge(outlets[["outlet_code", "district_code", "group"]], on="outlet_code")
    primary = set(products.loc[products["primary"].astype(bool), "product_code"])
    s = s[s["product_code"].isin(primary)]
    s["out"] = (s["days_out"] > 0) | (s["stock_band"].str.lower() == "none")
    return s.groupby(["district_code", "group"])["out"].mean().rename("incidence").reset_index()


def log_completeness(obs: pd.DataFrame, outlets: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    """Share of expected outlet-days with a log record, pilot outlets only."""
    days = pd.date_range(start, end, freq="D")
    pilot = outlets.loc[outlets["group"] == "pilot", "outlet_code"]
    got = obs[(obs["date"] >= days[0]) & (obs["date"] <= days[-1])].groupby("outlet_code")["date"].nunique()
    out = pd.DataFrame({"outlet_code": pilot}).assign(days_logged=lambda d: d["outlet_code"].map(got).fillna(0).astype(int))
    out["expected_days"] = len(days)
    out["completeness"] = out["days_logged"] / out["expected_days"]
    return out


def carryover(season_end: pd.DataFrame, outlets: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    e = season_end.merge(outlets[["outlet_code", "district_code", "group"]], on="outlet_code")
    d = e.groupby(["district_code", "group"])[["closing_qty", "season_sales_qty"]].sum().reset_index()
    d["carryover_ratio"] = d["closing_qty"] / d["season_sales_qty"].where(d["season_sales_qty"] > 0)
    g = d.groupby("group")[["closing_qty", "season_sales_qty"]].sum().reset_index()
    g["carryover_ratio"] = g["closing_qty"] / g["season_sales_qty"]
    return d, g


def diff_in_diff(df: pd.DataFrame, value: str, baseline: str | None = None, n_boot: int = 2000, seed: int = 7) -> dict:
    """df: one row per district with `group` and `value` (and optional `baseline`).

    Effect = (pilot mean change) - (control mean change); without a baseline it is
    the plain difference in means. 90% interval from a district bootstrap.
    """
    d = df.dropna(subset=[value]).copy()
    d["delta"] = d[value] - d[baseline] if baseline else d[value]
    p = d.loc[d["group"] == "pilot", "delta"].to_numpy()
    c = d.loc[d["group"] == "control", "delta"].to_numpy()
    if len(p) == 0 or len(c) == 0:
        return {"effect": float("nan"), "ci90": (float("nan"), float("nan")), "n_pilot": len(p), "n_control": len(c)}
    rng = np.random.default_rng(seed)
    boots = [rng.choice(p, len(p)).mean() - rng.choice(c, len(c)).mean() for _ in range(n_boot)]
    return {"effect": float(p.mean() - c.mean()), "ci90": tuple(float(x) for x in np.percentile(boots, [5, 95])),
            "n_pilot": len(p), "n_control": len(c)}


def forecast_follow_up(numbers: pd.DataFrame, obs: pd.DataFrame, outlets: pd.DataFrame) -> pd.DataFrame:
    """Sales to date against P50 by district-product."""
    s = obs.merge(outlets[["outlet_code", "district_code"]], on="outlet_code")
    sold = s.groupby(["district_code", "product_code"])["sales_qty"].sum().rename("sales_to_date")
    out = numbers.set_index(["district_code", "product_code"])[["p50", "p80"]].join(sold).fillna({"sales_to_date": 0})
    out["share_of_p50"] = out["sales_to_date"] / out["p50"].where(out["p50"] > 0)
    return out.reset_index()


def weekly_report(week_label: str, incidence: pd.DataFrame, follow_up: pd.DataFrame, moves: pd.DataFrame,
                  completeness: pd.DataFrame, caveats: list[str] | None = None, asks: list[str] | None = None) -> str:
    """Markdown weekly report in the fixed structure of plan Appendix D."""
    def pct(x: float) -> str:
        return "n/a" if pd.isna(x) else f"{100 * x:.0f}%"

    inc = incidence.set_index("group")["incidence"].to_dict()
    lines = [f"# DDI weekly report: {week_label}", "", "## Headline",
             f"- Stock-out incidence, pilot: **{pct(inc.get('pilot', np.nan))}**; control: **{pct(inc.get('control', np.nan))}**",
             f"- Pilot sales to date: {follow_up['sales_to_date'].sum():,.0f} qtl against P50 of {follow_up['p50'].sum():,.0f} qtl",
             "", "## Forecast follow-up", "", "| District | Product | Sales to date | P50 | Share of P50 |", "|---|---|---:|---:|---:|"]
    for _, r in follow_up.sort_values(["district_code", "product_code"]).iterrows():
        lines.append(f"| {r.district_code} | {r.product_code} | {r.sales_to_date:,.0f} | {r.p50:,.0f} | {pct(r.share_of_p50)} |")
    lines += ["", "## Positioning: proposed top-ups and transfers", ""]
    if moves.empty:
        lines.append("None this week.")
    else:
        lines += ["| From | To | Product | Qty (qtl) | Scope |", "|---|---|---|---:|---|"]
        lines += [f"| {m['from']} | {m['to']} | {m['product_code']} | {m['qty']:,.1f} | {m['scope']} |" for _, m in moves.iterrows()]
    lines += ["", "## Data quality",
              f"- Pilot log completeness: {pct(completeness['completeness'].mean())}; "
              f"outlets below 80%: {', '.join(completeness.loc[completeness['completeness'] < 0.8, 'outlet_code']) or 'none'}",
              "", "## Caveats", *[f"- {c}" for c in (caveats or ["None recorded."])],
              "", "## Asks", *[f"- {a}" for a in (asks or ["None."])], ""]
    return "\n".join(lines)
