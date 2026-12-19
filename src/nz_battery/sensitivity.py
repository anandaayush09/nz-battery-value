"""How much the result depends on the battery assumed, on the development years.

Every combination of a few efficiencies, sizes and cycling costs is run with the
same forecasts. Because every combination is run, the Sobol indices are exact for
these values and need no random sampling. The ranges are my own choice.
"""

import json
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np

from nz_battery import backtest, scoring, study
from nz_battery.dispatch import Battery
from nz_battery.models import walk_forward

GRID: dict[str, tuple[float, ...]] = {
    "efficiency": (0.75, 0.80, 0.85, 0.90, 0.95),
    "energy_mwh": (1.0, 2.0, 3.0, 4.0),
    "cycle_cost": (0.0, 10.0, 20.0, 30.0, 40.0),
}
OUTPUTS = ("model", "operator", "added", "capture")
RESULT = Path("results") / "sensitivity_development.json"

_data: dict[str, Any] = {}


def sobol(values: np.ndarray) -> list[tuple[float, float]]:
    """First-order and total Sobol index of each axis of a full grid.

    Each axis is one input, each of its values equally likely.
    """
    whole = values.var()
    if whole == 0:
        raise ValueError("the output does not vary, so there is nothing to share out")
    out = []
    for axis in range(values.ndim):
        rest = tuple(a for a in range(values.ndim) if a != axis)
        first = values.mean(axis=rest).var() / whole
        total = values.var(axis=axis).mean() / whole
        out.append((float(first), float(total)))
    return out


def _start(data_dir: Path, node: str, repo: Path) -> None:
    """Load the prices and make the forecasts once in each process."""
    first, last = backtest.DEVELOPMENT
    actual, operator = backtest.load(data_dir, study.TRAIN_FROM, last, node, repo)
    chosen, final = scoring.read_choice(repo / scoring.DEVELOPMENT_RESULT, node)
    made = walk_forward(actual, operator, study.TRAIN_FROM, first, last, chosen[final])
    days = sorted(made)
    _data.update(actual=actual, operator=operator, made=made, days=days)


def _case(setting: tuple[float, ...]) -> dict[str, float]:
    battery = Battery(**dict(zip(GRID, setting, strict=True)))
    actual, days = _data["actual"], _data["days"]
    earned = {
        name: study.pay(made, actual, days, battery)
        for name, made in (
            ("ceiling", actual),
            ("operator", _data["operator"]),
            ("model", _data["made"]),
        )
    }
    year = 365 / battery.power_mw
    return {
        "model": float(earned["model"].mean() * year),
        "operator": float(earned["operator"].mean() * year),
        "added": float((earned["model"] - earned["operator"]).mean() * year),
        "capture": float(earned["model"].sum() / earned["ceiling"].sum()),
    }


def run_sensitivity(
    data_dir: Path, node: str, workers: int = 2, repo: Path = Path(".")
) -> Path:
    settings = list(product(*GRID.values()))
    cases = []
    with ProcessPoolExecutor(
        workers, initializer=_start, initargs=(data_dir, node, repo)
    ) as pool:
        for count, case in enumerate(pool.map(_case, settings), 1):
            cases.append(case)
            print(f"{count}/{len(settings)}", flush=True)
    shape = tuple(len(v) for v in GRID.values())
    tables = {o: np.array([c[o] for c in cases]).reshape(shape) for o in OUTPUTS}
    first, last = backtest.DEVELOPMENT
    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "units": "NZD per MW per year; capture is share of ceiling",
        "grid": GRID,
        "summary": {
            o: {
                "lowest_median_highest": [
                    float(v) for v in np.percentile(t, [0, 50, 100])
                ],
                "sobol_first_and_total": dict(zip(GRID, sobol(t), strict=True)),
            }
            for o, t in tables.items()
        },
        "cases": [
            dict(zip(GRID, setting, strict=True)) | case
            for setting, case in zip(settings, cases, strict=True)
        ],
    }
    out = repo / RESULT
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii", newline="\n")
    return out
