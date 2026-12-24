"""Forecast measures and the uncertainty of a difference in daily revenue."""

import math

import numpy as np
from scipy.stats import rankdata


def day_scores(
    actual: np.ndarray, forecast: np.ndarray, k: int = 4
) -> dict[str, float]:
    """Errors of one day, and how well the forecast found its shape."""
    error = forecast - actual
    order, guessed = (
        np.argsort(actual, kind="stable"),
        np.argsort(forecast, kind="stable"),
    )
    # A flat series has no order to agree with.
    flat = np.ptp(actual) == 0 or np.ptp(forecast) == 0
    ranked = 0.0 if flat else np.corrcoef(rankdata(actual), rankdata(forecast))[0, 1]
    return {
        "abs_error": float(np.abs(error).mean()),
        "squared_error": float((error**2).mean()),
        "rank_correlation": float(ranked),
        "cheap_found": len(set(order[:k]) & set(guessed[:k])) / k,
        "dear_found": len(set(order[-k:]) & set(guessed[-k:])) / k,
    }


def resampled_means(
    gains: np.ndarray,
    block: int = 7,
    *,
    size: int | None = None,
    draws: int = 10_000,
    seed: int = 0,
) -> np.ndarray:
    """Mean daily gain of each draw of a moving block bootstrap.

    size: number of days the mean is taken over (default: as many as given).
    """
    size = size or len(gains)
    rng = np.random.default_rng(seed)
    blocks = math.ceil(size / block)
    # Every run of `block` days, and its total over the first `last` of them.
    runs = np.lib.stride_tricks.sliding_window_view(gains, block)
    last = size - (blocks - 1) * block
    starts = rng.integers(0, len(runs), size=(draws, blocks))
    totals = runs.sum(axis=1)[starts[:, :-1]].sum(axis=1)
    totals += runs[:, :last].sum(axis=1)[starts[:, -1]]
    return np.asarray(totals / size)


def interval(
    gains: np.ndarray,
    block: int = 7,
    *,
    size: int | None = None,
    draws: int = 10_000,
    seed: int = 0,
) -> tuple[float, float]:
    """95% interval of the mean daily gain."""
    means = resampled_means(gains, block, size=size, draws=draws, seed=seed)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(low), float(high)


def diebold_mariano(gains: np.ndarray) -> tuple[float, float]:
    """Statistic and two-sided p value for a mean daily gain of zero.

    The variance allows for days being related (Bartlett weights, with the
    usual automatic number of lags).
    """
    n = len(gains)
    lags = int(4 * (n / 100) ** (2 / 9))
    centred = gains - gains.mean()
    variance = centred @ centred / n
    for lag in range(1, lags + 1):
        weight = 1 - lag / (lags + 1)
        variance += 2 * weight * (centred[lag:] @ centred[:-lag]) / n
    statistic = float(gains.mean() / math.sqrt(variance / n))
    return statistic, math.erfc(abs(statistic) / math.sqrt(2))


def top_days_share(gains: np.ndarray, top: int = 10) -> float:
    """Share of the total gain that comes from its best days."""
    return float(np.sort(gains)[-top:].sum() / gains.sum())
