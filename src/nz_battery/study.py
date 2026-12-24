"""Compare the model variants on the development years and pick the final model."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from nz_battery import evaluate, features, models
from nz_battery.backtest import CASES, DEVELOPMENT, load, run
from nz_battery.baselines import METHODS, Days, forecasts
from nz_battery.dispatch import Battery, plan, revenue
from nz_battery.models import Spec, walk_forward

TRAIN_FROM = date(2018, 10, 21)
HELD_OUT_DAYS = 699
BENCHMARKS = ("operator", "corrected_operator")

VARIANTS = [
    Spec(kind, use_operator, transform, size)
    for kind, sizes in (("ridge", (1, 10, 100)), ("lightgbm", (15, 31, 63)))
    for use_operator in (True, False)
    for transform in ("none", "asinh")
    for size in sizes
]


def name_of(spec: Spec) -> str:
    return f"{spec.kind}_{'with' if spec.use_operator else 'without'}_operator"


def fingerprint(actual: Days, operator: Days, first: date, last: date) -> str:
    """Changes when the data, the days or the forecasting code change."""
    digest = hashlib.sha256(f"{TRAIN_FROM} {first} {last}".encode())
    for module in (features, models):
        digest.update(Path(str(module.__file__)).read_bytes())
    for table in (actual, operator):
        for day in sorted(table):
            digest.update(day.isoformat().encode() + table[day].tobytes())
    return digest.hexdigest()[:16]


def data_hash(tables: Mapping[str, Days]) -> str:
    """Changes when the extra inputs change."""
    digest = hashlib.sha256()
    for name in sorted(tables):
        for day in sorted(tables[name]):
            digest.update(f"{name} {day}".encode() + tables[name][day].tobytes())
    return digest.hexdigest()[:12]


def saved_forecast(
    cache: Path,
    actual: Days,
    operator: Days,
    first: date,
    last: date,
    spec: Spec,
    lag: int = 2,
    shape: bool = False,
    extra: Mapping[str, Days] | None = None,
    params: Mapping[str, Any] | None = None,
) -> dict[date, np.ndarray]:
    """walk_forward, kept on disk so that an interrupted run can carry on."""
    name = f"{name_of(spec)}_{spec.transform}_{spec.size}_lag{lag}"
    name += "_shape" if shape else ""
    name += f"_{data_hash(extra)}" if extra else ""
    if params:
        settings = json.dumps(dict(params), sort_keys=True).encode()
        name += f"_{hashlib.sha256(settings).hexdigest()[:12]}"
    path = cache / f"{name}.npz"
    if path.exists():
        with np.load(path) as saved:
            return {date.fromisoformat(day): saved[day] for day in saved.files}
    made = walk_forward(
        actual,
        operator,
        TRAIN_FROM,
        first,
        last,
        spec,
        lag=lag,
        shape=shape,
        extra=extra,
        params=params,
    )
    cache.mkdir(parents=True, exist_ok=True)
    partial = cache / f"{name}.partial.npz"
    arrays: dict[str, Any] = {day.isoformat(): v for day, v in made.items()}
    np.savez(partial, **arrays)
    partial.replace(path)  # a file under its final name is always complete
    return made


def pay(made: Days, actual: Days, days: list[date], battery: Battery) -> np.ndarray:
    """Daily revenue of the plans made from a forecast, at actual prices."""
    return np.array([revenue(plan(made[d], battery), actual[d], battery) for d in days])


def errors(made: Days, actual: Days, days: list[date]) -> dict[str, float]:
    """Forecast measures over the scored days."""
    scores = [evaluate.day_scores(actual[d], made[d]) for d in days]
    weights = [len(actual[d]) for d in days]
    out = {key: float(np.mean([s[key] for s in scores])) for key in scores[0]}
    out["mae"] = float(np.average([s["abs_error"] for s in scores], weights=weights))
    squared = np.average([s["squared_error"] for s in scores], weights=weights)
    out["rmse"] = float(np.sqrt(squared))
    del out["abs_error"], out["squared_error"]
    return out


def money(
    earned: np.ndarray, battery: Battery, ceiling: np.ndarray
) -> dict[str, float]:
    """Revenue per MW per year, and as a share of the ceiling."""
    return {
        "per_mw_year": float(earned.mean() * 365 / battery.power_mw),
        "capture": float(earned.sum() / ceiling.sum()),
    }


def compare(gains: np.ndarray, power_mw: float = 1.0) -> dict[str, object]:
    """A daily revenue difference, in NZD per MW per year."""
    year = 365 / power_mw
    held_out_width = evaluate.interval(gains, 7, size=HELD_OUT_DAYS)
    statistic, p_value = evaluate.diebold_mariano(gains)
    return {
        "added_per_mw_year": float(gains.mean() * year),
        "interval_95": {
            f"block_{b}": [v * year for v in evaluate.interval(gains, b)]
            for b in (7, 14, 28)
        },
        "interval_95_for_held_out_length": [v * year for v in held_out_width],
        "diebold_mariano": {"statistic": statistic, "p_value": p_value},
        # A share of a total that is not a gain would mean nothing.
        "share_from_ten_best_days": evaluate.top_days_share(gains)
        if gains.sum() > 0
        else None,
    }


def development_models(data_dir: Path, node: str, out: Path) -> dict[str, object]:
    """Try every variant, keep the best of each model, and measure the winner."""
    first, last = DEVELOPMENT
    actual, operator = load(data_dir, TRAIN_FROM, last, node)
    main = CASES["main"][0]
    cache = data_dir / "model_cache" / fingerprint(actual, operator, first, last)

    table = run(actual, operator, first, last, main)
    daily = {
        m: table.filter(table["method"] == m).sort("day")["revenue"].to_numpy()
        for m in METHODS
    }
    days = sorted(table["day"].unique().to_list())
    ceiling = daily["ceiling"]
    baseline_made: dict[str, dict[date, np.ndarray]] = {m: {} for m in METHODS[1:]}
    for day in days:
        for method, forecast in forecasts(day, actual, operator).items():
            baseline_made[method][day] = forecast

    tried = []
    best: dict[str, tuple[float, Spec, dict[date, np.ndarray], np.ndarray]] = {}
    for spec in VARIANTS:
        made = saved_forecast(cache, actual, operator, first, last, spec)
        if sorted(made) != days:
            raise ValueError("a model did not forecast exactly the scored days")
        earned = pay(made, actual, days, main)
        row = {**asdict(spec), **money(earned, main, ceiling)}
        tried.append({**row, **errors(made, actual, days)})
        name = name_of(spec)
        if name not in best or earned.mean() > best[name][0]:
            best[name] = (float(earned.mean()), spec, made, earned)
        print(f"{name} {spec.transform} {spec.size}: {row['capture']:.3f}", flush=True)

    final = max(best, key=lambda n: best[n][0])
    cases: dict[str, dict[str, dict[str, float]]] = {}
    for case, (battery, lag) in CASES.items():
        top = run(actual, operator, first, last, battery, lag)
        top = top.filter(top["method"] == "ceiling").sort("day")
        cases[case] = {}
        for name, (_, spec, made, _) in best.items():
            if lag != 2:
                made = saved_forecast(cache, actual, operator, first, last, spec, lag)
            earned = pay(made, actual, days, battery)
            cases[case][name] = money(earned, battery, top["revenue"].to_numpy())
        print(f"{case} done", flush=True)

    others = {m: daily[m] for m in BENCHMARKS}
    others |= {n: b[3] for n, b in best.items() if n != final}
    result: dict[str, object] = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(days),
        "variants_tried": len(VARIANTS),
        "final_model": name_of(best[final][1]),
        "chosen": {n: asdict(b[1]) for n, b in best.items()},
        "baseline_errors": {
            m: errors(made, actual, days) for m, made in baseline_made.items()
        },
        "variants": tried,
        "cases": cases,
        "final_model_against": {
            n: compare(best[final][3] - earned) for n, earned in others.items()
        },
        "note": "settings were chosen on these days, so the figures for the chosen "
        "models are optimistic",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return result
