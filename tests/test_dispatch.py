"""Hand-worked cases for the battery optimiser."""

import numpy as np
import pytest

from nz_battery.dispatch import Battery, Plan, plan, revenue

LOSSLESS = Battery(efficiency=1.0)


def money(prices: list[float], battery: Battery) -> float:
    values = np.array(prices, dtype=float)
    return revenue(plan(values, battery), values, battery)


def assert_within_limits(made: Plan, battery: Battery) -> None:
    one_way = battery.efficiency**0.5
    stored = np.cumsum(0.5 * (made.charge * one_way - made.discharge / one_way))
    assert stored.min() >= -1e-6 and stored.max() <= battery.energy_mwh + 1e-6
    assert stored[-1] == pytest.approx(0, abs=1e-6)
    assert not np.any((made.charge > 1e-6) & (made.discharge > 1e-6))
    taken_out = 0.5 * made.discharge.sum() / one_way
    assert taken_out <= battery.cycles_per_day * battery.energy_mwh + 1e-6


def test_buys_in_the_cheap_half_hour_and_sells_in_the_dear_one() -> None:
    # 1 MW for half an hour is 0.5 MWh, so 0.5 * (100 - 10).
    assert money([10, 100], LOSSLESS) == pytest.approx(45)


def test_round_trip_losses_reduce_what_is_sent_out() -> None:
    # Buy 0.5 MWh for 5; 81% of it comes back and sells for 40.5.
    assert money([10, 100], Battery(efficiency=0.81)) == pytest.approx(35.5)


def test_no_trade_when_the_price_gap_does_not_cover_losses() -> None:
    assert money([90, 100], Battery(efficiency=0.81)) == pytest.approx(0)


def test_it_starts_empty_and_cannot_sell_before_buying() -> None:
    assert money([100, 10], LOSSLESS) == pytest.approx(0)


def test_one_cycle_a_day_caps_what_leaves_the_store() -> None:
    battery = Battery(energy_mwh=0.5, efficiency=1.0)
    assert money([0, 100, 0, 100], battery) == pytest.approx(50)
    two = Battery(energy_mwh=0.5, efficiency=1.0, cycles_per_day=2)
    assert money([0, 100, 0, 100], two) == pytest.approx(100)


def test_cycling_cost_is_paid_on_energy_sent_out() -> None:
    assert money([10, 100], Battery(efficiency=1.0, cycle_cost=20)) == pytest.approx(35)


def test_negative_prices_never_charge_and_discharge_together() -> None:
    # Doing both at once would "earn" 19 by burning energy. The honest best is to
    # be paid 50 to charge, then pay 40.5 to send 81% of it back.
    battery = Battery(efficiency=0.81)
    prices = np.array([-100.0, -100.0])
    made = plan(prices, battery)
    assert_within_limits(made, battery)
    assert revenue(made, prices, battery) == pytest.approx(9.5)


def test_no_plan_beats_the_plan_made_with_the_actual_prices() -> None:
    rng = np.random.default_rng(0)
    battery = Battery(cycle_cost=10)
    for _ in range(30):
        actual, guess = rng.normal(80, 120, size=(2, 48))
        best = plan(actual, battery)
        other = plan(guess, battery)
        assert_within_limits(best, battery)
        assert_within_limits(other, battery)
        ceiling = revenue(best, actual, battery)
        assert revenue(other, actual, battery) <= ceiling + 1e-6


def test_a_price_that_is_not_a_number_is_refused() -> None:
    with pytest.raises(ValueError):
        plan(np.array([10.0, np.inf]), LOSSLESS)
