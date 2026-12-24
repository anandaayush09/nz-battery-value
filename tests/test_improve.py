"""The three ideas must not see later data, and must do what they say."""

from datetime import date, timedelta

import numpy as np
import pytest
from test_models import START, Prices, made_up, ruined_after

from nz_battery import blend, features, improve, models, scenarios
from nz_battery.dispatch import Battery, careful_plan, plan, revenue


def inputs() -> tuple[Prices, Prices, Prices]:
    """Actual prices, operator forecasts, and a model that is a bit closer."""
    actual, operator = made_up()
    made = {d: (actual[d] + operator[d]) / 2 + 3 for d in actual}
    return actual, operator, made


def test_the_mix_never_depends_on_later_data() -> None:
    actual, operator, made = inputs()
    day = date(2024, 4, 20)
    known = day - timedelta(days=2)
    before = blend.mix(made, operator, actual, [day], hours=6)[day]
    after = blend.mix(
        ruined_after(made, day),
        ruined_after(operator, day),
        ruined_after(actual, known),
        [day],
        hours=6,
    )[day]
    assert np.array_equal(before, after)


def test_the_mix_takes_the_forecast_that_was_right() -> None:
    actual, operator = made_up()
    day = date(2024, 4, 20)
    trusting = blend.mix(actual, operator, actual, [day], hours=3)[day]
    assert np.allclose(trusting, actual[day])
    doubting = blend.mix(operator, actual, actual, [day], hours=3)[day]
    assert np.allclose(doubting, actual[day])


@pytest.mark.parametrize("day", [date(2024, 4, 7), date(2024, 4, 20)])
def test_futures_never_depend_on_later_data(day: date) -> None:
    actual, _, made = inputs()

    def build(a: Prices, m: Prices) -> np.ndarray:
        return scenarios.futures(day, m[day], scenarios.past_errors(m, a), count=30)

    later = day - timedelta(days=2)
    ruined = build(ruined_after(actual, later), ruined_after(made, day))
    assert np.array_equal(build(actual, made), ruined)


def test_futures_are_the_forecast_plus_past_misses() -> None:
    actual, _, made = inputs()
    day = date(2024, 3, 15)  # no clock change nearby
    errors = scenarios.past_errors(made, actual)
    rows = scenarios.futures(day, made[day], errors, count=30)
    missed = [
        actual[day - timedelta(days=k)] - made[day - timedelta(days=k)]
        for k in range(2, 32)
    ]
    assert rows.shape == (30, 48)
    assert np.allclose(rows.mean(axis=0), made[day] + np.mean(missed, axis=0))
    with pytest.raises(ValueError):
        scenarios.futures(START, made[START], errors, count=30)


def spiky_futures() -> np.ndarray:
    rng = np.random.default_rng(1)
    rows = 100 + rng.normal(0, 10, (40, 48))
    rows[:, 10] = 40  # cheap
    rows[:, 30] = 140  # dear for sure
    rows[:, 40] = np.where(np.arange(40) < 8, 900, 20)  # dear now and then
    return rows


def worst(rows: np.ndarray, made_plan: object, share: float = 0.1) -> float:
    earned = sorted(revenue(made_plan, row, Battery()) for row in rows)  # type: ignore[arg-type]
    return float(np.mean(earned[: round(share * len(rows))]))


def test_without_caution_the_careful_plan_is_the_plan_on_the_average() -> None:
    rows, battery = spiky_futures(), Battery()
    average = rows.mean(axis=0)
    usual = revenue(plan(average, battery), average, battery)
    careful = revenue(careful_plan(rows, battery, caution=0), average, battery)
    assert careful == pytest.approx(usual)


def test_caution_trades_average_money_for_better_bad_days() -> None:
    rows, battery = spiky_futures(), Battery()
    average = rows.mean(axis=0)
    usual = plan(average, battery)
    careful = careful_plan(rows, battery, caution=1.0)
    assert worst(rows, careful) > worst(rows, usual) + 1
    assert revenue(careful, average, battery) <= revenue(usual, average, battery)


def test_the_careful_plan_never_charges_and_discharges_together() -> None:
    rows = spiky_futures() - 150  # most prices negative
    made_plan = careful_plan(rows, Battery())
    assert not np.any((made_plan.charge > 1e-6) & (made_plan.discharge > 1e-6))


@pytest.mark.parametrize("day", [date(2024, 3, 15), date(2024, 4, 7)])
def test_the_day_shape_inputs_use_only_what_was_known(day: date) -> None:
    actual, operator = made_up()

    def row(a: Prices, o: Prices) -> np.ndarray:
        table = features.build(a, o, START, day, use_operator=True, shape=True)
        return table.x[table.days.index(day)]

    later = ruined_after(actual, day - timedelta(days=2))
    assert np.array_equal(
        row(actual, operator), row(later, ruined_after(operator, day))
    )


def test_the_day_shape_inputs_are_added_and_off_by_default() -> None:
    actual, operator = made_up()
    day = date(2024, 3, 15)
    plain = features.build(actual, operator, START, day, use_operator=True)
    shaped = features.build(actual, operator, START, day, use_operator=True, shape=True)
    assert shaped.names[: len(plain.names)] == plain.names
    assert np.array_equal(shaped.x[-1][:, : len(plain.names)], plain.x[-1])
    row = dict(zip(shaped.names, shaped.x[-1][10], strict=True))
    assert row["operator_day_max"] == operator[day].max()
    assert row["operator_before"] == operator[day][8]
    assert row["operator_after"] == operator[day][12]
    assert 0 <= row["operator_rank"] <= 1
    with pytest.raises(ValueError):
        features.build(actual, operator, START, day, use_operator=False, shape=True)


def test_a_model_with_the_day_shape_never_depends_on_later_data() -> None:
    actual, operator = made_up()
    day = date(2024, 4, 20)
    spec = models.Spec("ridge", use_operator=True, transform="asinh", size=100)

    def predict(a: Prices, o: Prices) -> np.ndarray:
        return models.walk_forward(a, o, START, day, day, spec, shape=True)[day]

    later = ruined_after(actual, day - timedelta(days=2))
    assert np.array_equal(
        predict(actual, operator), predict(later, ruined_after(operator, day))
    )


def test_holm_allows_for_testing_several_ideas() -> None:
    assert improve.holm({"a": 0.001, "b": 0.02, "c": 0.5}) == {"a", "b"}
    assert improve.holm({"a": 0.02, "b": 0.03, "c": 0.04}) == set()
    assert improve.p_value(np.full(50, 2.0)) < 0.01
    assert improve.p_value(np.tile([1.0, -1.0], 50)) > 0.5
