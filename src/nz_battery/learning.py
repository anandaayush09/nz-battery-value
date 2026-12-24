"""Does the network earn more when it learns from more days or more grid points?

One network (width 256, squared error, from October 2018) is fitted with a quarter,
a half and all of its learning days, and with 1, 5, 10 and 30 grid points. Nothing
is picked here, so every step is judged on all of 2021 to 2024: a step counts as
real only if the 95% interval of its daily difference is above zero. Nothing after
2024 is read.
"""

import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np

from nz_battery import deep, network
from nz_battery.backtest import DEVELOPMENT, load, run
from nz_battery.dispatch import Battery
from nz_battery.improve import CURRENT, against
from nz_battery.network import Rows
from nz_battery.study import (
    TRAIN_FROM,
    errors,
    fingerprint,
    money,
    pay,
    saved_forecast,
)
from nz_battery.tune import TREES, average

WIDTH = 256
SETTINGS: dict[str, tuple[int, float]] = {  # name: (grid points, share of days)
    "days_quarter": (30, 0.25),
    "days_half": (30, 0.5),
    "points_1": (1, 1.0),
    "points_5": (5, 1.0),
    "points_10": (10, 1.0),
    "points_30": (30, 1.0),  # all days, all points: the earlier run's best network
}
STEPS: dict[str, tuple[str, str]] = {  # name: (smaller, larger)
    "days_quarter_to_half": ("days_quarter", "days_half"),
    "days_half_to_all": ("days_half", "points_30"),
    "days_quarter_to_all": ("days_quarter", "points_30"),
    "points_1_to_5": ("points_1", "points_5"),
    "points_5_to_10": ("points_5", "points_10"),
    "points_10_to_30": ("points_10", "points_30"),
    "points_1_to_30": ("points_1", "points_30"),
}


def run_curve(data_dir: Path, node: str) -> Path:
    first, last = DEVELOPMENT  # nothing after this is read
    actual, operator = load(data_dir, TRAIN_FROM, last, node)
    battery = Battery()
    cache = data_dir / "model_cache" / fingerprint(actual, operator, first, last)

    points = deep.choose_points(data_dir, node, max(n for n, _ in SETTINGS.values()))
    print(f"{len(points)} grid points: {' '.join(points)}", flush=True)
    tables: dict[str, Rows] = {}
    for number, point in enumerate(points, start=1):
        tables[point] = deep.point_rows(data_dir, point)
        print(f"{number}/{len(points)} {point}", flush=True)

    digest = hashlib.sha256(Path(str(network.__file__)).read_bytes())
    for point in points:
        digest.update(point.encode() + tables[point].prices.tobytes())
    kept = data_dir / "model_cache" / f"curve_{digest.hexdigest()[:16]}"

    table = run(actual, operator, first, last, battery)
    ceiling = table.filter(table["method"] == "ceiling").sort("day")
    days = ceiling["day"].to_list()
    ceiling_money = ceiling["revenue"].to_numpy()

    made: dict[str, dict[date, np.ndarray]] = {}
    for name, (count, share) in SETTINGS.items():
        used = {p: tables[p] for p in points[:count]}  # the most unlike come first
        made[name] = network.walk_forward(
            used,
            node,
            network.OPERATOR_FROM,
            first,
            last,
            width=WIDTH,
            huber=False,
            cache=kept / name,
            share=share,
        )
        print(f"{name} done", flush=True)

    ridge = saved_forecast(cache, actual, operator, first, last, CURRENT)
    trees = saved_forecast(cache, actual, operator, first, last, TREES)
    references = {"ridge_100": ridge, "average_ridge_trees": average(ridge, trees)}
    earned = {
        n: pay(v, actual, days, battery) for n, v in {**made, **references}.items()
    }
    years = np.array([d.year for d in days])

    def row(name: str) -> dict[str, object]:
        value = earned[name]
        return {
            **money(value, battery, ceiling_money),
            "by_year": {
                str(y): float(value[years == y].mean() * 365)
                for y in sorted(set(years.tolist()))
            },
            "price_error_mae": errors({**made, **references}[name], actual, days)[
                "mae"
            ],
        }

    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(days),
        "width": WIDTH,
        "grid_points": points,
        "settings": {
            name: {"grid_points": count, "share_of_days": share, **row(name)}
            for name, (count, share) in SETTINGS.items()
        },
        "references": {name: row(name) for name in references},
        "steps": {
            name: against(earned[larger], earned[smaller])
            for name, (smaller, larger) in STEPS.items()
        },
        "largest_against": {
            name: against(earned["points_30"], earned[name]) for name in references
        },
        "note": "networks are refitted every quarter, ridge and trees every month; "
        "points_30 and points_1 repeat two variants of the earlier run",
    }
    out = Path("results") / "learning_curve_development.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return out
