"""Does more information earn more? Development years only.

Each group of inputs is added on its own to the current ones and compared with a
model that has the same penalty and lacks only that group. The groups, the penalties
and the rule for keeping a group were fixed before the first run.
"""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from nz_battery import holidays, lakes, weather
from nz_battery.backtest import DEVELOPMENT, complete_days, load, run
from nz_battery.baselines import Days
from nz_battery.dispatch import Battery
from nz_battery.holdout import read_node
from nz_battery.improve import CURRENT, against, holm, p_value, worst_days
from nz_battery.study import (
    TRAIN_FROM,
    errors,
    fingerprint,
    money,
    pay,
    saved_forecast,
)

PENALTIES = (1000, 3000)
ENOUGH = 40  # half hours the morning run must reach for a day to be used
OTHER_POINTS = {"ben": "BEN2201", "hay": "HAY2201"}
Extra = dict[str, dict[date, np.ndarray]]


def gaps(name: str, other: Days, forecast: Days) -> Extra:
    """How another forecast differs, by half hour and on average over the day."""
    shared = [d for d in forecast if d in other]
    apart = {d: other[d] - forecast[d] for d in shared}
    mean = {d: np.full(len(v), v.mean()) for d, v in apart.items()}
    return {name: apart, f"{name}_mean": mean}


def holiday_inputs(forecast: Days) -> Extra:
    flags = {
        d: np.full(len(v), float(d in holidays.public_holidays(d.year)))
        for d, v in forecast.items()
    }
    return {"holiday": flags}


def grid_point_inputs(data_dir: Path, forecast: Days, node: str) -> Extra:
    folder = data_dir / "processed" / "day_ahead"
    out: Extra = {}
    for short, point in OTHER_POINTS.items():
        other = complete_days(
            read_node(
                folder, TRAIN_FROM, DEVELOPMENT[1], point, Path("."), scoring=False
            )
        )
        out |= gaps(f"gap_{short}", other, forecast)
    return out


def changes(early: pl.DataFrame, forecast: Days) -> Extra:
    """The 14:30 forecast minus the one of the same morning.

    The morning run stops before midnight: the half hours it does not reach count as
    unchanged. A day it barely covers is left out.
    """
    apart: dict[date, np.ndarray] = {}
    mean: dict[date, np.ndarray] = {}
    for (day,), rows in early.group_by("trade_date"):
        assert isinstance(day, date)
        if day not in forecast or rows.height < ENOUGH:
            continue
        seen = rows["period"].to_numpy() - 1
        change = np.zeros(len(forecast[day]))
        change[seen] = forecast[day][seen] - rows["price"].to_numpy()
        apart[day] = change
        mean[day] = np.full(len(change), change[seen].mean())
    return {"change_since_morning": apart, "change_since_morning_mean": mean}


def change_inputs(data_dir: Path, forecast: Days, node: str) -> Extra:
    folder = data_dir / "processed" / "morning"
    early = read_node(
        folder, TRAIN_FROM, DEVELOPMENT[1], node, Path("."), scoring=False
    )
    return changes(early, forecast)


def groups(data_dir: Path, forecast: Days, node: str) -> dict[str, Extra]:
    last = DEVELOPMENT[1]
    return {
        "grid_points": grid_point_inputs(data_dir, forecast, node),
        "holidays": holiday_inputs(forecast),
        "forecast_changes": change_inputs(data_dir, forecast, node),
        "weather": weather.load(data_dir, TRAIN_FROM, last),
        "lake_levels": lakes.load(data_dir, TRAIN_FROM, last),
    }


def run_information(data_dir: Path, node: str) -> Path:
    first, last = DEVELOPMENT  # nothing after this is read
    actual, operator = load(data_dir, TRAIN_FROM, last, node)
    battery = Battery()
    cache = data_dir / "model_cache" / fingerprint(actual, operator, first, last)
    inputs = groups(data_dir, operator, node)

    made: dict[str, dict[date, np.ndarray]] = {}

    def forecast(name: str, size: int, extra: Extra | None) -> None:
        spec = replace(CURRENT, size=size)
        made[name] = saved_forecast(
            cache, actual, operator, first, last, spec, extra=extra
        )
        print(f"{name} done", flush=True)

    for size in PENALTIES:
        forecast(f"control_{size}", size, None)
        for group, extra in inputs.items():
            forecast(f"{group}_{size}", size, extra)

    table = run(actual, operator, first, last, battery)
    ceiling = table.filter(table["method"] == "ceiling").sort("day")
    scored = ceiling["day"].to_list()
    all_days = pay(made["control_1000"], actual, scored, battery)
    # Every comparison is on the days that all variants forecast.
    days = [d for d in scored if all(d in values for values in made.values())]
    if len(days) < 0.9 * len(scored):
        raise ValueError(f"only {len(days)} of {len(scored)} days have every input")
    ceiling_money = ceiling.filter(ceiling["day"].is_in(days))["revenue"].to_numpy()
    earned = {n: pay(v, actual, days, battery) for n, v in made.items()}

    def gain(name: str) -> np.ndarray:
        return np.asarray(earned[name] - earned[f"control_{name.rsplit('_', 1)[1]}"])

    chosen = {
        group: max(
            (f"{group}_{size}" for size in PENALTIES),
            key=lambda n: float(earned[n].mean()),
        )
        for group in inputs
    }
    p_values = {group: p_value(gain(name)) for group, name in chosen.items()}
    significant = holm(p_values)
    kept = [g for g, n in chosen.items() if g in significant and gain(n).mean() > 0]
    if len(kept) >= 2:
        together: Extra = {k: v for g in kept for k, v in inputs[g].items()}
        for size in PENALTIES:
            name = f"together_{size}"
            forecast(name, size, together)
            days_missing = [d for d in days if d not in made[name]]
            if days_missing:
                raise ValueError(f"{name} lacks days that its parts have")
            earned[name] = pay(made[name], actual, days, battery)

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
            "against_control": None
            if name.startswith("control")
            else against(value, value - gain(name)),
        }
        for name, value in earned.items()
    }
    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(days),
        "days_left_out": len(scored) - len(days),
        "control_1000_on_all_days_per_mw_year": float(all_days.mean() * 365),
        "days_without_input": {
            group: sum(
                any(d not in values for values in extra.values())
                for d in operator
                if TRAIN_FROM <= d <= last
            )
            for group, extra in inputs.items()
        },
        "variants": variants,
        "groups": {
            group: {
                "best_variant": name,
                "p_value": p_values[group],
                "kept": group in kept,
            }
            for group, name in chosen.items()
        },
        "note": "groups and the rule were fixed before the run; these years had been "
        "used before, so any gain is optimistic. Lake levels are published once a "
        "year, so that group could not be used live yet",
        "credit": "Weather data by Open-Meteo.com (CC BY 4.0); prices, forecasts and "
        "lake storage from the Electricity Authority (CC BY 4.0)",
    }
    out = Path("results") / "information_development.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return out
