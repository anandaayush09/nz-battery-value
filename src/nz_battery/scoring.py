"""The one scored run on the held-out days, and a rehearsal of it on development days.

The held-out run reads prices from 2025 once. It refuses if it has already run,
if anything is uncommitted, or if any held-out day is incomplete. A rehearsal
takes the same path on a development year and never opens a held-out day.
"""

import hashlib
import json
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from nz_battery.backtest import CASES, load, run
from nz_battery.baselines import METHODS, Days, forecasts
from nz_battery.holdout import HOLDOUT_START
from nz_battery.models import Spec, walk_forward
from nz_battery.study import BENCHMARKS, TRAIN_FROM, compare, errors, money, pay
from nz_battery.timegrid import days

HELD_OUT = (HOLDOUT_START, date(2026, 11, 30))
REHEARSAL = (date(2024, 1, 1), date(2024, 12, 31))
DEVELOPMENT_RESULT = Path("results") / "models_development.json"
RESULT = Path("results") / "holdout.json"

# What I will say, by (beats the operator, beats the corrected operator).
OUTCOMES = {
    (True, True): "the model adds value beyond the published forecast and a "
    "simple correction of it",
    (True, False): "I could not show that it does better than a simple correction",
    (False, True): "I could not show that it does better than the published forecast",
    (False, False): "I could not show that my models add value",
}


class RunRefused(RuntimeError):
    """Raised before anything is scored or written."""


def read_choice(path: Path, node: str) -> tuple[dict[str, Spec], str]:
    """The models and the final one, as chosen on the development years."""
    saved = json.loads(path.read_text(encoding="ascii"))
    if saved["node"] != node:
        raise RunRefused(f"the models were chosen at {saved['node']}, not {node}")
    chosen = {name: Spec(**spec) for name, spec in saved["chosen"].items()}
    return chosen, saved["final_model"]


def verdict(against: dict[str, dict[str, Any]]) -> str:
    """The plan's success rule: both 7-day block intervals above zero."""
    beats = [against[m]["interval_95"]["block_7"][0] > 0 for m in BENCHMARKS]
    return OUTCOMES[beats[0], beats[1]]


def score(
    actual: Days,
    operator: Days,
    first: date,
    last: date,
    chosen: dict[str, Spec],
    final: str,
) -> dict[str, object]:
    """Every method on every battery case, scored over first to last."""
    scored = [d for d in days(first, last) if d in operator]
    made_at: dict[int, dict[str, dict[date, np.ndarray]]] = {}
    cases: dict[str, dict[str, dict[str, float]]] = {}
    daily: dict[str, np.ndarray] = {}
    for case, (battery, lag) in CASES.items():
        table = run(actual, operator, first, last, battery, lag)
        earned = {
            m: table.filter(table["method"] == m).sort("day")["revenue"].to_numpy()
            for m in METHODS
        }
        if lag not in made_at:
            made_at[lag] = {
                name: walk_forward(
                    actual, operator, TRAIN_FROM, first, last, spec, lag=lag
                )
                for name, spec in chosen.items()
            }
        for name, made in made_at[lag].items():
            if sorted(made) != scored:
                raise ValueError(f"{name} did not forecast exactly the scored days")
            earned[name] = pay(made, actual, scored, battery)
        cases[case] = {
            m: money(values, battery, earned["ceiling"]) for m, values in earned.items()
        }
        if case == "main":
            daily = earned
        print(f"{case} done", flush=True)

    by_method: dict[str, dict[date, np.ndarray]] = {m: {} for m in METHODS[1:]}
    for day in scored:
        for method, forecast in forecasts(day, actual, operator).items():
            by_method[method][day] = forecast
    by_method |= made_at[2]

    against: dict[str, dict[str, Any]] = {
        m: compare(daily[final] - values)
        for m, values in daily.items()
        if m not in ("ceiling", final)
    }
    for row in against.values():
        del row["interval_95_for_held_out_length"]  # only useful beforehand
    return {
        "first": first.isoformat(),
        "last": last.isoformat(),
        "days": len(scored),
        "final_model": final,
        "cases": cases,
        "errors": {m: errors(made, actual, scored) for m, made in by_method.items()},
        "final_model_against": against,
        "verdict": verdict(against),
        "daily": {"day": [d.isoformat() for d in scored]}
        | {m: values.round(4).tolist() for m, values in daily.items()},
    }


def checksums(data_dir: Path, last: date) -> dict[str, str]:
    """SHA-256 of every prepared data file the run can read."""
    out = {}
    for folder in ("prices", "day_ahead"):
        for path in sorted((data_dir / "processed" / folder).glob("*.parquet")):
            if path.stem <= f"{last:%Y%m}":
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                out[f"{folder}/{path.name}"] = digest
    return out


def git(repo: Path, *args: str) -> str:
    command = ["git", "-C", str(repo), *args]
    done = subprocess.run(command, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def run_holdout(data_dir: Path, node: str, repo: Path = Path(".")) -> Path:
    """Score the held-out days once and write the result."""
    out = repo / RESULT
    if out.exists() or git(repo, "log", "--all", "--format=%h", "--", str(RESULT)):
        raise RunRefused("the held-out days have already been scored")
    changes = git(repo, "status", "--porcelain")
    if changes:
        raise RunRefused(f"commit or remove these changes first:\n{changes}")
    commit = git(repo, "rev-parse", "HEAD")
    chosen, final = read_choice(repo / DEVELOPMENT_RESULT, node)
    first, last = HELD_OUT
    actual, operator = load(data_dir, TRAIN_FROM, last, node, repo=repo, scoring=True)
    missing = [d for d in days(first, last) if d not in actual or d not in operator]
    if missing:
        raise RunRefused(
            f"{len(missing)} held-out days are incomplete, the first {missing[0]}"
        )
    result = {
        "node": node,
        "commit": commit,
        "chosen": json.loads((repo / DEVELOPMENT_RESULT).read_text())["chosen"],
        **score(actual, operator, first, last, chosen, final),
        "data": checksums(data_dir, last),
    }
    with out.open("x", encoding="ascii", newline="\n") as handle:
        handle.write(json.dumps(result, indent=1) + "\n")
    return out


def rehearse(data_dir: Path, node: str, repo: Path = Path(".")) -> Path:
    """The same path on a development year. Held-out days stay locked."""
    chosen, final = read_choice(repo / DEVELOPMENT_RESULT, node)
    first, last = REHEARSAL
    actual, operator = load(data_dir, TRAIN_FROM, last, node, repo=repo, scoring=False)
    result = score(actual, operator, first, last, chosen, final)
    out = data_dir / "rehearsal_holdout.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return out
