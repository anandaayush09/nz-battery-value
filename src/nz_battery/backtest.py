"""Plan every day with every forecast and pay each plan at actual prices."""

import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from nz_battery.baselines import METHODS, Days, forecasts
from nz_battery.dispatch import Battery, plan, revenue
from nz_battery.forecasts import load_day_ahead
from nz_battery.prices import load_prices
from nz_battery.timegrid import days, periods_in_day

DEVELOPMENT = (date(2021, 1, 1), date(2024, 12, 31))
HISTORY = timedelta(days=40)  # enough for the longest look back

# The main case and the checks the evaluation plan names.
CASES: dict[str, tuple[Battery, int]] = {
    "main": (Battery(), 2),
    "storage_4_mwh": (Battery(energy_mwh=4.0), 2),
    "cycle_cost_10": (Battery(cycle_cost=10.0), 2),
    "cycle_cost_20": (Battery(cycle_cost=20.0), 2),
    "prices_known_7_days_back": (Battery(), 7),
}


def complete_days(frame: pl.DataFrame) -> dict[date, np.ndarray]:
    """Days that have every trading period, as one price per period."""
    out = {}
    for (day,), group in frame.group_by("trade_date", maintain_order=True):
        assert isinstance(day, date)
        expected = periods_in_day(day)
        if group.height == expected and group["period"].max() == expected:
            out[day] = group["price"].to_numpy()
    return out


def load(
    data_dir: Path,
    first: date,
    last: date,
    node: str,
    repo: Path = Path("."),
    *,
    scoring: bool = False,
) -> tuple[dict[date, np.ndarray], dict[date, np.ndarray]]:
    """Actual prices and operator forecasts. The holdout lock applies to both."""
    loaders: tuple[Callable[..., pl.DataFrame], ...] = (load_prices, load_day_ahead)
    actual, operator = (
        complete_days(
            loader(data_dir, first - HISTORY, last, node, repo, scoring=scoring)
        )
        for loader in loaders
    )
    return actual, operator


def run(
    actual: Days,
    operator: Days,
    first: date,
    last: date,
    battery: Battery | None = None,
    lag: int = 2,
) -> pl.DataFrame:
    """Revenue of each method on each day that has a complete operator forecast."""
    battery = battery or Battery()
    rows = []
    for day in days(first, last):
        if day not in operator:
            continue
        made = {"ceiling": actual[day], **forecasts(day, actual, operator, lag)}
        for method, forecast in made.items():
            earned = revenue(plan(forecast, battery), actual[day], battery)
            rows.append({"day": day, "method": method, "revenue": earned})
    return pl.DataFrame(rows)


def summarise(table: pl.DataFrame, power_mw: float = 1.0) -> pl.DataFrame:
    """Revenue per MW per year, and as a share of the ceiling."""
    ceiling = table.filter(pl.col("method") == "ceiling")["revenue"].sum()
    totals = table.group_by("method").agg(
        days=pl.len(),
        per_mw_year=pl.col("revenue").mean() * 365 / power_mw,
        capture=pl.col("revenue").sum() / ceiling,
    )
    order = pl.DataFrame({"method": METHODS})
    return order.join(totals, on="method", how="left", maintain_order="left")


def development_baselines(data_dir: Path, node: str, out: Path) -> dict[str, object]:
    """Run the baselines on the development years and save the yearly figures."""
    first, last = DEVELOPMENT
    actual, operator = load(data_dir, first, last, node)
    cases = {}
    for name, (battery, lag) in CASES.items():
        table = run(actual, operator, first, last, battery, lag)
        dated = table.with_columns(year=pl.col("day").dt.year())
        by_year = dated.partition_by("year", as_dict=True, include_key=False)
        cases[name] = {
            "all_years": summarise(table, battery.power_mw).to_dicts(),
            "by_year": {
                str(year): summarise(part, battery.power_mw).to_dicts()
                for (year,), part in sorted(by_year.items())
            },
        }
        print(f"{name} done", flush=True)
    result: dict[str, object] = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "units": "per_mw_year is NZD per MW per year; capture is share of ceiling",
        "cases": cases,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return result
