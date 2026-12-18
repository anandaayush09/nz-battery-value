"""New Zealand trading periods: half hours counted from local midnight."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

NZ = ZoneInfo("Pacific/Auckland")


def periods_in_day(day: date) -> int:
    """48 on most days, 50 when clocks go back and 46 when they go forward."""
    start = datetime.combine(day, datetime.min.time(), NZ)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), NZ)
    return int(end.timestamp() - start.timestamp()) // 1800


def days(first: date, last: date) -> Iterator[date]:
    for offset in range((last - first).days + 1):
        yield first + timedelta(days=offset)
