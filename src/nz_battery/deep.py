"""Does a neural network with more data earn more? Development years only.

The eight variants and the rule were fixed before the first run. A variant is picked
on 2021 and 2022 and judged on 2023 and 2024. It counts as a gain only if, on those
two years, the 95% interval of its daily difference is above zero. Nothing after 2024
is read.
"""

import hashlib
import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from nz_battery import network
from nz_battery.backtest import DEVELOPMENT, complete_days, load, run
from nz_battery.baselines import Days
from nz_battery.dispatch import Battery
from nz_battery.holdout import read_node
from nz_battery.improve import CURRENT, against, worst_days
from nz_battery.models import Spec
from nz_battery.network import OPERATOR_FROM, Rows
from nz_battery.study import (
    TRAIN_FROM,
    errors,
    fingerprint,
    money,
    pay,
    saved_forecast,
)
from nz_battery.tune import CHECKED_FROM, TREES, average

HISTORY_FROM = date(2010, 2, 10)  # after a first stretch to look back on
HISTORY_FILES = (date(2010, 1, 1), date(2018, 9, 30))  # monthly files fetched for it
POINTS = 30
SHAPE_YEARS = (date(2019, 1, 1), date(2020, 12, 31))  # used to choose grid points
WIDTHS = (64, 256)
PLANS: dict[str, tuple[bool, date]] = {  # name: (many grid points, first day used)
    "one_point": (False, OPERATOR_FROM),
    "many_points": (True, OPERATOR_FROM),
    "many_points_from_2010": (True, HISTORY_FROM),
}


def farthest(shapes: dict[str, np.ndarray], start: str, count: int) -> list[str]:
    """The start, then each time the point least like every point already taken."""
    names = sorted(shapes)
    table = np.array([shapes[n] - shapes[n].mean() for n in names])
    table /= np.linalg.norm(table, axis=1, keepdims=True)
    chosen = [names.index(start)]
    near = table @ table[chosen[0]]  # likeness to the closest point taken
    while len(chosen) < min(count, len(names)):
        near[chosen] = np.inf
        chosen.append(int(np.argmin(near)))
        near = np.maximum(near, table @ table[chosen[-1]])
    return [names[k] for k in chosen]


def choose_points(data_dir: Path, node: str, count: int = POINTS) -> list[str]:
    """Grid points with every half hour, as unlike each other as can be found."""
    listed = json.loads(Path("results/nodes.json").read_text(encoding="ascii"))
    complete = [
        point["node"]
        for point in listed["grid_points"]
        if point["half_hours_missing"] == 0
        and point["first_day"] <= OPERATOR_FROM.isoformat()
        and point["last_day"] >= DEVELOPMENT[1].isoformat()
    ]
    folder = data_dir / "processed" / "prices"
    shapes = {}
    for point in complete:
        frame = read_node(folder, *SHAPE_YEARS, point, Path("."), scoring=False)
        price = pl.col("price")
        within_day = frame.select(price - price.mean().over("trade_date"))
        shapes[point] = within_day.to_series().to_numpy()
    length = len(shapes[node])
    shapes = {n: v for n, v in shapes.items() if len(v) == length and v.std() > 0}
    return farthest(shapes, node, count)


def point_rows(data_dir: Path, point: str) -> Rows:
    """Every day of one grid point from 2010 to the end of the development years."""
    last = DEVELOPMENT[1]
    history = data_dir / "processed" / "history"
    if not any(history.glob("*.parquet")):
        raise FileNotFoundError("no earlier prices: run `nz-battery history` first")
    # The main price files start in October 2018, before the operator forecast does.
    between = (HISTORY_FILES[1] + timedelta(days=1), OPERATOR_FROM - timedelta(days=1))
    early: dict[date, np.ndarray] = {}
    for folder, (start, end) in (
        (history, HISTORY_FILES),
        (data_dir / "processed" / "prices", between),
    ):
        early.update(
            complete_days(
                read_node(folder, start, end, point, Path("."), scoring=False)
            )
        )
    actual, operator = load(data_dir, TRAIN_FROM, last, point)
    return network.day_rows({**early, **actual}, operator, HISTORY_FROM, last)


