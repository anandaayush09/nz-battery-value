"""Ridge and boosted-tree price forecasts, refitted on the first of each month."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
from lightgbm import LGBMRegressor
from sklearn.linear_model import Ridge

from nz_battery import features
from nz_battery.baselines import Days

Predict = Callable[[np.ndarray], np.ndarray]


@dataclass(frozen=True)
class Spec:
    kind: str  # "ridge" or "lightgbm"
    use_operator: bool
    transform: str  # "none" or "asinh"
    size: float  # ridge: penalty strength; lightgbm: leaves per tree


def _ridge(
    x: np.ndarray, y: np.ndarray, names: tuple[str, ...], alpha: float
) -> Predict:
    """One ridge regression for each half hour of the day."""
    slot, weekday = names.index("slot"), names.index("weekday")
    others = [i for i in range(len(names)) if i not in (slot, weekday)]

    def design(rows: np.ndarray) -> np.ndarray:
        week = np.eye(7)[rows[:, weekday].astype(int)]
        return np.column_stack([rows[:, others], week])

    fitted = {}
    for half_hour in range(48):
        mine = x[:, slot] == half_hour
        inputs = design(x[mine])
        mean, spread = inputs.mean(axis=0), inputs.std(axis=0)
        spread[spread == 0] = 1
        model = Ridge(alpha=alpha).fit((inputs - mean) / spread, y[mine])
        fitted[half_hour] = (mean, spread, model)

    def predict(rows: np.ndarray) -> np.ndarray:
        out = np.empty(len(rows))
        for half_hour in np.unique(rows[:, slot]).astype(int):
            mine = rows[:, slot] == half_hour
            mean, spread, model = fitted[half_hour]
            out[mine] = model.predict((design(rows[mine]) - mean) / spread)
        return out

    return predict


def _trees(
    x: np.ndarray, y: np.ndarray, leaves: int, params: Mapping[str, Any] | None
) -> Predict:
    usual: dict[str, Any] = {
        "num_leaves": leaves,
        "n_estimators": 400,
        "learning_rate": 0.05,
        "min_child_samples": 50,
    }
    model = LGBMRegressor(
        **usual | dict(params or {}),
        random_state=0,
        deterministic=True,
        force_row_wise=True,
        n_jobs=1,  # more threads stall when the machine is busy
        verbosity=-1,
    ).fit(x, y)
    return lambda rows: np.asarray(model.predict(rows))


def fit(
    x: np.ndarray,
    y: np.ndarray,
    names: tuple[str, ...],
    spec: Spec,
    params: Mapping[str, Any] | None = None,
) -> Predict:
    """Fit on the given rows only. Any scaling is learned from these rows too.

    params: LightGBM settings that replace the usual ones.
    """
    if spec.transform == "asinh":
        middle = float(np.median(y))
        scale = float(np.median(np.abs(y - middle))) or 1.0
    elif spec.transform == "none":
        middle, scale = 0.0, 1.0
    else:
        raise ValueError(f"unknown transform {spec.transform}")
    levels = [i for i, n in enumerate(names) if n in features.PRICE_LEVELS]
    gaps = [i for i, n in enumerate(names) if n in features.PRICE_GAPS]
    squeeze = spec.transform == "asinh"

    def shrink(rows: np.ndarray) -> np.ndarray:
        if not squeeze:
            return rows
        out = rows.copy()
        out[:, levels] = np.arcsinh((rows[:, levels] - middle) / scale)
        out[:, gaps] = np.arcsinh(rows[:, gaps] / scale)
        return out

    target = np.arcsinh((y - middle) / scale) if squeeze else y
    if spec.kind == "ridge":
        model = _ridge(shrink(x), target, names, spec.size)
    elif spec.kind == "lightgbm":
        model = _trees(shrink(x), target, int(spec.size), params)
    else:
        raise ValueError(f"unknown kind {spec.kind}")

    def predict(rows: np.ndarray) -> np.ndarray:
        out = model(shrink(rows))
        return np.sinh(out) * scale + middle if squeeze else out

    return predict


def walk_forward(
    actual: Days,
    operator: Days,
    first_train: date,
    first: date,
    last: date,
    spec: Spec,
    *,
    lag: int = 2,
    shape: bool = False,
    extra: Mapping[str, Days] | None = None,
    params: Mapping[str, Any] | None = None,
) -> dict[date, np.ndarray]:
    """Forecasts for first to last. Each month's model is fitted on what was
    known when the plan for its first day was made."""
    table = features.build(
        actual,
        operator,
        first_train,
        last,
        lag=lag,
        use_operator=spec.use_operator,
        shape=shape,
        extra=extra,
    )
    made: dict[date, np.ndarray] = {}
    month = None
    for day, rows in zip(table.days, table.x, strict=True):
        if day < first:
            continue
        if day.replace(day=1) != month:
            month = day.replace(day=1)
            known_until = month - timedelta(days=lag)
            train = [i for i, d in enumerate(table.days) if d <= known_until]
            if not train:
                raise ValueError(f"nothing to fit on for {month:%Y-%m}")
            model = fit(
                np.vstack([table.x[i] for i in train]),
                np.concatenate([table.y[i] for i in train]),
                table.names,
                spec,
                params,
            )
        made[day] = model(rows)
    return made
