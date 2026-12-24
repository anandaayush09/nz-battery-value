"""Average the two kinds of model, and search for better LightGBM settings.

The settings to try and the rule were fixed before the first run. A setting is picked
on 2021 and 2022 only and then judged on 2023 and 2024. The average itself, and the
ridge penalty of 1000, were chosen after seeing results on all four years, so no year
here is fully unseen. Nothing after 2024 is read.
"""

import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from nz_battery.backtest import DEVELOPMENT, load, run
from nz_battery.baselines import Days
from nz_battery.dispatch import Battery
from nz_battery.improve import CURRENT, against, worst_days
from nz_battery.models import Spec
from nz_battery.study import (
    TRAIN_FROM,
    errors,
    fingerprint,
    money,
    pay,
    saved_forecast,
)

CHECKED_FROM = date(2023, 1, 1)  # settings are picked on the days before this
TRIALS = 20
TREES = Spec("lightgbm", use_operator=True, transform="asinh", size=15)
SEARCH: dict[str, tuple[Any, ...]] = {
    "num_leaves": (7, 15, 31),
    "n_estimators": (200, 400, 800),
    "learning_rate": (0.02, 0.05, 0.1),
    "min_child_samples": (20, 50, 200),
    "reg_lambda": (0, 1, 10),
    "colsample_bytree": (0.7, 1.0),
    "objective": ("regression", "huber"),  # huber gives spikes less say
}
# The settings the final comparison already used.
USUAL: dict[str, Any] = {
    "num_leaves": 15,
    "n_estimators": 400,
    "learning_rate": 0.05,
    "min_child_samples": 50,
    "reg_lambda": 0,
    "colsample_bytree": 1.0,
    "objective": "regression",
}


def trials(count: int = TRIALS, seed: int = 0) -> list[dict[str, Any]]:
    """Different random settings, none of them the usual one."""
    rng = np.random.default_rng(seed)
    found: list[dict[str, Any]] = []
    while len(found) < count:
        picked = {
            name: values[int(rng.integers(len(values)))]
            for name, values in SEARCH.items()
        }
        if picked != USUAL and picked not in found:
            found.append(picked)
    return found


def average(one: Days, other: Days) -> dict[date, np.ndarray]:
    """Half of each forecast, on the days both have."""
    return {d: (one[d] + other[d]) / 2 for d in one if d in other}


def _trial(
    cache: Path, actual: Days, operator: Days, params: dict[str, Any]
) -> dict[date, np.ndarray]:
    first, last = DEVELOPMENT
    return saved_forecast(cache, actual, operator, first, last, TREES, params=params)


def run_tuning(data_dir: Path, node: str, workers: int = 3) -> Path:
    first, last = DEVELOPMENT  # nothing after this is read
    actual, operator = load(data_dir, TRAIN_FROM, last, node)
    battery = Battery()
    cache = data_dir / "model_cache" / fingerprint(actual, operator, first, last)

    made = {
        "ridge_100": saved_forecast(cache, actual, operator, first, last, CURRENT),
        "ridge_1000": saved_forecast(
            cache, actual, operator, first, last, replace(CURRENT, size=1000)
        ),
        "lightgbm": saved_forecast(cache, actual, operator, first, last, TREES),
    }
    made["average_ridge_100"] = average(made["ridge_100"], made["lightgbm"])
    made["average_ridge_1000"] = average(made["ridge_1000"], made["lightgbm"])

    table = run(actual, operator, first, last, battery)
    ceiling = table.filter(table["method"] == "ceiling").sort("day")
    days = ceiling["day"].to_list()
    ceiling_money = ceiling["revenue"].to_numpy()
    picking = np.array([d < CHECKED_FROM for d in days])

    settings = trials()
    tried: list[dict[str, Any]] = [{}] * len(settings)
    forecasts: list[dict[date, np.ndarray]] = [{}] * len(settings)
    with ProcessPoolExecutor(workers) as pool:
        jobs = {
            pool.submit(_trial, cache, actual, operator, params): k
            for k, params in enumerate(settings)
        }
        for number, job in enumerate(as_completed(jobs), start=1):
            k = jobs[job]
            forecasts[k] = job.result()
            alone = pay(forecasts[k], actual, days, battery)
            mixed = pay(
                average(made["ridge_1000"], forecasts[k]), actual, days, battery
            )
            tried[k] = {
                "settings": settings[k],
                "alone_picking_years": float(alone[picking].mean() * 365),
                "average_picking_years": float(mixed[picking].mean() * 365),
                "average_checked_years": float(mixed[~picking].mean() * 365),
            }
            print(f"{number}/{len(settings)} settings done", flush=True)

    best = max(range(len(tried)), key=lambda k: tried[k]["average_picking_years"])
    made["tuned_lightgbm"] = forecasts[best]
    made["average_ridge_1000_tuned"] = average(made["ridge_1000"], forecasts[best])

    earned = {name: pay(v, actual, days, battery) for name, v in made.items()}
    base = earned["ridge_100"]
    years = np.array([d.year for d in days])
    variants = {
        name: {
            **money(value, battery, ceiling_money),
            "worst_days_average": worst_days(value),
            "by_year": {
                str(year): float(value[years == year].mean() * 365)
                for year in sorted(set(years.tolist()))
            },
            "price_error_mae": errors(made[name], actual, days)["mae"],
            "against_current": None if name == "ridge_100" else against(value, base),
        }
        for name, value in earned.items()
    }
    tuned, plain = earned["average_ridge_1000_tuned"], earned["average_ridge_1000"]
    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(days),
        "picked_on_days_before": CHECKED_FROM.isoformat(),
        "best_settings": settings[best],
        "tuned_against_usual_on_checked_years": against(
            tuned[~picking], plain[~picking]
        ),
        "average_against_ridge_1000": against(plain, earned["ridge_1000"]),
        "variants": variants,
        "trials": tried,
        "note": "the average was proposed after results on these years had been seen; "
        "gains are optimistic",
    }
    out = Path("results") / "tuning_development.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return out
