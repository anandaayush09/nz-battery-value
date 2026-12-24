"""Mix a model and the operator forecast, with weights learned from the past."""

from datetime import date, timedelta

import numpy as np

from nz_battery.baselines import Days
from nz_battery.timegrid import clock_slots

WINDOW = 365  # days of history behind each month's weights


def blocks(day: date, hours: int) -> np.ndarray:
    """The block of the day, by clock time, of every trading period."""
    return np.asarray(clock_slots(day) // (2 * hours))


def weights(
    made: Days, operator: Days, actual: Days, known: list[date], hours: int
) -> np.ndarray:
    """One weight on the model for each block of the day, between 0 and 1.

    It is the weight with the smallest squared error over the known days.
    """
    block = np.concatenate([blocks(d, hours) for d in known])
    ahead = np.concatenate([made[d] - operator[d] for d in known])
    missed = np.concatenate([actual[d] - operator[d] for d in known])
    out = np.ones(24 // hours)
    for k in range(len(out)):
        mine = block == k
        size = ahead[mine] @ ahead[mine]
        if size > 0:
            out[k] = np.clip(missed[mine] @ ahead[mine] / size, 0, 1)
    return out


def mix(
    made: Days,
    operator: Days,
    actual: Days,
    scored: list[date],
    *,
    hours: int,
    lag: int = 2,
) -> dict[date, np.ndarray]:
    """w x model + (1 - w) x operator for each scored day.

    The weights are set on the first of each month, from days whose actual price
    was known when the plan for that day was made.
    """
    history = sorted(d for d in made if d in actual and d in operator)
    out: dict[date, np.ndarray] = {}
    month = None
    for day in sorted(scored):
        if day.replace(day=1) != month:
            month = day.replace(day=1)
            until = month - timedelta(days=lag)
            since = until - timedelta(days=WINDOW - 1)
            known = [d for d in history if since <= d <= until]
            if not known:
                raise ValueError(f"no past forecasts to weigh for {month:%Y-%m}")
            chosen = weights(made, operator, actual, known, hours)
        w = chosen[blocks(day, hours)]
        out[day] = w * made[day] + (1 - w) * operator[day]
    return out
