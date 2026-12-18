from datetime import date
from pathlib import Path

import numpy as np
import pytest

from nz_battery import study

FIRST, LAST = date(2024, 1, 1), date(2024, 1, 2)
DATA = {FIRST: np.arange(46.0), LAST: np.arange(50.0)}


def test_a_finished_variant_is_not_fitted_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def fake(*args: object, **kwargs: object) -> dict[date, np.ndarray]:
        calls.append(args)
        return {day: values * 2 for day, values in DATA.items()}

    monkeypatch.setattr(study, "walk_forward", fake)
    spec = study.VARIANTS[0]
    first = study.saved_forecast(tmp_path, DATA, DATA, FIRST, LAST, spec)
    again = study.saved_forecast(tmp_path, DATA, DATA, FIRST, LAST, spec)

    assert len(calls) == 1
    assert sorted(again) == sorted(first)
    for day in first:
        np.testing.assert_array_equal(again[day], first[day])

    # A different lag is a different forecast.
    study.saved_forecast(tmp_path, DATA, DATA, FIRST, LAST, spec, lag=3)
    assert len(calls) == 2


@pytest.mark.parametrize("which", [0, 1])
def test_changed_data_does_not_reuse_saved_forecasts(which: int) -> None:
    changed = [dict(DATA), dict(DATA)]
    changed[which][LAST] = DATA[LAST] + 1.0

    before = study.fingerprint(DATA, DATA, FIRST, LAST)
    after = study.fingerprint(changed[0], changed[1], FIRST, LAST)

    assert before != after
