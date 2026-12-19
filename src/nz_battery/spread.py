"""Does the final model also beat the operator forecast at the other grid points?

The model and settings chosen at one grid point are fitted afresh at every grid
point and compared with the operator forecast there, on the development years.
Nothing is chosen again. Each finished grid point is saved, so an interrupted run
carries on.
"""

import hashlib
import inspect
import json
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

from nz_battery import backtest, dispatch, evaluate, ranking, scoring, study
from nz_battery.models import Spec, walk_forward

RANKED = Path("results") / "ranking.json"  # lists the grid points with full history
RESULT = Path("results") / "spread_development.json"
CHOSEN_AT = "OTA2201"
METHODS = ("ceiling", "operator", "model")


def cache_name(node: str, spec: Spec, data_key: str) -> str:
    """Changes with anything a saved figure depends on."""
    made_from = f"{data_key} {spec} {ranking.BATTERY}"
    digest = hashlib.sha256(made_from.encode())
    for part in (ranking.earn, study.pay, dispatch):
        digest.update(inspect.getsource(part).encode())
    return f"{node}_{digest.hexdigest()[:16]}.npz"


def fill_node(data_dir: Path, node: str, spec: Spec) -> Path:
    """Daily revenue at one grid point, computed once and then read back."""
    first, last = backtest.DEVELOPMENT
    actual, operator = backtest.load(data_dir, study.TRAIN_FROM, last, node)
    key = study.fingerprint(actual, operator, first, last)
    out = data_dir / "spread_cache" / cache_name(node, spec, key)
    if out.exists():
        return out
    made = walk_forward(actual, operator, study.TRAIN_FROM, first, last, spec)
    arrays: dict[str, Any] = ranking.earn(actual, operator, first, last)
    scored = sorted(made)
    if [d.toordinal() for d in scored] != arrays["day"].tolist():
        raise ValueError(f"{node}: the model did not forecast exactly the scored days")
    arrays["model"] = study.pay(made, actual, scored, ranking.BATTERY)
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(f"{node}.partial.npz")
    np.savez(partial, **arrays)
    partial.replace(out)  # a file under its final name is always complete
    return out


def summarise(daily: dict[str, ranking.Daily], sites: Sequence[str]) -> dict[str, Any]:
    """What the model adds over the operator forecast, across grid points."""
    nodes = sorted(daily)
    days = sorted(set.intersection(*(set(daily[n]["day"].tolist()) for n in nodes)))
    table = {
        m: np.array([daily[n][m][np.isin(daily[n]["day"], days)] for n in nodes])
        for m in METHODS
    }
    year = 365 / ranking.BATTERY.power_mw
    mean = {m: table[m].mean(axis=1) * year for m in METHODS}
    added = mean["model"] - mean["operator"]

    def across(rows: list[int]) -> dict[str, Any]:
        # Neighbouring points move together, so the interval resamples days of the
        # average over points rather than treating points as independent.
        daily_gain = (table["model"][rows] - table["operator"][rows]).mean(axis=0)
        low, high = evaluate.interval(daily_gain, 7)
        values = added[rows]
        return {
            "grid_points": len(rows),
            "where_the_model_earns_more": int((values > 0).sum()),
            "added_lowest_quarter_median_highest_quarter_highest": [
                float(v) for v in np.percentile(values, [0, 25, 50, 75, 100])
            ],
            "mean_added": float(values.mean()),
            "mean_added_interval_95": [low * year, high * year],
        }

    return {
        "days_counted": len(days),
        "all_grid_points": across(list(range(len(nodes)))),
        "one_per_site": across([nodes.index(n) for n in sites]),
        "revenue": {
            n: {m: round(float(mean[m][row]), 1) for m in METHODS}
            for row, n in enumerate(nodes)
        },
    }


def run_spread(data_dir: Path, workers: int = 2, repo: Path = Path(".")) -> Path:
    nodes = sorted(json.loads((repo / RANKED).read_text())["revenue"])
    chosen, final = scoring.read_choice(repo / scoring.DEVELOPMENT_RESULT, CHOSEN_AT)
    spec = chosen[final]
    # The workers start fresh and read these: one thread each, or they fight.
    os.environ["OMP_NUM_THREADS"] = os.environ["POLARS_MAX_THREADS"] = "1"
    saved: dict[str, Path] = {}
    with ProcessPoolExecutor(workers) as pool:
        jobs = {pool.submit(fill_node, data_dir, n, spec): n for n in nodes}
        for count, job in enumerate(as_completed(jobs), 1):
            saved[jobs[job]] = job.result()
            print(f"{count}/{len(nodes)} {jobs[job]}", flush=True)
    daily = {}
    for node, path in saved.items():
        with np.load(path) as arrays:
            daily[node] = {k: arrays[k] for k in arrays.files}
    first, last = backtest.DEVELOPMENT
    result = {
        "first": first.isoformat(),
        "last": last.isoformat(),
        "model": {"name": final, "transform": spec.transform, "size": spec.size},
        "chosen_at": CHOSEN_AT,
        "units": "NZD per MW per year, 1 MW / 2 MWh",
        **summarise(daily, ranking.one_per_site(list(daily))),
    }
    out = repo / RESULT
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii", newline="\n")
    return out
