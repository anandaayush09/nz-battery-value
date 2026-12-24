"""New Zealand national public holidays, all of them known long before the day.

Regional anniversary days are left out. Matariki dates are those listed by
Employment New Zealand.
"""

from datetime import date, timedelta

MATARIKI = {
    2022: date(2022, 6, 24),
    2023: date(2023, 7, 14),
    2024: date(2024, 6, 28),
    2025: date(2025, 6, 20),
    2026: date(2026, 7, 10),
}
ONE_OFF = {date(2022, 9, 26)}  # memorial day for Queen Elizabeth II, announced ahead
MONDAY, SATURDAY, SUNDAY = 0, 5, 6


def easter_sunday(year: int) -> date:
    """The usual Gregorian calculation."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    shift = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * shift) // 433
    month = (h + shift - 7 * m + 90) // 25
    day = (h + shift - 7 * m + 33 * month + 19) % 32
    return date(year, month, day)


def _moved(day: date, saturday: int, sunday: int) -> date:
    """A holiday that falls on a weekend is taken later."""
    shift = {SATURDAY: saturday, SUNDAY: sunday}.get(day.weekday(), 0)
    return day + timedelta(days=shift)


def _monday(year: int, month: int, which: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(MONDAY - first.weekday()) % 7 + 7 * (which - 1))


def public_holidays(year: int) -> set[date]:
    """The days on which the national holidays of a year are taken."""
    if year > 2021 and year not in MATARIKI:
        raise ValueError(f"no Matariki date for {year}")
    easter = easter_sunday(year)
    found = {
        easter - timedelta(days=2),
        easter + timedelta(days=1),
        _moved(date(year, 2, 6), 2, 1),
        _moved(date(year, 4, 25), 2, 1),
        _monday(year, 6, 1),
        _monday(year, 10, 4),
    }
    # The two pairs move by two days from either weekend day, so they never collide.
    for month, day in ((1, 1), (1, 2), (12, 25), (12, 26)):
        found.add(_moved(date(year, month, day), 2, 2))
    if year in MATARIKI:
        found.add(MATARIKI[year])
    return found | {d for d in ONE_OFF if d.year == year}
