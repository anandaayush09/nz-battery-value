"""The learning-curve study thins the learning days and the grid points."""

from datetime import date, timedelta

import numpy as np
from test_network import FIRST, rows_for_fitting

from nz_battery import learning, network


def a_run_of_days(count: int = 1451) -> np.ndarray:
    start = np.datetime64("2021-01-01")
    return start + np.arange(count)


def test_a_full_share_keeps_every_day() -> None:
    assert network.thinned(a_run_of_days(), 1.0).all()


def test_a_share_keeps_about_that_many_days_in_every_year() -> None:
    days = a_run_of_days()
    kept = network.thinned(days, 0.25)
    assert abs(kept.mean() - 0.25) < 0.02
    years = days.astype("datetime64[Y]")
    for year in np.unique(years):
        assert abs(kept[years == year].mean() - 0.25) < 0.05


def test_the_days_kept_at_a_smaller_share_are_kept_at_a_larger_one() -> None:
    days = a_run_of_days()
    small, large = network.thinned(days, 0.25), network.thinned(days, 0.5)
    assert not (small & ~large).any()


def test_only_the_learning_days_are_thinned() -> None:
    rows = rows_for_fitting()
    until = network.OPERATOR_FROM + timedelta(days=60)
    whole_learn, whole_check = network.assemble({"A": rows}, "A", FIRST, until)
    thin_learn, thin_check = network.assemble({"A": rows}, "A", FIRST, until, 0.25)
    assert len(thin_learn[0]) < 0.4 * len(whole_learn[0])
    assert len(thin_check[0]) == len(whole_check[0])
    assert np.array_equal(thin_check[0], whole_check[0])


def test_the_settings_and_steps_fit_together() -> None:
    assert all(1 <= count <= 30 for count, _ in learning.SETTINGS.values())
    assert all(0 < share <= 1 for _, share in learning.SETTINGS.values())
    assert learning.SETTINGS["points_30"] == (30, 1.0)
    for smaller, larger in learning.STEPS.values():
        assert smaller in learning.SETTINGS and larger in learning.SETTINGS
    assert date(2021, 1, 1) > network.OPERATOR_FROM
