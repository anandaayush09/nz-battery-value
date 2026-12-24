"""Inputs for the models: one row per half hour, built from what was known in time."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from scipy.stats import rankdata

from nz_battery.baselines import WINDOW, Days, from_slots, to_slots
from nz_battery.timegrid import clock_slots, days

# Columns that hold a price, and columns that hold a gap between two prices.
PRICE_LEVELS = (
    "price_lag",
    "price_week_before",
    "typical",
    "last_day_mean",
    "last_day_max",
    "week_mean",
    "operator",
    "operator_day_mean",
    "operator_day_max",
    "operator_day_min",
    "operator_before",
    "operator_after",
)
PRICE_GAPS = (
    "operator_minus_mean",
    "operator_error",
    "operator_day_range",
    "gap_ben",
    "gap_ben_mean",
    "gap_hay",
    "gap_hay_mean",
    "change_since_morning",
    "change_since_morning_mean",
)
HOUR = 2  # trading periods


def day_shape(forecast: np.ndarray) -> dict[str, float | np.ndarray]:
    """Where each half hour of the operator forecast sits in its day."""
    n = len(forecast)
    at = np.arange(n)
    return {
        "operator_day_max": forecast.max(),
        "operator_day_min": forecast.min(),
        "operator_day_range": np.ptp(forecast),
        "operator_rank": (rankdata(forecast) - 1) / (n - 1),
        "operator_before": forecast[np.maximum(at - HOUR, 0)],
        "operator_after": forecast[np.minimum(at + HOUR, n - 1)],
    }


@dataclass(frozen=True)
class Table:
    names: tuple[str, ...]
    days: list[date]
    x: list[np.ndarray]  # for each day: (trading periods, columns)
    y: list[np.ndarray]  # for each day: the actual prices


def build(
    actual: Days,
    operator: Days,
    first: date,
    last: date,
    *,
    lag: int = 2,
    use_operator: bool,
    shape: bool = False,
    extra: Mapping[str, Days] | None = None,
) -> Table:
    """One block of rows per delivery day from first to last.

    lag: actual prices are known up to this many days before delivery. A day is
    left out if it has no operator forecast (the plan drops it for every method),
    if its look back is incomplete, or if an extra input has nothing for it.

    extra: more inputs by name, one value per trading period of each day. Each must
    already hold only what was known when that day was planned.
    """
    if shape and not use_operator:
        raise ValueError("the shape of the day comes from the operator forecast")
    if not 2 <= lag <= 7:
        raise ValueError("actual prices are known from 2 to 7 days before delivery")
    slots_of = {d: to_slots(values, d) for d, values in actual.items()}
    errors_of = {
        d: to_slots(actual[d] - operator[d], d) for d in operator if d in actual
    }
    names: tuple[str, ...] = ()
    kept: list[date] = []
    x: list[np.ndarray] = []
    y: list[np.ndarray] = []
    for day in days(first, last):
        known = [day - timedelta(days=k) for k in range(lag, lag + WINDOW)]
        errors = [errors_of[d] for d in known if d in errors_of]
        complete = day in actual and all(d in actual for d in known)
        if day not in operator or not complete or not errors:
            continue
        if extra and any(day not in values for values in extra.values()):
            continue
        angle = 2 * np.pi * day.timetuple().tm_yday / 365.25
        latest = actual[known[0]]
        typical = np.nanmedian([slots_of[d] for d in known], axis=0)
        columns = {
            "slot": clock_slots(day),
            "weekday": day.weekday(),
            "year_sin": np.sin(angle),
            "year_cos": np.cos(angle),
            "price_lag": from_slots(slots_of[known[0]], day),
            "price_week_before": from_slots(slots_of[day - timedelta(days=7)], day),
            "typical": from_slots(typical, day),
            "last_day_mean": latest.mean(),
            "last_day_max": latest.max(),
            "week_mean": np.mean([actual[d].mean() for d in known[:7]]),
        }
        if use_operator:
            forecast = operator[day]
            columns["operator"] = forecast
            columns["operator_day_mean"] = forecast.mean()
            columns["operator_minus_mean"] = forecast - forecast.mean()
            columns["operator_error"] = from_slots(np.nanmedian(errors, axis=0), day)
        if shape:
            columns |= day_shape(operator[day])
        for name, values in (extra or {}).items():
            columns[name] = values[day]
        names = tuple(columns)
        n = len(actual[day])
        x.append(
            np.column_stack([np.broadcast_to(value, n) for value in columns.values()])
        )
        y.append(actual[day])
        kept.append(day)
    return Table(names, kept, x, y)
