"""When the plan is made: an earlier or later decision, and re-planning in the day.

Both use the development years and one grid point.

Decision time: the day ahead plan made from the run available at 12:30, 14:30 (the
study's choice) or 18:30 on the day before. A run reaches about 36 hours ahead, so
nothing much earlier than 12:30 covers the whole day. A run also leaves out the
first four hours or so after it is made, so for a plan made at 23:30 each half
hour takes the newest run that covers it.

Re-planning: start from the day ahead plan, then each time a newer operator run
appears, plan the rest of the day again from the charge the battery then holds. A
run starts about four hours after it is made, so the half hours before that keep
the older forecast. A run may change half hours that start at least 30 minutes
after its stamp. Half hours are counted from midnight, so the two clock change
days of each year are an hour out.

The runs made in the evening already cover the whole next day, so they replace the
starting forecast before the day begins: starting from my model's plan or from the
operator's gives the same result. The 23:30 decision time separates what those
evening runs add from what re-planning during the day adds.
"""

import json
import math
import zipfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from nz_battery import backtest, evaluate, forecasts, holdout, scoring, study
from nz_battery.baselines import Days
from nz_battery.dispatch import HOURS, Battery, Plan, plan, revenue
from nz_battery.models import walk_forward
from nz_battery.timegrid import days, periods_in_day

CUTOFFS = (time(12, 30), time(14, 30), time(18, 30))
LATE = time(23, 30)
PUBLISHED_AFTER = timedelta(minutes=30)
RESULT = Path("results") / "timing_development.json"

# (first half hour it may change, the half hours it covers, their prices)
Update = tuple[int, np.ndarray, np.ndarray]


def runs_after_decision(data_dir: Path, day: date, node: str) -> list[Update]:
    """Every operator run newer than the day ahead one that can still matter."""
    decided = datetime.combine(day - timedelta(days=1), forecasts.CUTOFF)
    midnight = datetime.combine(day, time())
    out: list[Update] = []
    for run_day in (day - timedelta(days=1), day):
        path = forecasts.zip_path(data_dir, run_day)
        if not path.exists():
            continue
        with zipfile.ZipFile(path) as archive:
            for stamp, member in sorted(forecasts.run_times(archive)):
                if datetime.combine(run_day, stamp) <= decided:
                    continue
                frame = forecasts.parse_run(forecasts.read_member(archive, member))
                made_at = frame["run_time"].max()
                assert isinstance(made_at, datetime)
                after = made_at + PUBLISHED_AFTER - midnight
                first = max(0, math.ceil(after / timedelta(minutes=30)))
                if first >= periods_in_day(day):
                    break
                mine = frame.filter(pl.col("node") == node, pl.col("trade_date") == day)
                mine = mine.filter(pl.col("period") > first)
                if mine.height:
                    at = mine["period"].to_numpy() - 1
                    out.append((first, at, mine["price"].to_numpy()))
    return out


def latest_before_the_day(start: np.ndarray, updates: list[Update]) -> np.ndarray:
    """The newest price for each half hour from the runs made before the day."""
    out = start.astype(float).copy()
    for first, at, prices in updates:  # oldest run first
        if first == 0:
            out[at] = prices
    return out


def replan(start: np.ndarray, updates: list[Update], battery: Battery) -> Plan:
    """What the battery does if it plans the rest of the day at each update."""
    forecast = start.astype(float).copy()
    made = plan(forecast, battery)
    charge, discharge = made.charge.copy(), made.discharge.copy()
    one_way = battery.efficiency**0.5
    for first, at, prices in sorted(updates, key=lambda u: u[0]):
        forecast[at] = prices
        stored = HOURS * float(
            (charge[:first] * one_way - discharge[:first] / one_way).sum()
        )
        used = HOURS * float(discharge[:first].sum()) / one_way
        rest = plan(forecast[first:], battery, start_mwh=stored, used_mwh=used)
        charge[first:], discharge[first:] = rest.charge, rest.discharge
    return Plan(charge, discharge)


def forecasts_at(
    data_dir: Path, first: date, last: date, node: str, cutoff: time
) -> Days:
    """The operator forecast as it stood at another time of the day before."""
    out = {}
    for day in days(first, last):
        frame, _ = forecasts.day_ahead(data_dir, day, cutoff)
        if frame is None:
            continue
        mine = frame.filter(pl.col("node") == node).sort("period")
        expected = periods_in_day(day)
        if mine.height == expected and mine["period"].max() == expected:
            out[day] = mine["price"].to_numpy()
    return out


def summarise(earned: dict[str, np.ndarray], base: str) -> dict[str, Any]:
    """Revenue of each way of deciding, and what it adds over the base one."""
    out: dict[str, Any] = {}
    for name, values in earned.items():
        out[name] = {"per_mw_year": float(values.mean() * 365)}
        if name != base:
            gain = values - earned[base]
            low, high = evaluate.interval(gain, 7)
            out[name]["added"] = float(gain.mean() * 365)
            out[name]["added_interval_95"] = [low * 365, high * 365]
    return out


def run_timing(data_dir: Path, node: str, repo: Path = Path(".")) -> Path:
    first, last = backtest.DEVELOPMENT
    holdout.check_access(last, frozen=holdout.plan_is_frozen(repo), scoring=False)
    actual, published = backtest.load(data_dir, study.TRAIN_FROM, last, node, repo)
    chosen, final = scoring.read_choice(repo / scoring.DEVELOPMENT_RESULT, node)
    battery = Battery()

    operator: dict[time, Days] = {}
    model: dict[time, Days] = {}
    for cutoff in CUTOFFS:
        operator[cutoff] = (
            published
            if cutoff == forecasts.CUTOFF
            else forecasts_at(data_dir, study.TRAIN_FROM, last, node, cutoff)
        )
        model[cutoff] = walk_forward(
            actual, operator[cutoff], study.TRAIN_FROM, first, last, chosen[final]
        )
        print(f"forecasts at {cutoff:%H:%M} done", flush=True)

    updates = {d: runs_after_decision(data_dir, d, node) for d in published}
    operator[LATE] = {
        d: latest_before_the_day(published[d], updates[d]) for d in published
    }
    model[LATE] = walk_forward(
        actual, operator[LATE], study.TRAIN_FROM, first, last, chosen[final]
    )
    print(f"forecasts at {LATE:%H:%M} done", flush=True)

    scored = sorted(set.intersection(*(set(m) for m in model.values())))
    earned: dict[str, np.ndarray] = {}
    for cutoff in (*CUTOFFS, LATE):
        for name, made in (("operator", operator[cutoff]), ("model", model[cutoff])):
            earned[f"{name}_{cutoff:%H%M}"] = study.pay(made, actual, scored, battery)
    print("day ahead plans done", flush=True)

    again = []
    for count, day in enumerate(scored, 1):
        done = replan(published[day], updates[day], battery)
        again.append(revenue(done, actual[day], battery))
        if count % 200 == 0:
            print(f"re-planned {count}/{len(scored)}", flush=True)
    earned["replanned"] = np.array(again)

    late = f"operator_{LATE:%H%M}"
    against_late = summarise(
        {late: earned[late], "replanned": earned["replanned"]}, late
    )["replanned"]

    result = {
        "node": node,
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(scored),
        "model": final,
        "units": "NZD per MW per year; added is over the 14:30 operator plan",
        "ways": summarise(earned, "operator_1430"),
        "replanned_over_one_late_plan": {
            key: against_late[key] for key in ("added", "added_interval_95")
        },
    }
    out = repo / RESULT
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii", newline="\n")
    return out
