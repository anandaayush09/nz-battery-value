"""Several possible price days: today's forecast plus the errors of earlier days."""

from bisect import bisect_right
from datetime import date, timedelta

import numpy as np

from nz_battery.baselines import Days, from_slots, to_slots

COUNT = 100  # earlier days, so 100 futures


def past_errors(made: Days, actual: Days) -> dict[date, np.ndarray]:
    """What the forecast missed on each day, by clock half hour."""
    return {d: to_slots(actual[d] - made[d], d) for d in sorted(made) if d in actual}


def futures(
    day: date,
    forecast: np.ndarray,
    errors: dict[date, np.ndarray],
    *,
    count: int = COUNT,
    lag: int = 2,
) -> np.ndarray:
    """One row per earlier day: the forecast plus what was missed that day.

    Only days whose actual price was known when the plan was made are used. errors
    must be in date order, as past_errors returns it.
    """
    known = list(errors)
    end = bisect_right(known, day - timedelta(days=lag))
    if end < count:
        raise ValueError(f"only {end} past errors for {day}, {count} needed")
    return np.array(
        [forecast + from_slots(errors[d], day) for d in known[end - count : end]]
    )
