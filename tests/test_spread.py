"""The all grid point comparison and the sensitivity indices."""

import numpy as np
import pytest

from nz_battery import ranking, sensitivity, spread
from nz_battery.models import Spec


def test_sobol_shares_an_additive_output_between_its_inputs() -> None:
    a, b = np.meshgrid([0.0, 1.0], [0.0, 3.0], indexing="ij")
    (first_a, total_a), (first_b, total_b) = sensitivity.sobol(a + b)

    # Variances 0.25 and 2.25 with no interaction: first order equals total.
    assert first_a == pytest.approx(0.1) and total_a == pytest.approx(0.1)
    assert first_b == pytest.approx(0.9) and total_b == pytest.approx(0.9)


def test_sobol_total_includes_the_interaction() -> None:
    a, b = np.meshgrid([0.0, 1.0], [0.0, 1.0], indexing="ij")
    (first_a, total_a), _ = sensitivity.sobol(a * b)

    assert first_a == pytest.approx(1 / 3)
    assert total_a == pytest.approx(2 / 3)


def test_sobol_refuses_a_constant_output() -> None:
    with pytest.raises(ValueError):
        sensitivity.sobol(np.ones((2, 2)))


def node_days(model: float, days: range) -> ranking.Daily:
    n = len(days)
    return {
        "day": np.array(days),
        "ceiling": np.full(n, 10.0),
        "operator": np.full(n, 5.0),
        "model": np.full(n, model),
    }


def test_spread_counts_points_and_uses_only_shared_days() -> None:
    daily = {
        "AAA0331": node_days(6.0, range(100, 130)),
        "AAA2201": node_days(4.0, range(100, 130)),
        "BBB1101": node_days(7.0, range(101, 130)),
    }
    result = spread.summarise(daily, ["AAA2201", "BBB1101"])

    assert result["days_counted"] == 29
    everywhere = result["all_grid_points"]
    assert everywhere["where_the_model_earns_more"] == 2
    assert everywhere["mean_added"] == pytest.approx((1 - 1 + 2) / 3 * 365)
    assert everywhere["mean_added_interval_95"] == pytest.approx(
        [everywhere["mean_added"]] * 2
    )
    assert result["one_per_site"]["grid_points"] == 2
    assert result["revenue"]["BBB1101"]["model"] == pytest.approx(7 * 365)


def test_a_saved_grid_point_is_not_reused_for_other_settings() -> None:
    spec = Spec("ridge", True, "asinh", 100.0)
    name = spread.cache_name("AAA0331", spec, "data")

    assert name == spread.cache_name("AAA0331", spec, "data")
    other = Spec("ridge", True, "asinh", 10.0)
    assert name != spread.cache_name("AAA0331", other, "data")
    assert name != spread.cache_name("AAA0331", spec, "new data")
