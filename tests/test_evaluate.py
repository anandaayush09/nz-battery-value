"""Hand-worked values for the measures and the block bootstrap."""

import numpy as np
import pytest

from nz_battery import evaluate

ACTUAL = np.array([40.0, 30, 50, 80, 120, 300, 90, 60])


def test_errors_and_the_shape_of_the_day() -> None:
    off = ACTUAL + np.array([15, -15, 15, -15, 15, -15, 15, -15])
    scores = evaluate.day_scores(ACTUAL, off, k=2)
    assert scores["abs_error"] == pytest.approx(15)
    assert scores["squared_error"] == pytest.approx(225)
    assert scores["cheap_found"] == 0.5 and scores["dear_found"] == 1
    missed_spike = ACTUAL.copy()
    missed_spike[5] = 180
    scores = evaluate.day_scores(ACTUAL, missed_spike, k=2)
    assert scores["squared_error"] == pytest.approx(1800)
    assert scores["rank_correlation"] == pytest.approx(1)


def test_a_steady_gain_has_a_tight_interval() -> None:
    low, high = evaluate.interval(np.full(100, 3.0), block=7)
    assert low == high == 3


def test_the_interval_is_repeatable_and_follows_the_period_asked_for() -> None:
    gains = np.random.default_rng(0).normal(1, 10, 400)
    assert evaluate.interval(gains, block=7) == evaluate.interval(gains, block=7)
    low, high = evaluate.interval(gains, block=7)
    assert low < gains.mean() < high
    longer = evaluate.interval(gains, block=7, size=1600)
    assert (longer[1] - longer[0]) == pytest.approx((high - low) / 2, rel=0.15)


def test_diebold_mariano_sees_a_clear_gain_and_not_noise() -> None:
    rng = np.random.default_rng(0)
    assert evaluate.diebold_mariano(rng.normal(5, 1, 500))[1] < 0.001
    assert evaluate.diebold_mariano(rng.normal(0, 1, 500))[1] > 0.05


def test_share_of_a_gain_from_its_best_days() -> None:
    gains = np.array([10.0] + [1.0] * 10)
    assert evaluate.top_days_share(gains, top=1) == pytest.approx(0.5)
