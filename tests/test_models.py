"""Features and walk-forward models must never see what was not yet known."""

from collections.abc import Callable
from datetime import date, timedelta

import numpy as np
import pytest

from nz_battery import features, models, timegrid

START = date(2024, 1, 1)
Prices = dict[date, np.ndarray]
RIDGE = models.Spec("ridge", use_operator=True, transform="none", size=1.0)


def made_up(days: int = 150) -> tuple[Prices, Prices]:
    """A daily wave plus noise; the operator forecast is the price plus noise."""
    rng = np.random.default_rng(0)
    actual, operator = {}, {}
    for k in range(days):
        day = START + timedelta(days=k)
        n = timegrid.periods_in_day(day)
        wave = 100 + 40 * np.sin(np.arange(n) / n * 2 * np.pi)
        actual[day] = wave + rng.normal(0, 15, n)
        operator[day] = actual[day] + rng.normal(0, 10, n)
    return actual, operator


def ruined_after(values: Prices, last_known: date) -> Prices:
    return {d: v if d <= last_known else v * 0 + 9999 for d, v in values.items()}


def leaks(build: Callable[[Prices, Prices], np.ndarray], day: date, lag: int) -> bool:
    """True if values that did not exist at decision time change the output."""
    actual, operator = made_up()
    before = build(actual, operator)
    after = build(
        ruined_after(actual, day - timedelta(days=lag)), ruined_after(operator, day)
    )
    return not np.array_equal(before, after, equal_nan=True)


def one_day(actual: Prices, operator: Prices, day: date, lag: int = 2) -> np.ndarray:
    table = features.build(actual, operator, START, day, lag=lag, use_operator=True)
    return table.x[table.days.index(day)]


@pytest.mark.parametrize("lag", [2, 7])
@pytest.mark.parametrize("day", [date(2024, 3, 15), date(2024, 4, 7)])
def test_features_use_only_what_was_known(day: date, lag: int) -> None:
    assert not leaks(lambda a, o: one_day(a, o, day, lag), day, lag)


def test_the_leakage_check_catches_a_planted_cheat() -> None:
    day = date(2024, 3, 15)

    def cheating(actual: Prices, operator: Prices) -> np.ndarray:
        honest = one_day(actual, operator, day)
        return np.column_stack([honest, actual[day - timedelta(days=1)]])

    assert leaks(cheating, day, lag=2)


def test_features_hold_the_values_they_name() -> None:
    actual, operator = made_up()
    day = date(2024, 3, 15)
    table = features.build(actual, operator, START, day, lag=2, use_operator=True)
    row = dict(zip(table.names, table.x[-1][10], strict=True))
    assert row["price_lag"] == actual[day - timedelta(days=2)][10]
    assert row["price_week_before"] == actual[day - timedelta(days=7)][10]
    assert row["operator"] == operator[day][10]
    assert row["slot"] == 10
    assert table.y[-1][10] == actual[day][10]
    with pytest.raises(ValueError):
        features.build(actual, operator, START, day, lag=1, use_operator=True)


@pytest.mark.parametrize("kind", ["ridge", "lightgbm"])
def test_a_model_prediction_never_depends_on_later_data(kind: str) -> None:
    spec = models.Spec(kind, use_operator=True, transform="asinh", size=15)
    day = date(2024, 4, 20)

    def predict(actual: Prices, operator: Prices) -> np.ndarray:
        return models.walk_forward(actual, operator, START, day, day, spec)[day]

    assert not leaks(predict, day, lag=2)


def test_walk_forward_learns_a_useful_forecast() -> None:
    actual, operator = made_up()
    first, last = date(2024, 4, 1), date(2024, 4, 30)
    made = models.walk_forward(actual, operator, START, first, last, RIDGE)
    assert sorted(made) == list(timegrid.days(first, last))
    assert len(made[date(2024, 4, 7)]) == 50  # the day clocks go back
    model = np.mean([np.abs(made[d] - actual[d]).mean() for d in made])
    naive = np.mean(
        [
            np.abs(actual[d - timedelta(days=7)][:48] - actual[d][:48]).mean()
            for d in made
        ]
    )
    assert model < 0.7 * naive
