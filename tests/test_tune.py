"""The average and the search must do what they say and see nothing later."""

from datetime import date, timedelta

import numpy as np
from test_models import START, Prices, made_up, ruined_after

from nz_battery import models, tune


def test_the_average_is_half_of_each_on_shared_days() -> None:
    first, second = date(2024, 1, 1), date(2024, 1, 2)
    one = {first: np.full(48, 10.0), second: np.full(48, 20.0)}
    other = {second: np.full(48, 40.0)}
    mixed = tune.average(one, other)
    assert list(mixed) == [second]
    assert np.allclose(mixed[second], 30)


def test_the_search_is_repeatable_and_tries_different_settings() -> None:
    first, again = tune.trials(), tune.trials()
    assert first == again
    assert len(first) == tune.TRIALS
    assert len({tuple(sorted(s.items())) for s in first}) == tune.TRIALS
    assert tune.USUAL not in first


def test_new_settings_change_the_forecast_but_never_look_ahead() -> None:
    actual, operator = made_up()
    day = date(2024, 4, 20)
    params = {"n_estimators": 50, "objective": "huber", "reg_lambda": 1}

    def predict(a: Prices, o: Prices) -> np.ndarray:
        made = models.walk_forward(a, o, START, day, day, tune.TREES, params=params)
        return made[day]

    later = ruined_after(actual, day - timedelta(days=2))
    changed = predict(later, ruined_after(operator, day))
    assert np.array_equal(predict(actual, operator), changed)
    usual = models.walk_forward(actual, operator, START, day, day, tune.TREES)[day]
    assert not np.array_equal(predict(actual, operator), usual)
