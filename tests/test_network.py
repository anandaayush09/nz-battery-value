"""The network's inputs must not see later data; fitting needs PyTorch."""

from datetime import date, timedelta
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import pytest
from test_models import Prices, made_up, ruined_after

from nz_battery import deep, network, timegrid

needs_torch = pytest.mark.skipif(find_spec("torch") is None, reason="needs PyTorch")
FIRST = network.OPERATOR_FROM - timedelta(days=60)


def prices_around_the_start() -> tuple[Prices, Prices]:
    """150 days, the operator forecast starting part of the way through."""
    actual, operator = made_up()
    shift = FIRST - timedelta(days=40) - min(actual)
    actual = {d + shift: v for d, v in actual.items()}
    operator = {d + shift: v for d, v in operator.items()}
    # Keep each day's own number of periods after the shift.
    actual = {d: np.resize(v, timegrid.periods_in_day(d)) for d, v in actual.items()}
    operator = {
        d: np.resize(v, len(actual[d]))
        for d, v in operator.items()
        if d >= network.OPERATOR_FROM
    }
    return actual, operator


def test_days_before_the_operator_forecast_are_flagged_and_start_typical() -> None:
    actual, operator = prices_around_the_start()
    rows = network.day_rows(actual, operator, FIRST, max(actual))
    early = rows.days < np.datetime64(network.OPERATOR_FROM)
    assert early.any() and (~early).any()
    assert np.all(rows.calendar[early, -1] == 0) and np.all(rows.calendar[~early, -1])
    assert np.all(rows.prices[early, network.OPERATOR] == 0)
    x, base = network.inputs(rows, early, 100.0, 20.0, 0, 1)
    assert np.all(x[:, : 2 * 48] == 0)
    assert np.allclose(base, np.arcsinh((rows.prices[early, 4] - 100) / 20))


@pytest.mark.parametrize("back", [-10, 25])
def test_a_day_uses_only_what_was_known(back: int) -> None:
    actual, operator = prices_around_the_start()
    day = network.OPERATOR_FROM + timedelta(days=back)

    def row(a: Prices, o: Prices) -> np.ndarray:
        rows = network.day_rows(a, o, FIRST, day)
        return np.concatenate([rows.prices[-1].ravel(), rows.calendar[-1]])

    later = ruined_after(actual, day - timedelta(days=2))
    assert np.array_equal(
        row(actual, operator), row(later, ruined_after(operator, day))
    )


def test_the_network_is_refitted_at_each_quarter() -> None:
    assert network.quarters(date(2021, 1, 1), date(2021, 12, 31)) == [
        date(2021, 1, 1),
        date(2021, 4, 1),
        date(2021, 7, 1),
        date(2021, 10, 1),
    ]


def test_the_grid_points_chosen_are_the_least_alike() -> None:
    wave = np.sin(np.linspace(0, 12, 200))
    other = np.cos(np.linspace(0, 40, 200))
    shapes = {"A": wave, "B": wave * 2, "C": other, "D": -wave}
    assert deep.farthest(shapes, "A", 3) == ["A", "D", "C"]


def rows_for_fitting() -> network.Rows:
    actual, operator = prices_around_the_start()
    return network.day_rows(actual, operator, FIRST, max(actual))


def test_fitting_rows_stop_at_the_last_known_day() -> None:
    rows = rows_for_fitting()
    until = network.OPERATOR_FROM + timedelta(days=30)
    learn, check = network.assemble({"A": rows}, "A", FIRST, until)
    known = int((rows.days <= np.datetime64(until)).sum())
    assert len(learn[0]) + len(check[0]) == known
    assert len(check[0]) >= known // 10


@needs_torch
def test_a_fitted_forecast_is_repeatable_and_saved(tmp_path: Path) -> None:
    rows = rows_for_fitting()
    first = network.OPERATOR_FROM + timedelta(days=30)
    last = first + timedelta(days=10)

    def fit(folder: str) -> dict[date, np.ndarray]:
        return network.walk_forward(
            {"A": rows},
            "A",
            FIRST,
            first,
            last,
            width=8,
            huber=False,
            cache=tmp_path / folder,
        )

    one, again = fit("one"), fit("two")
    assert sorted(one) == sorted(again)
    assert all(np.allclose(one[d], again[d]) for d in one)
    assert list(tmp_path.glob("one/*.npz"))
