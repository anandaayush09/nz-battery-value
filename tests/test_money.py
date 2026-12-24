"""The pair loss orders half hours by the money, and the study settings fit."""

from datetime import date, timedelta
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import pytest
from test_network import FIRST, needs_torch, rows_for_fitting

from nz_battery import money, network


def day_of(prices: list[float]) -> np.ndarray:
    """One 48-half-hour day, squeezed like the network's target, from 8 prices."""
    return np.arcsinh(np.repeat(np.array(prices, dtype=np.float32), 6))[None, :]


@needs_torch
def test_the_right_order_costs_less_than_the_wrong_one() -> None:
    import torch

    target = torch.from_numpy(day_of([0.1, 0.2, 0.3, 0.4, 3, 4, 5, 6]))
    right = target.clone()
    wrong = torch.flip(target, dims=(1,))
    assert float(network.pair_loss(right, target)) < float(
        network.pair_loss(wrong, target)
    )


@needs_torch
def test_a_wide_pair_the_wrong_way_costs_more_than_a_narrow_one() -> None:
    import torch

    target = torch.from_numpy(np.array([[0.0, 1.0, 5.0]], dtype=np.float32))
    narrow = torch.tensor([[1.0, 0.0, 5.0]])  # swaps the two close ones
    wide = torch.tensor([[0.0, 5.0, 1.0]])  # swaps the two far apart
    assert float(network.pair_loss(wide, target)) > float(
        network.pair_loss(narrow, target)
    )


@needs_torch
def test_a_huge_gap_counts_no_more_than_the_cap() -> None:
    import torch

    big = torch.tensor([[0.0, 20.0]])  # sinh(20) is far above the cap
    bigger = torch.tensor([[0.0, 25.0]])
    reversed_guess = torch.tensor([[1.0, 0.0]])
    one = float(network.pair_loss(reversed_guess, big))
    two = float(network.pair_loss(reversed_guess, bigger))
    assert one == pytest.approx(two)


def test_the_learning_rows_carry_the_starting_guess() -> None:
    rows = rows_for_fitting()
    until = network.OPERATOR_FROM + timedelta(days=60)
    learn, check = network.assemble({"A": rows}, "A", FIRST, until)
    for x, y, base in (learn, check):
        assert x.shape[0] == y.shape[0] == base.shape[0]
        assert base.shape[1] == 48
        assert np.isfinite(base).all()


@needs_torch
def test_a_fit_with_the_pair_loss_is_repeatable(tmp_path: Path) -> None:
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
            pairs=1.0,
        )

    one, again = fit("one"), fit("two")
    assert sorted(one) == sorted(again)
    assert all(np.allclose(one[d], again[d]) for d in one)
    assert all(np.isfinite(v).all() for v in one.values())


def test_the_settings_pair_each_with_its_control() -> None:
    assert find_spec("scipy") is not None
    for name, (count, weight) in money.SETTINGS.items():
        assert 1 <= count <= 30
        assert (weight == 0) == (name in money.CONTROLS)
        assert money.control_of(name) in money.CONTROLS


def test_the_second_study_adds_weights_and_keeps_the_first_ones() -> None:
    both = money.settings_for(money.WEIGHTS + money.HEAVIER)
    assert set(money.SETTINGS) < set(both)
    assert set(both) - set(money.SETTINGS) == {
        f"{name}_pairs_{weight}" for name in money.POINTS for weight in money.HEAVIER
    }
    # the first study's names must not change, or its saved networks would be lost
    assert "points_30_pairs_2.0" in both and "one_point_pairs_0.5" in both
    assert all(money.control_of(name) in both for name in both)


def test_order_agreement_is_one_for_a_perfect_ranking() -> None:
    day = date(2022, 3, 3)
    actual = {day: np.arange(48, dtype=float)}
    made = {day: np.arange(48, dtype=float) * 3 + 10}
    assert money.order_agreement(made, actual, [day]) == pytest.approx(1.0)
    flipped = {day: -np.arange(48, dtype=float)}
    assert money.order_agreement(flipped, actual, [day]) == pytest.approx(-1.0)
