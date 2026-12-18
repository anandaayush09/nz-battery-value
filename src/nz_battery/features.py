"""Inputs for the models: one row per half hour, built from what was known in time."""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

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
)
PRICE_GAPS = ("operator_minus_mean", "operator_error")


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
) -> Table:
    """One block of rows per delivery day from first to last.

    lag: actual prices are known up to this many days before delivery. A day is
    left out if it has no operator forecast (the plan drops it for every method)
    or if its look back is incomplete.
    """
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
        names = tuple(columns)
        n = len(actual[day])
        x.append(
            np.column_stack([np.broadcast_to(value, n) for value in columns.values()])
        )
        y.append(actual[day])
        kept.append(day)
    return Table(names, kept, x, y)
