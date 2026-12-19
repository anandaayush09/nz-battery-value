"""Re-planning in the day, and the shared model."""

from datetime import date, timedelta

import numpy as np
import pytest

from nz_battery import features, shared, timing
from nz_battery.dispatch import Battery, plan, revenue
from nz_battery.models import Spec, fit

BATTERY = Battery()


def a_day(low_at: slice, high_at: slice) -> np.ndarray:
    prices = np.full(48, 100.0)
    prices[low_at], prices[high_at] = 10.0, 300.0
    return prices


def test_a_plan_from_a_full_battery_only_has_to_sell() -> None:
    stored = 2.0
    made = plan(np.full(8, 50.0), BATTERY, start_mwh=stored)

    sent = 0.5 * made.discharge.sum()
    assert made.charge.sum() == pytest.approx(0)
    assert sent == pytest.approx(stored * BATTERY.efficiency**0.5)


def test_no_newer_run_leaves_the_day_ahead_plan_alone() -> None:
    forecast = a_day(slice(4, 8), slice(36, 40))
    done = timing.replan(forecast, [], BATTERY)

    assert revenue(done, forecast, BATTERY) == pytest.approx(
        revenue(plan(forecast, BATTERY), forecast, BATTERY)
    )


def test_a_newer_run_moves_the_sale_and_keeps_the_charge() -> None:
    expected = a_day(slice(4, 8), slice(36, 40))
    actual = a_day(slice(4, 8), slice(30, 34))
    at = np.arange(20, 48)
    update = (16, at, actual[at])

    done = timing.replan(expected, [update], BATTERY)

    assert revenue(done, actual, BATTERY) == pytest.approx(
        revenue(plan(actual, BATTERY), actual, BATTERY)
    )


def test_the_shared_model_of_one_grid_point_is_its_own_ridge() -> None:
    rng = np.random.default_rng(0)
    first = date(2020, 1, 1)
    days = [first + timedelta(days=i) for i in range(120)]
    names = ("slot", "weekday", "price_lag", "operator_error", "year_sin")
    x, y = [], []
    for day in days:
        price = rng.normal(100, 30, 48)
        x.append(
            np.column_stack(
                [
                    np.arange(48),
                    np.full(48, day.weekday()),
                    price,
                    rng.normal(0, 5, 48),
                    np.full(48, rng.normal()),
                ]
            )
        )
        y.append(price + rng.normal(0, 10, 48))
    table = features.Table(names, days, x, y)
    month = date(2020, 4, 1)
    known = [i for i, d in enumerate(days) if d <= month - timedelta(days=shared.LAG)]
    train_y = np.concatenate([y[i] for i in known])
    middle = float(np.median(train_y))
    scale = float(np.median(np.abs(train_y - middle)))

    months = shared.refit_months(first, date(2020, 4, 30))
    weights, intercepts = shared.solve(
        shared.add_up(table, months, middle, scale), 10.0
    )
    made = shared.forecast(table, weights, intercepts, months, middle, scale, month)
    own = fit(
        np.vstack([x[i] for i in known]),
        train_y,
        names,
        Spec("ridge", True, "asinh", 10.0),
    )

    assert made[month] == pytest.approx(own(x[days.index(month)]), rel=1e-6)


def test_shared_summary_uses_only_the_days_every_point_has() -> None:
    days = np.arange(20)
    ones = np.ones(20)
    rows: dict[str, tuple[np.ndarray, ...]] = {
        "AAA2201": (days, 3 * ones, ones, ones),
        "BBB1101": (days[1:], ones[1:], 2 * ones[1:], 0 * ones[1:]),
    }
    result = shared.summarise(rows)
    assert result["days_counted"] == 19
    assert result["shared_minus_own"]["shared_earns_more_at"] == 1
    assert result["shared_minus_own"]["mean"] == pytest.approx(0.5 * 365)
    assert result["shared_minus_operator"]["mean_interval_95"] == pytest.approx(
        [1.5 * 365, 1.5 * 365]
    )


def test_only_runs_made_before_the_day_reach_the_late_plan() -> None:
    start = np.zeros(48)
    at = np.arange(10, 48)
    updates = [
        (0, at, np.full(len(at), 1.0)),
        (0, at[20:], np.full(len(at) - 20, 2.0)),
        (2, at, np.full(len(at), 3.0)),
    ]
    made = timing.latest_before_the_day(start, updates)
    assert made[:10].tolist() == [0.0] * 10
    assert made[10:30].tolist() == [1.0] * 20
    assert made[30:].tolist() == [2.0] * 18
    assert start.sum() == 0
