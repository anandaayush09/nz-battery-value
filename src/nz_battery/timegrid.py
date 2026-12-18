"""New Zealand trading periods: half hours counted from local midnight."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

NZ = ZoneInfo("Pacific/Auckland")


def periods_in_day(day: date) -> int:
    """48 on most days, 50 when clocks go back and 46 when they go forward."""
    start = datetime.combine(day, datetime.min.time(), NZ)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), NZ)
    return int(end.timestamp() - start.timestamp()) // 1800


def clock_slots(day: date) -> np.ndarray:
    """The local clock half hour (0 to 47) of every trading period of a day."""
    midnight = datetime.combine(day, datetime.min.time(), NZ).astimezone(UTC)
    local = [
        (midnight + timedelta(minutes=30 * k)).astimezone(NZ)
        for k in range(periods_in_day(day))
    ]
    return np.array([t.hour * 2 + t.minute // 30 for t in local])


def days(first: date, last: date) -> Iterator[date]:
    for offset in range((last - first).days + 1):
        yield first + timedelta(days=offset)
