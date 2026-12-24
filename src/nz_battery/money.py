"""Does a network trained to put the half hours in the right order earn more?

The earlier networks were trained to shrink the price error, and earned less than the
current model even though their price error was lowest. A battery earns the gap
between the hours it sells in and the hours it buys in, so here the loss also counts
how well each day's half hours are ordered, weighted by the real price gap (see
network.pair_loss). Everything else is the same as the earlier networks: width 256,
from October 2018, three random starts, refitted every quarter.

The settings and the rule were fixed before the first run. A setting is picked on 2021
and 2022 and judged on 2023 and 2024. It counts as a gain only if, on those two years,
the 95% interval of its daily difference from the network with the same grid points
and no pair loss is above zero. Nothing after 2024 is read.
"""

import hashlib
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
from scipy.stats import rankdata

from nz_battery import deep, network
from nz_battery.backtest import DEVELOPMENT, load, run
from nz_battery.baselines import Days
from nz_battery.dispatch import Battery
from nz_battery.improve import CURRENT, against, worst_days
from nz_battery.models import Spec
from nz_battery.network import Rows
from nz_battery.study import (
    TRAIN_FROM,
    errors,
    fingerprint,
    money,
    pay,
    saved_forecast,
)
from nz_battery.tune import CHECKED_FROM, TREES, average

WIDTH = 256
WEIGHTS = (0.5, 2.0)  # how much the pair loss counts against the price error
HEAVIER = (5.0, 10.0)  # tried after seeing that 2.0 beat 0.5
POINTS = {"one_point": 1, "points_30": 30}
CONTROLS = {f"{name}_plain": (count, 0.0) for name, count in POINTS.items()}


def settings_for(weights: tuple[float, ...]) -> dict[str, tuple[int, float]]:
    """name: (grid points, pair weight), with the controls that have none."""
    return {
        **CONTROLS,
        **{
            f"{name}_pairs_{weight}": (count, weight)
            for name, count in POINTS.items()
            for weight in weights
        },
    }


SETTINGS = settings_for(WEIGHTS)


def control_of(name: str) -> str:
    """The setting with the same grid points and no pair loss."""
    return f"{name.split('_pairs_')[0].removesuffix('_plain')}_plain"


def order_agreement(made: Days, actual: Days, days: list[date]) -> float:
    """Average over days of how well the forecast ranks the half hours (Spearman)."""
    scores = []
    for day in days:
        guess, real = rankdata(made[day]), rankdata(actual[day])
        if guess.std() > 0 and real.std() > 0:
            scores.append(float(np.corrcoef(guess, real)[0, 1]))
    return float(np.mean(scores))


def run_money(data_dir: Path, node: str, heavier: bool = False) -> Path:
    """The first study, or with heavier=True the second one, on bigger weights.

    The second study keeps the networks of the first from disk and fits only the new
    weights. It picks between the new weights alone, on 2021 and 2022, and judges that
    pick on 2023 and 2024 against the same network without the pair loss.
    """
    settings = settings_for(WEIGHTS + HEAVIER if heavier else WEIGHTS)
    candidates = HEAVIER if heavier else WEIGHTS
    first, last = DEVELOPMENT  # nothing after this is read
    actual, operator = load(data_dir, TRAIN_FROM, last, node)
    battery = Battery()
    cache = data_dir / "model_cache" / fingerprint(actual, operator, first, last)

    points = deep.choose_points(data_dir, node, max(POINTS.values()))
    print(f"{len(points)} grid points: {' '.join(points)}", flush=True)
    tables: dict[str, Rows] = {}
    for number, point in enumerate(points, start=1):
        tables[point] = deep.point_rows(data_dir, point)
        print(f"{number}/{len(points)} {point}", flush=True)

    digest = hashlib.sha256(Path(str(network.__file__)).read_bytes())
    for point in points:
        digest.update(point.encode() + tables[point].prices.tobytes())
    kept = data_dir / "model_cache" / f"money_{digest.hexdigest()[:16]}"

    table = run(actual, operator, first, last, battery)
    ceiling = table.filter(table["method"] == "ceiling").sort("day")
    days = ceiling["day"].to_list()
    ceiling_money = ceiling["revenue"].to_numpy()
    picking = np.array([d < CHECKED_FROM for d in days])

    made: dict[str, dict[date, np.ndarray]] = {}
    for name, (count, weight) in settings.items():
        used = {p: tables[p] for p in points[:count]}  # the most unlike come first
        made[name] = network.walk_forward(
            used,
            node,
            network.OPERATOR_FROM,
            first,
            last,
            width=WIDTH,
            huber=False,
            cache=kept / name,
            pairs=weight,
        )
        print(f"{name} done", flush=True)

    def saved(spec: Spec) -> dict[date, np.ndarray]:
        return saved_forecast(cache, actual, operator, first, last, spec)

    ridge = saved(replace(CURRENT, size=1000))
    trees = saved(TREES)  # the usual settings: the search in tune.py found no better
    earned = {n: pay(v, actual, days, battery) for n, v in made.items()}
    tried = [n for n, (_, weight) in settings.items() if weight in candidates]
    best = max(tried, key=lambda n: float(earned[n][picking].mean()))
    made["average_with_money"] = {
        d: (made[best][d] + ridge[d] + trees[d]) / 3 for d in days
    }
    references = {
        "ridge_100": saved(CURRENT),
        "ridge_1000": ridge,
        "average_ridge_trees": average(ridge, trees),
    }
    everything = {**made, **references}
    earned = {n: pay(v, actual, days, battery) for n, v in everything.items()}
    years = np.array([d.year for d in days])
    variants = {}
    for name, value in earned.items():
        checked = {}
        if name in settings and name not in CONTROLS:
            checked["control"] = against(
                value[~picking], earned[control_of(name)][~picking]
            )
        for other in references:
            if other != name:
                checked[other] = against(value[~picking], earned[other][~picking])
        variants[name] = {
            **money(value, battery, ceiling_money),
            "worst_days_average": worst_days(value),
            "by_year": {
                str(y): float(value[years == y].mean() * 365)
                for y in sorted(set(years.tolist()))
            },
            "price_error_mae": errors(everything[name], actual, days)["mae"],
            "order_agreement": order_agreement(everything[name], actual, days),
            "on_checked_years_against": checked,
        }
    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(days),
        "width": WIDTH,
        "grid_points": points,
        "best_with_pair_loss": best,
        "picked_among_weights": list(candidates),
        "picked_on_days_before": CHECKED_FROM.isoformat(),
        "variants": variants,
        "note": "networks are refitted every quarter, ridge and trees every month; "
        "these years had been used before, so any gain is optimistic; "
        "one_point_plain and points_30_plain repeat two earlier variants"
        + (
            "; the weights 5 and 10 were tried after seeing that 2 beat 0.5, and "
            "the other settings are read from the first study"
            if heavier
            else ""
        ),
    }
    out = Path("results") / (
        "money_heavier_development.json" if heavier else "money_development.json"
    )
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return out