def run_network(data_dir: Path, node: str) -> Path:
    first, last = DEVELOPMENT  # nothing after this is read
    actual, operator = load(data_dir, TRAIN_FROM, last, node)
    battery = Battery()
    cache = data_dir / "model_cache" / fingerprint(actual, operator, first, last)

    points = choose_points(data_dir, node)
    print(f"{len(points)} grid points: {' '.join(points)}", flush=True)
    tables = {}
    for number, point in enumerate(points, start=1):
        tables[point] = point_rows(data_dir, point)
        print(
            f"{number}/{len(points)} {point}: {len(tables[point].days)} days",
            flush=True,
        )

    digest = hashlib.sha256(Path(str(network.__file__)).read_bytes())
    for point in points:
        digest.update(point.encode() + tables[point].prices.tobytes())
    kept = data_dir / "model_cache" / f"network_{digest.hexdigest()[:16]}"

    table = run(actual, operator, first, last, battery)
    ceiling = table.filter(table["method"] == "ceiling").sort("day")
    days = ceiling["day"].to_list()
    ceiling_money = ceiling["revenue"].to_numpy()
    picking = np.array([d < CHECKED_FROM for d in days])

    made: dict[str, dict[date, np.ndarray]] = {}
    settings: dict[str, tuple[str, int, bool]] = {}

    def fit(name: str, plan_name: str, width: int, huber: bool) -> None:
        many, since = PLANS[plan_name]
        used = tables if many else {node: tables[node]}
        made[name] = network.walk_forward(
            used,
            node,
            since,
            first,
            last,
            width=width,
            huber=huber,
            cache=kept / name,
        )
        settings[name] = (plan_name, width, huber)
        print(f"{name} done", flush=True)

    for plan_name in PLANS:
        for width in WIDTHS:
            fit(f"{plan_name}_{width}", plan_name, width, False)

    def picking_money(forecast: Days) -> float:
        return float(pay(forecast, actual, days, battery)[picking].mean())

    best = max(made, key=lambda n: picking_money(made[n]))
    fit(f"{best}_huber", settings[best][0], settings[best][1], True)
    best = max(made, key=lambda n: picking_money(made[n]))

    def saved(spec: Spec) -> dict[date, np.ndarray]:
        return saved_forecast(cache, actual, operator, first, last, spec)

    ridge = saved(replace(CURRENT, size=1000))
    trees = saved(TREES)  # the usual settings: the search in tune.py found no better
    made["ridge_100"] = saved(CURRENT)
    made["ridge_1000"] = ridge
    made["average_ridge_trees"] = average(ridge, trees)
    made["average_with_network"] = {
        d: (made[best][d] + ridge[d] + trees[d]) / 3 for d in days
    }

    earned = {name: pay(v, actual, days, battery) for name, v in made.items()}
    years = np.array([d.year for d in days])
    references = ("ridge_100", "ridge_1000", "average_ridge_trees")
    variants = {}
    for name, value in earned.items():
        checked = {
            other: against(value[~picking], earned[other][~picking])
            for other in references
            if other != name
        }
        variants[name] = {
            **money(value, battery, ceiling_money),
            "worst_days_average": worst_days(value),
            "by_year": {
                str(year): float(value[years == year].mean() * 365)
                for year in sorted(set(years.tolist()))
            },
            "price_error_mae": errors(made[name], actual, days)["mae"],
            "on_checked_years_against": checked,
        }
    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(days),
        "grid_points": points,
        "best_network": best,
        "picked_on_days_before": CHECKED_FROM.isoformat(),
        "variants": variants,
        "note": "networks are refitted every quarter, ridge and trees every month; "
        "these years had been used before, so any gain is optimistic",
    }
    out = Path("results") / "network_development.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return out
