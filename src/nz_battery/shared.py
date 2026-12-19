"""One ridge model for every grid point against one model for each.

The shared model has the same inputs and penalty as the chosen one and is fitted on
all grid points together, on the development years. Ridge needs only sums of
products of its inputs, so they are added up grid point by grid point instead of
holding every row in memory. The squeeze applied to prices is set once, from one
grid point's days before the first scored one, so that the sums can be added.
"""

import json
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from nz_battery import backtest, evaluate, features, ranking, scoring, spread, study
from nz_battery.baselines import Days
from nz_battery.models import Spec

LAG = 2
RESULT = Path("results") / "shared_development.json"


@dataclass
class Sums:
    """For each refit month and half hour, over the days first usable then."""

    n: np.ndarray  # (months, 48)
    x: np.ndarray  # (months, 48, inputs)
    y: np.ndarray  # (months, 48)
    xx: np.ndarray  # (months, 48, inputs, inputs)
    xy: np.ndarray  # (months, 48, inputs)

    def add(self, other: "Sums") -> None:
        for name in ("n", "x", "y", "xx", "xy"):
            setattr(self, name, getattr(self, name) + getattr(other, name))


def first_refit(day: date) -> date:
    """The first month whose model may learn from this day."""
    ready = day + timedelta(days=LAG)
    return (
        ready
        if ready.day == 1
        else (ready.replace(day=28) + timedelta(days=4)).replace(day=1)
    )


def refit_months(first_day: date, last: date) -> list[date]:
    out, month = [], first_refit(first_day)
    while month <= last:
        out.append(month)
        month = (month + timedelta(days=32)).replace(day=1)
    return out


def design(
    rows: np.ndarray, names: tuple[str, ...], middle: float, scale: float
) -> np.ndarray:
    """The inputs exactly as the single grid point ridge sees them."""
    levels = [i for i, n in enumerate(names) if n in features.PRICE_LEVELS]
    gaps = [i for i, n in enumerate(names) if n in features.PRICE_GAPS]
    out = rows.copy()
    out[:, levels] = np.arcsinh((rows[:, levels] - middle) / scale)
    out[:, gaps] = np.arcsinh(rows[:, gaps] / scale)
    slot, weekday = names.index("slot"), names.index("weekday")
    others = [i for i in range(len(names)) if i not in (slot, weekday)]
    week = np.eye(7)[rows[:, weekday].astype(int)]
    return np.column_stack([out[:, others], week])


def add_up(
    table: features.Table, months: Sequence[date], middle: float, scale: float
) -> Sums:
    width = len(table.names) - 2 + 7
    shape = (len(months), 48)
    sums = Sums(
        np.zeros(shape),
        np.zeros((*shape, width)),
        np.zeros(shape),
        np.zeros((*shape, width, width)),
        np.zeros((*shape, width)),
    )
    index = {month: i for i, month in enumerate(months)}
    buckets: dict[int, list[int]] = {}
    for i, day in enumerate(table.days):
        if (month := first_refit(day)) in index:
            buckets.setdefault(index[month], []).append(i)
    slot = table.names.index("slot")
    for month_index, mine in buckets.items():
        rows = np.vstack([table.x[i] for i in mine])
        x = design(rows, table.names, middle, scale)
        y = np.arcsinh((np.concatenate([table.y[i] for i in mine]) - middle) / scale)
        for half_hour in range(48):
            keep = rows[:, slot] == half_hour
            a, b = x[keep], y[keep]
            at = (month_index, half_hour)
            sums.n[at] = len(b)
            sums.x[at] = a.sum(axis=0)
            sums.y[at] = b.sum()
            sums.xx[at] = a.T @ a
            sums.xy[at] = a.T @ b
    return sums


def solve(sums: Sums, alpha: float) -> tuple[np.ndarray, np.ndarray]:
    """Weights and intercepts on the unscaled inputs, for each month and half hour.

    Each month uses its own sums and all earlier ones.
    """
    n, x, y = (a.cumsum(axis=0) for a in (sums.n, sums.x, sums.y))
    xx, xy = sums.xx.cumsum(axis=0), sums.xy.cumsum(axis=0)
    weights, intercepts = np.zeros_like(x), np.zeros_like(y)
    for at in np.ndindex(n.shape):
        if n[at] == 0:
            raise ValueError("nothing to fit on for a month and half hour")
        mean, mean_y = x[at] / n[at], y[at] / n[at]
        centred = xx[at] - n[at] * np.outer(mean, mean)
        width = np.sqrt(np.clip(np.diag(centred) / n[at], 0, None))
        width[width < 1e-9] = 1
        a = centred / np.outer(width, width) + alpha * np.eye(len(width))
        b = (xy[at] - mean * y[at]) / width
        weights[at] = np.linalg.solve(a, b) / width
        intercepts[at] = mean_y - weights[at] @ mean
    return weights, intercepts


def table_of(data_dir: Path, node: str) -> tuple[features.Table, Days, Days]:
    last = backtest.DEVELOPMENT[1]
    actual, operator = backtest.load(data_dir, study.TRAIN_FROM, last, node)
    table = features.build(
        actual, operator, study.TRAIN_FROM, last, lag=LAG, use_operator=True
    )
    return table, actual, operator


def node_sums(data_dir: Path, node: str, middle: float, scale: float) -> Sums:
    table = table_of(data_dir, node)[0]
    months = refit_months(study.TRAIN_FROM, backtest.DEVELOPMENT[1])
    return add_up(table, months, middle, scale)


