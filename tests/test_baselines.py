"""Baseline forecasts copy the past correctly and never look ahead."""

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from nz_battery import backtest, baselines, timegrid

SPRING = date(2024, 9, 29)  # 46 half hours
AUTUMN = date(2024, 4, 7)  # 50 half hours


def test_half_hours_are_matched_by_the_clock() -> None:
    assert list(timegrid.clock_slots(date(2024, 6, 1))) == list(range(48))
    assert list(timegrid.clock_slots(SPRING))[3:6] == [3, 6, 7]  # 02:00 is skipped
    assert list(timegrid.clock_slots(AUTUMN))[4:9] == [4, 5, 4, 5, 6]  # 02:00 twice


def test_copying_between_days_of_different_length() -> None:
    normal = np.arange(48.0)
    doubled = baselines.from_slots(baselines.to_slots(normal, date(2024, 6, 1)), AUTUMN)
    assert len(doubled) == 50 and list(doubled[4:8]) == [4, 5, 4, 5]
    # A source day without 02:00 lends the half hour before it.
    spring = baselines.from_slots(
        baselines.to_slots(np.arange(46.0), SPRING), date(2024, 6, 1)
    )
    assert list(spring[3:7]) == [3, 3, 3, 4]
    # A source day with 02:00 twice lends the average of the two.
    autumn = baselines.to_slots(np.arange(50.0), AUTUMN)
    assert autumn[4] == pytest.approx(5)  # periods 5 and 7 hold 4 and 6


def history(first: date, count: int, value: float) -> dict[date, np.ndarray]:
    return {
        first + timedelta(days=k): np.full(
            timegrid.periods_in_day(first + timedelta(days=k)), value + k
        )
        for k in range(count)
    }


def test_baselines_use_only_what_was_known() -> None:
    day = date(2024, 6, 30)
    actual = history(date(2024, 5, 1), 61, 0.0)  # value = days since 1 May
    operator = history(date(2024, 5, 1), 61, -3.0)  # always 3 too low
    made = baselines.forecasts(day, actual, operator, lag=2)
    assert made["last_week"][0] == 53  # 23 June
    assert made["typical_day"][0] == pytest.approx(44.5)  # 1 June to 28 June
    assert made["operator"][0] == operator[day][0]
    assert made["corrected_operator"][0] == pytest.approx(operator[day][0] + 3)

    # Ruin every price and forecast that did not exist yet: nothing may change.
    for later in [d for d in actual if d > day - timedelta(days=2)]:
        actual[later] = actual[later] * 0 + 9999
    for later in [d for d in operator if d > day]:
        operator[later] = operator[later] * 0 + 9999
    again = baselines.forecasts(day, actual, operator, lag=2)
    for name in made:
        np.testing.assert_array_equal(made[name], again[name])


def test_backtest_drops_days_without_a_forecast_for_every_method() -> None:
    first = date(2024, 5, 1)
    wave = 100 + 50 * np.sin(np.arange(48) / 48 * 2 * np.pi)
    actual = {first + timedelta(days=k): wave + k for k in range(61)}
    operator = {d: v[::-1].copy() for d, v in actual.items()}
    del operator[date(2024, 6, 15)]
    table = backtest.run(actual, operator, date(2024, 6, 10), date(2024, 6, 20))
    assert table["day"].n_unique() == 10
    per_day = table.pivot(on="method", index="day", values="revenue")
    for method in baselines.METHODS:
        assert (per_day[method] <= per_day["ceiling"] + 1e-6).all()
    summary = backtest.summarise(table)
    assert summary.filter(pl.col("method") == "ceiling")["capture"][0] == 1
