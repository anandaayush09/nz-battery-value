"""The new inputs must not see later data, and must hold what they say."""

from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from test_data_access import run_file, write_zip
from test_models import START, made_up

from nz_battery import features, forecasts, holidays, information, lakes, weather
from nz_battery.timegrid import NZ


def test_holidays_are_taken_on_the_right_days() -> None:
    assert date(2021, 2, 8) in holidays.public_holidays(2021)  # Waitangi, Saturday
    assert date(2022, 6, 24) in holidays.public_holidays(2022)  # Matariki
    assert date(2024, 4, 1) in holidays.public_holidays(2024)  # Easter Monday
    christmas = {d for d in holidays.public_holidays(2021) if d.month == 12}
    assert christmas == {date(2021, 12, 27), date(2021, 12, 28)}
    assert date(2023, 1, 3) in holidays.public_holidays(2023)  # New Year on a Sunday
    with pytest.raises(ValueError):
        holidays.public_holidays(2031)


def test_extra_inputs_are_added_and_days_without_them_are_left_out() -> None:
    actual, operator = made_up()
    day, missing = date(2024, 3, 15), date(2024, 3, 14)
    plain = features.build(actual, operator, START, day, use_operator=True)
    other = {d: v + 5 for d, v in operator.items() if d != missing}
    extra = information.gaps("gap_ben", other, operator)
    table = features.build(actual, operator, START, day, use_operator=True, extra=extra)
    assert table.names == (*plain.names, "gap_ben", "gap_ben_mean")
    assert set(plain.days) - set(table.days) == {missing}
    assert np.allclose(table.x[-1][:, -2:], 5)
    assert np.array_equal(table.x[-1][:, : len(plain.names)], plain.x[-1])


def made_up_weather() -> dict[str, dict[str, weather.Hourly]]:
    hours = [h for k in range(10) for h in weather.hours_of(date(2024, 3, 10 + k))]
    return {
        place: {v: {h: float(h.hour) for h in hours} for v in weather.VARIABLES}
        for place in weather.PLACES
    }


def test_weather_of_a_day_ignores_every_later_hour() -> None:
    series, day = made_up_weather(), date(2024, 3, 14)
    before = weather.day_inputs(series, day)
    end = weather.hours_of(day)[-1]
    for place in series.values():
        for values in place.values():
            for hour in values:
                if hour > end:
                    values[hour] = 9999.0
    after = weather.day_inputs(series, day)
    assert before and after
    assert all(np.array_equal(before[k], after[k]) for k in before)
    assert len(before["temperature_auckland"]) == 48
    assert before["rain_twizel"][0] == sum(h.hour for h in set(weather.hours_of(day)))


def test_a_weather_value_issued_after_the_plan_is_refused() -> None:
    day = date(2024, 3, 14)
    last = weather.hours_of(day)[-1]
    weather.check_issued(last, day)  # made two days ahead
    with pytest.raises(ValueError):
        weather.check_issued(last, day, lead_days=1)
    decided = datetime.combine(day - timedelta(days=1), time(14, 30), NZ)
    weather.check_issued(decided + timedelta(days=2), day)


def test_a_missing_weather_value_leaves_the_day_out() -> None:
    series, day = made_up_weather(), date(2024, 3, 14)
    del series["wellington"]["wind_speed_10m"][weather.hours_of(day)[5]]
    assert weather.day_inputs(series, day) is None


def test_lake_levels_use_nothing_after_a_week_before() -> None:
    volume = {date(1994, 1, 1) + timedelta(days=k): 100.0 for k in range(11_000)}
    day = date(2022, 6, 15)
    volume[day - timedelta(days=7)] = 130.0
    assert lakes.against_usual(volume, day) == pytest.approx(30)
    later = {
        d: v if d <= day - timedelta(days=7) else 9999.0 for d, v in volume.items()
    }
    assert lakes.against_usual(later, day) == pytest.approx(30)


def test_a_lake_without_a_value_keeps_its_last_one() -> None:
    first = date(2024, 1, 1)
    steady = {first + timedelta(days=k): 1.0 for k in range(3)}
    gappy = {first: 10.0, first + timedelta(days=2): 20.0}
    added = lakes.total([steady, gappy], first, first + timedelta(days=2))
    assert list(added.values()) == [11.0, 11.0, 21.0]


def test_the_morning_run_is_an_earlier_one_than_the_plan_uses(tmp_path: Path) -> None:
    run_day, day = date(2024, 6, 1), date(2024, 6, 2)
    stamped = {
        f"{at:%H%M%S}": run_file(datetime.combine(run_day, at), day, 48, price)
        for at, price in ((time(10, 10), 1.0), (time(12, 10), 2.0), (time(14, 10), 3.0))
    }
    write_zip(tmp_path, run_day, stamped)
    early, _ = forecasts.day_ahead(tmp_path, day, forecasts.MORNING)
    late, _ = forecasts.day_ahead(tmp_path, day)
    assert early is not None and late is not None
    assert set(early["price"]) == {1.0}
    assert set(late["price"]) == {3.0}


def test_hours_the_morning_run_does_not_reach_count_as_unchanged() -> None:
    day, short = date(2024, 6, 2), date(2024, 6, 3)
    early = pl.DataFrame(
        {
            "trade_date": [day] * 44 + [short] * 10,
            "period": [*range(1, 45), *range(1, 11)],
            "price": [100.0] * 54,
        }
    )
    forecast = {day: np.full(48, 130.0), short: np.full(48, 130.0)}
    made = information.changes(early, forecast)
    change = made["change_since_morning"][day]
    assert np.allclose(change[:44], 30) and np.allclose(change[44:], 0)
    assert np.allclose(made["change_since_morning_mean"][day], 30)
    assert short not in made["change_since_morning"]
