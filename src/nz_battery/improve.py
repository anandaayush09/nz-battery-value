"""Try three ways to earn more from the same data, on the development years only.

The variants and the rule for keeping one were fixed before the first run, except
LATER: two larger penalties, added after the first results showed that 1000 helped.
"""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np

from nz_battery import blend, evaluate, scenarios
from nz_battery.backtest import DEVELOPMENT, load, run
from nz_battery.baselines import Days
from nz_battery.dispatch import Battery, careful_plan, plan, revenue
from nz_battery.models import Spec
from nz_battery.study import TRAIN_FROM, fingerprint, money, pay, saved_forecast

# Forecasts start a year early, so that 2021 already has past errors.
WARM_UP = date(2020, 1, 1)
CURRENT = Spec("ridge", use_operator=True, transform="asinh", size=100)
STRONGER = Spec("ridge", use_operator=True, transform="asinh", size=1000)
LATER = {
    f"current_penalty_{size}": replace(CURRENT, size=size) for size in (3000, 10000)
}
MODELS = {  # name: (settings, with the shape of the day)
    "current": (CURRENT, False),
    "current_penalty_1000": (STRONGER, False),  # a control, not an idea
    "day_shape_100": (CURRENT, True),
    "day_shape_1000": (STRONGER, True),
    **{name: (spec, False) for name, spec in LATER.items()},
}
IDEAS = {
    "mix_by_time_of_day": ("mix_6_hours", "mix_3_hours"),
    "shape_of_the_day": ("day_shape_100", "day_shape_1000"),
    "several_futures": ("futures_average",),
}
BLOCK_HOURS = {"mix_6_hours": 6, "mix_3_hours": 3}
WORST = 0.05  # share of days called bad


def p_value(gains: np.ndarray) -> float:
    """Two-sided, from the 7-day block bootstrap."""
    means = evaluate.resampled_means(gains, 7)
    below = (np.sum(means <= 0) + 1) / (len(means) + 1)
    above = (np.sum(means >= 0) + 1) / (len(means) + 1)
    return float(min(1.0, 2 * min(below, above)))


def holm(p_values: dict[str, float], level: float = 0.05) -> set[str]:
    """The names that still pass after allowing for testing several ideas."""
    passed: set[str] = set()
    for k, name in enumerate(sorted(p_values, key=lambda n: p_values[n])):
        if p_values[name] > level / (len(p_values) - k):
            break
        passed.add(name)
    return passed


def against(earned: np.ndarray, base: np.ndarray) -> dict[str, object]:
    """A daily revenue difference, in NZD per MW per year."""
    gains = earned - base
    return {
        "added_per_mw_year": float(gains.mean() * 365),
        "interval_95": [v * 365 for v in evaluate.interval(gains, 7)],
        "p_value": p_value(gains),
    }


def worst_days(earned: np.ndarray) -> float:
    """Average revenue of the worst share of days, in NZD per MW."""
    count = max(1, round(WORST * len(earned)))
    return float(np.sort(earned)[:count].mean())


def run_improvement(data_dir: Path, node: str) -> Path:
    first, last = DEVELOPMENT  # nothing after this is read
    actual, operator = load(data_dir, TRAIN_FROM, last, node)
    battery = Battery()
    cache = data_dir / "model_cache" / fingerprint(actual, operator, WARM_UP, last)

    table = run(actual, operator, first, last, battery)
    days = sorted(table["day"].unique().to_list())
    ceiling = table.filter(table["method"] == "ceiling").sort("day")
    ceiling_money = ceiling["revenue"].to_numpy()

    made: dict[str, dict[date, np.ndarray]] = {}
    earned: dict[str, np.ndarray] = {}
    for name, (spec, shape) in MODELS.items():
        made[name] = saved_forecast(
            cache, actual, operator, WARM_UP, last, spec, shape=shape
        )
        earned[name] = pay(made[name], actual, days, battery)
        print(f"{name} done", flush=True)

    for name, hours in BLOCK_HOURS.items():
        made[name] = blend.mix(made["current"], operator, actual, days, hours=hours)
        earned[name] = pay(made[name], actual, days, battery)
        print(f"{name} done", flush=True)

    base = earned["current"]
    average, careful = _futures(made["current"], actual, days, battery)
    earned["futures_average"], earned["futures_careful"] = average, careful
    print("futures done", flush=True)

    chosen = {
        idea: max(names, key=lambda n: float(earned[n].mean()))
        for idea, names in IDEAS.items()
    }
    p_values = {idea: p_value(earned[n] - base) for idea, n in chosen.items()}
    significant = holm(p_values)
    kept = [
        idea
        for idea, n in chosen.items()
        if idea in significant and earned[n].mean() > base.mean()
    ]
    together = _together(kept, chosen, made, actual, operator, days, battery)
    if together is not None:
        earned["winners_together"] = together

    years = np.array([d.year for d in days])
    variants = {
        name: {
            **money(value, battery, ceiling_money),
            "worst_days_average": worst_days(value),
            "by_year": {
                str(year): float(value[years == year].mean() * 365)
                for year in sorted(set(years.tolist()))
            },
            "against_current": None if name == "current" else against(value, base),
        }
        for name, value in earned.items()
    }
    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(days),
        "variants": variants,
        "ideas": {
            idea: {
                "best_variant": name,
                "p_value": p_values[idea],
                "kept": idea in kept,
            }
            for idea, name in chosen.items()
        },
        "shape_against_control": against(
            earned["day_shape_1000"], earned["current_penalty_1000"]
        ),
        "added_after_the_first_results": list(LATER),
        "note": "the other variants and the rule were fixed before the first run; "
        "these years had been used before, so any gain is optimistic",
    }
    out = Path("results") / "improvement_development.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return out


def _futures(
    made: Days,
    actual: Days,
    days: list[date],
    battery: Battery,
) -> tuple[np.ndarray, np.ndarray]:
    """Daily revenue of the plan on the average future, and of the careful plan."""
    errors = scenarios.past_errors(made, actual)
    average, careful = [], []
    for day in days:
        rows = scenarios.futures(day, made[day], errors)
        average.append(revenue(plan(rows.mean(axis=0), battery), actual[day], battery))
        careful.append(revenue(careful_plan(rows, battery), actual[day], battery))
    return np.array(average), np.array(careful)


def _together(
    kept: list[str],
    chosen: dict[str, str],
    made: dict[str, dict[date, np.ndarray]],
    actual: Days,
    operator: Days,
    days: list[date],
    battery: Battery,
) -> np.ndarray | None:
    """The kept ideas stacked: model inputs, then the mix, then the futures."""
    if len(kept) < 2:
        return None
    name = chosen["shape_of_the_day"] if "shape_of_the_day" in kept else "current"
    forecast = made[name]
    if "mix_by_time_of_day" in kept:
        hours = BLOCK_HOURS[chosen["mix_by_time_of_day"]]
        # The mix needs a year of past forecasts, so it starts a year after them;
        # the futures then need 100 mixed days before the first scored one.
        early = [d for d in forecast if d >= date(2020, 4, 1) and d in operator]
        forecast = blend.mix(forecast, operator, actual, early, hours=hours)
    if "several_futures" not in kept:
        return pay(forecast, actual, days, battery)
    errors = scenarios.past_errors(forecast, actual)
    return np.array(
        [
            revenue(
                plan(scenarios.futures(d, forecast[d], errors).mean(axis=0), battery),
                actual[d],
                battery,
            )
            for d in days
        ]
    )
