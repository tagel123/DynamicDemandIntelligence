"""Command line for operators: `ddi --help`."""
from __future__ import annotations

import json
from pathlib import Path

import click
import pandas as pd

from . import pipeline
from .contracts import CONTRACTS
from .store import Store


@click.group()
@click.option("--db", envvar="DDI_DATABASE_URL", default="sqlite:///ddi.db", show_default=True, help="Database URL")
@click.pass_context
def main(ctx, db):
    """District Demand Intelligence: pilot toolkit."""
    ctx.obj = Store(db)


@main.command()
@click.argument("table", type=click.Choice(sorted(CONTRACTS)))
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@click.option("--append", is_flag=True, help="Append instead of replacing the table")
@click.pass_obj
def load(store, table, path, append):
    """Validate a CSV/XLSX against its contract and load it. Rejects go to quarantine_<table>."""
    df = pd.read_excel(path) if path.endswith((".xlsx", ".xls")) else pd.read_csv(path, dtype=str)
    r = pipeline.load(store, table, df, "append" if append else "replace")
    click.echo(f"{table}: {r['accepted']} accepted, {r['rejected']} quarantined")


@main.command("prepare-history")
@click.option("--threshold", default=0.95, show_default=True, help="Sales/supplied ratio that marks a season censored")
@click.pass_obj
def prepare_history(store, threshold):
    """Apply the crosswalk and censoring correction to the sales history."""
    h = pipeline.prepare_history(store, threshold)
    click.echo(f"{len(h)} rows; {int(h['censored'].sum())} censored district-seasons corrected")


@main.command("review-preorders")
@click.option("--start", help="Capture window start (YYYY-MM-DD)")
@click.option("--end", help="Capture window end (YYYY-MM-DD)")
@click.pass_obj
def review_preorders(store, start, end):
    """Flag duplicates, out-of-scope and implausible pre-orders (nothing is dropped)."""
    rev = pipeline.review_preorders(store, start, end)
    click.echo(rev["status"].value_counts().to_string())


@main.command()
@click.option("--season", type=int, required=True)
@click.option("--preorder-weight", default=0.25, show_default=True)
@click.option("--backtest-seasons", default=2, show_default=True)
@click.pass_obj
def forecast(store, season, preorder_weight, backtest_seasons):
    """Backtest, choose a method and publish draft P50/P80 numbers."""
    numbers, rec = pipeline.run_forecast(store, season, preorder_weight, backtest_seasons)
    click.echo(json.dumps({k: rec[k] for k in ("run_id", "method", "beats_baselines", "backtest")}, indent=2))
    click.echo(f"{len(numbers)} district-product numbers saved as draft")


@main.command()
@click.option("--run-id", required=True)
@click.option("--by", required=True, help="Name of the signing commercial lead")
@click.pass_obj
def signoff(store, run_id, by):
    """Sign and lock a forecast run (step S5)."""
    n = pipeline.signoff(store, run_id, by)
    click.echo(f"signed {n} numbers")


@main.command()
@click.option("--season", type=int, required=True)
@click.option("--t0", required=True, help="First planting date in pilot districts (YYYY-MM-DD)")
@click.option("--service-level", default=0.5, show_default=True, help="0 = position at P50, 1 = at P80")
@click.option("--plan-date", help="Date the plan is issued, to flag lead times that are too short")
@click.option("--xlsx", type=click.Path(dir_okay=False), help="Write the worksheet for logistics")
@click.pass_obj
def allocate(store, season, t0, service_level, plan_date, xlsx):
    """Build the outlet allocation and transfer worksheet from signed numbers."""
    ws, summary = pipeline.allocate(store, season, t0, service_level, plan_date)
    if xlsx:
        pipeline.export_worksheet(ws, summary, xlsx)
    click.echo(summary.to_string(index=False))


@main.command()
@click.option("--as-of", required=True)
@click.pass_obj
def topups(store, as_of):
    """Propose in-season top-ups and surplus-to-deficit transfers."""
    click.echo(pipeline.topups(store, as_of).to_string(index=False))


@main.command()
@click.option("--season", type=int, required=True)
@click.option("--week", type=int, required=True)
@click.option("--start", required=True)
@click.option("--end", required=True)
@click.option("--out", type=click.Path(dir_okay=False))
@click.pass_obj
def report(store, season, week, start, end, out):
    """Generate the weekly monitoring report (markdown)."""
    md = pipeline.weekly_report(store, season, week, start, end)
    if out:
        Path(out).write_text(md)
    click.echo(md)


@main.command()
@click.option("--season", type=int, required=True)
@click.pass_obj
def evaluate(store, season):
    """Season evaluation: M1, M2, M3 and positioning error, pilot against control."""
    click.echo(json.dumps(pipeline.evaluate(store, season), indent=2, default=str))


@main.command()
@click.option("--out", type=click.Path(file_okay=False), default="demo-output", show_default=True)
@click.option("--seed", default=42, show_default=True)
def demo(out, seed):
    """Run the whole season end to end on SYNTHETIC data."""
    from .demo import run_demo
    summary = run_demo(Path(out), seed)
    click.echo(summary)


if __name__ == "__main__":
    main()