def forecast(
    table: features.Table,
    weights: np.ndarray,
    intercepts: np.ndarray,
    months: Sequence[date],
    middle: float,
    scale: float,
    first: date,
) -> dict[date, np.ndarray]:
    index = {month: i for i, month in enumerate(months)}
    slot = table.names.index("slot")
    made = {}
    for day, rows in zip(table.days, table.x, strict=True):
        if day < first:
            continue
        month = index[day.replace(day=1)]
        x = design(rows, table.names, middle, scale)
        half_hours = rows[:, slot].astype(int)
        squeezed = (x * weights[month, half_hours]).sum(axis=1)
        made[day] = np.sinh(squeezed + intercepts[month, half_hours]) * scale + middle
    return made


def node_revenue(
    data_dir: Path,
    node: str,
    fitted: Path,
    middle: float,
    scale: float,
    own: Spec,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The days, then revenue of the shared model, the point's own and the operator."""
    with np.load(spread.fill_node(data_dir, node, own)) as saved:
        days, mine, operator = saved["day"], saved["model"], saved["operator"]
    table, actual, _ = table_of(data_dir, node)
    first, last = backtest.DEVELOPMENT
    months = refit_months(study.TRAIN_FROM, last)
    with np.load(fitted) as model:
        made = forecast(
            table, model["weights"], model["intercepts"], months, middle, scale, first
        )
    scored = [date.fromordinal(int(d)) for d in days]
    return days, study.pay(made, actual, scored, ranking.BATTERY), mine, operator


def summarise(rows: dict[str, tuple[np.ndarray, ...]]) -> dict[str, Any]:
    """Compare on the days every grid point has.

    Each entry of rows is the day numbers, then daily revenue of the shared model,
    of the grid point's own model and of the operator forecast.
    """
    nodes = sorted(rows)
    days = sorted(set.intersection(*(set(rows[n][0].tolist()) for n in nodes)))
    shared, own, operator = (
        np.array([rows[n][part][np.isin(rows[n][0], days)] for n in nodes])
        for part in (1, 2, 3)
    )

    def against(other: np.ndarray) -> dict[str, Any]:
        gap = shared - other
        per_point = gap.mean(axis=1) * 365
        # Neighbouring points move together, so the interval resamples days of the
        # average over points rather than treating points as independent.
        low, high = evaluate.interval(gap.mean(axis=0), 7)
        return {
            "shared_earns_more_at": int((per_point > 0).sum()),
            "median": float(np.median(per_point)),
            "mean": float(per_point.mean()),
            "mean_interval_95": [low * 365, high * 365],
        }

    return {
        "grid_points": len(nodes),
        "days_counted": len(days),
        "shared_minus_own": against(own),
        "shared_minus_operator": against(operator),
        "revenue": {
            n: {
                "shared": round(float(shared[row].mean() * 365), 1),
                "own": round(float(own[row].mean() * 365), 1),
            }
            for row, n in enumerate(nodes)
        },
    }


def run_shared(data_dir: Path, workers: int = 2, repo: Path = Path(".")) -> Path:
    nodes = sorted(json.loads((repo / spread.RANKED).read_text())["revenue"])
    chosen, final = scoring.read_choice(
        repo / scoring.DEVELOPMENT_RESULT, spread.CHOSEN_AT
    )
    spec = chosen[final]
    if spec.kind != "ridge" or spec.transform != "asinh" or not spec.use_operator:
        raise ValueError("the shared model mirrors the chosen ridge only")
    first, last = backtest.DEVELOPMENT
    early, _ = backtest.load(data_dir, study.TRAIN_FROM, last, spread.CHOSEN_AT)
    before = np.concatenate(
        [v for d, v in early.items() if d <= first - timedelta(LAG)]
    )
    middle = float(np.median(before))
    scale = float(np.median(np.abs(before - middle))) or 1.0
    os.environ["OMP_NUM_THREADS"] = os.environ["POLARS_MAX_THREADS"] = "1"
    fitted = data_dir / "shared_model.npz"
    with ProcessPoolExecutor(workers) as pool:
        total: Sums | None = None
        jobs = {pool.submit(node_sums, data_dir, n, middle, scale) for n in nodes}
        for count, job in enumerate(as_completed(jobs), 1):
            part = job.result()
            jobs.discard(job)  # let its arrays be freed
            if total is None:
                total = part
            else:
                total.add(part)
            print(f"summed {count}/{len(nodes)}", flush=True)
        assert total is not None
        weights, intercepts = solve(total, spec.size)
        np.savez(fitted, weights=weights, intercepts=intercepts)
        scored = {
            pool.submit(node_revenue, data_dir, n, fitted, middle, scale, spec): n
            for n in nodes
        }
        rows: dict[str, tuple[np.ndarray, ...]] = {}
        for count, done in enumerate(as_completed(scored), 1):
            rows[scored[done]] = done.result()
            print(f"scored {count}/{len(nodes)}", flush=True)
    result = {
        "first": first.isoformat(),
        "last": last.isoformat(),
        "penalty": spec.size,
        "squeeze_set_at": spread.CHOSEN_AT,
        "units": "NZD per MW per year, 1 MW / 2 MWh",
        **summarise(rows),
    }
    out = repo / RESULT
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii", newline="\n")
    return out
