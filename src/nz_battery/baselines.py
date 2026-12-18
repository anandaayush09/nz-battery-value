"""Price forecasts that need no model, built only from what was known."""

from collections.abc import Mapping
from datetime import date, timedelta

import numpy as np

from nz_battery.timegrid import clock_slots

METHODS = ("ceiling", "last_week", "typical_day", "operator", "corrected_operator")
WINDOW = 28  # days of history for the typical day and the correction
Days = Mapping[date, np.ndarray]  # one price per trading period of each day


def to_slots(values: np.ndarray, day: date) -> np.ndarray:
    """A day's values by clock half hour: 48 numbers.

    A half hour that happened twice gets the average; a skipped one is NaN.
    """
    slots = clock_slots(day)
    out = np.full(48, np.nan)
    for slot in np.unique(slots):
        out[slot] = values[slots == slot].mean()
    return out


def from_slots(values: np.ndarray, day: date) -> np.ndarray:
    """One value per trading period of a day, matched by local clock time.

    A half hour the source did not have takes the one before it.
    """
    filled = values.copy()
    for slot in range(1, 48):
        if np.isnan(filled[slot]):
            filled[slot] = filled[slot - 1]
    return np.asarray(filled[clock_slots(day)])


def forecasts(
    day: date, actual: Days, operator: Days, lag: int = 2
) -> dict[str, np.ndarray]:
    """The four baseline forecasts for one delivery day.

    lag: actual prices are known up to this many days before delivery.
    """
    week_before = day - timedelta(days=7)
    if lag > 7:
        raise ValueError("last week's prices would not be known yet")
    known = [day - timedelta(days=k) for k in range(lag, lag + WINDOW)]
    prices = np.array([to_slots(actual[d], d) for d in known])
    errors = np.array(
        [to_slots(actual[d] - operator[d], d) for d in known if d in operator]
    )
    return {
        "last_week": from_slots(to_slots(actual[week_before], week_before), day),
        "typical_day": from_slots(np.nanmedian(prices, axis=0), day),
        "operator": operator[day],
        "corrected_operator": operator[day]
        + from_slots(np.nanmedian(errors, axis=0), day),
    }
