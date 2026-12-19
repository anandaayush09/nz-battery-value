"""Battery revenue at every grid point each year, and whether the ranking lasts.

Each day is planned twice, with the actual prices (the ceiling) and with the
operator forecast, and both plans are paid at actual prices. Nothing is fitted.
Each finished grid point and year is saved, so an interrupted run carries on.
"""

import hashlib
import inspect
import json
import math
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from nz_battery import backtest, dispatch, timegrid
from nz_battery.backtest import complete_days
from nz_battery.baselines import Days
from nz_battery.dispatch import Battery, plan, revenue
from nz_battery.holdout import nodes_with_every_period, read_for_ranking
from nz_battery.scoring import RunRefused, checksums, git
from nz_battery.timegrid import days, periods_in_day

FIRST_DAY, LAST_DAY = date(2019, 1, 1), date(2026, 11, 30)
BATTERY = Battery()
METHODS = ("ceiling", "operator")
# A grid point without a forecast on more days than this, among the days some
# other grid point has one, is left out rather than allowed to remove those days.
MAX_MISSING_DAYS = 30
RESULT = Path("results") / "ranking.json"

Daily = dict[str, np.ndarray]  # "day" (ordinals) and one revenue array per method


def years() -> list[int]:
    return list(range(FIRST_DAY.year, LAST_DAY.year + 1))


def span(year: int) -> tuple[date, date]:
    return max(date(year, 1, 1), FIRST_DAY), min(date(year, 12, 31), LAST_DAY)


def cache_folders(data_dir: Path) -> dict[int, Path]:
    """One folder a year, named by everything its figures depend on."""
    code = hashlib.sha256(repr(BATTERY).encode())
    for part in (dispatch, backtest, timegrid, earn):
        code.update(inspect.getsource(part).encode())
    data = checksums(data_dir, LAST_DAY)
    out = {}
    for year in years():
        digest = code.copy()
        digest.update(f"{span(year)}".encode())
        for name, checksum in data.items():
            if name.split("/")[1].startswith(str(year)):
                digest.update(f"{name} {checksum}".encode())
        out[year] = data_dir / "ranking_cache" / f"{year}_{digest.hexdigest()[:16]}"
    return out


def earn(actual: Days, operator: Days, first: date, last: date) -> Daily:
    """Daily revenue of one grid point under each method."""
    scored = [d for d in days(first, last) if d in actual and d in operator]
    out = {"day": np.array([d.toordinal() for d in scored], dtype=np.int64)}
    for method, forecast in zip(METHODS, (actual, operator), strict=True):
        out[method] = np.array(
            [revenue(plan(forecast[d], BATTERY), actual[d], BATTERY) for d in scored]
        )
    return out


def fill_node(data_dir: Path, node: str, folders: dict[int, Path], repo: Path) -> str:
    """Compute and save the years of one grid point that are not saved yet."""
    todo = [y for y, folder in folders.items() if not (folder / f"{node}.npz").exists()]
    if not todo:
        return node
    first, last = span(min(todo))[0], span(max(todo))[1]
    actual, operator = (
        complete_days(
            read_for_ranking(data_dir / "processed" / name, first, last, node, repo)
        )
        for name in ("prices", "day_ahead")
    )
    for year in todo:
        folders[year].mkdir(parents=True, exist_ok=True)
        partial = folders[year] / f"{node}.partial.npz"
        arrays: dict[str, Any] = earn(actual, operator, *span(year))
        np.savez(partial, **arrays)
        # A file under its final name is always complete.
        partial.replace(folders[year] / f"{node}.npz")
    return node


def fill(
    data_dir: Path,
    nodes: Sequence[str],
    folders: dict[int, Path],
    workers: int,
    repo: Path,
) -> None:
    if workers <= 1:
        for count, node in enumerate(nodes, 1):
            fill_node(data_dir, node, folders, repo)
            print(f"{count}/{len(nodes)} {node}", flush=True)
        return
    # The workers start fresh and read these: one thread each, or they fight.
    os.environ["OMP_NUM_THREADS"] = os.environ["POLARS_MAX_THREADS"] = "1"
    with ProcessPoolExecutor(workers) as pool:
        jobs = [pool.submit(fill_node, data_dir, n, folders, repo) for n in nodes]
        for count, job in enumerate(as_completed(jobs), 1):
            print(f"{count}/{len(nodes)} {job.result()}", flush=True)


def read_cache(nodes: Sequence[str], folders: dict[int, Path]) -> dict[str, Daily]:
    out = {}
    for node in nodes:
        parts = []
        for folder in folders.values():
            with np.load(folder / f"{node}.npz") as saved:
                parts.append({key: saved[key] for key in saved.files})
        out[node] = {
            key: np.concatenate([part[key] for part in parts])
            for key in ("day", *METHODS)
        }
    return out


def common_days(daily: dict[str, Daily]) -> tuple[list[str], list[int], list[str]]:
    """Grid points that are ranked, the days counted for all, and those left out."""
    have = {node: set(values["day"].tolist()) for node, values in daily.items()}
    any_node = set().union(*have.values())
    left_out = sorted(
        n for n, found in have.items() if len(any_node - found) > MAX_MISSING_DAYS
    )
    ranked = sorted(set(have) - set(left_out))
    if not ranked:
        raise ValueError("no grid point has enough forecast days to be ranked")
    counted = sorted(set.intersection(*(have[n] for n in ranked)))
    return ranked, counted, left_out


def yearly(daily: dict[str, Daily], ranked: list[str], counted: list[int]) -> Daily:
    """Revenue per MW per year: a grid points by years table for each method."""
    year_of = np.array([date.fromordinal(d).year for d in counted])
    out = {m: np.empty((len(ranked), len(years()))) for m in METHODS}
    for row, node in enumerate(ranked):
        keep = np.isin(daily[node]["day"], counted)
        for method in METHODS:
            values = daily[node][method][keep]
            for column, year in enumerate(years()):
                mean = values[year_of == year].mean()
                out[method][row, column] = mean * 365 / BATTERY.power_mw
    return out


def one_per_site(nodes: Sequence[str]) -> list[str]:
    """One grid point for each site: highest voltage, then lowest code.

    A code is three letters for the site, three digits for the voltage in kV and
    one more digit.
    """
    sites: dict[str, list[str]] = {}
    for node in sorted(nodes):
        sites.setdefault(node[:3], []).append(node)
    return [max(group, key=lambda n: n[3:6]) for group in sites.values()]


def persistence(nodes: Sequence[str], table: np.ndarray) -> list[dict[str, Any]]:
    """For each pair of neighbouring years, how far last year's ranking holds.

    table: grid points by years. Equal revenues go in the order of nodes.
    """
    size = math.ceil(len(nodes) / 10)
    out = []
    for column, year in enumerate(years()[1:], 1):
        before, after = table[:, column - 1], table[:, column]
        top_before, top_after = (
            set(np.argsort(-values, kind="stable")[:size].tolist())
            for values in (before, after)
        )
        picked, best = int(np.argmax(before)), float(after.max())
        out.append(
            {
                "year": year,
                "top_tenth_size": size,
                "top_tenth_kept": len(top_before & top_after) / size,
                "rank_correlation": float(spearmanr(before, after).statistic),
                "picked": nodes[picked],
                "best": nodes[int(np.argmax(after))],
                "regret_share": (best - float(after[picked])) / best,
                "median_shortfall_share": (best - float(np.median(after))) / best,
            }
        )
    return out


def describe(nodes: list[str], tables: Daily) -> dict[str, Any]:
    out: dict[str, Any] = {"grid_points": len(nodes)}
    for method, table in tables.items():
        out[method] = {
            "by_year": [
                {
                    "year": year,
                    "best": nodes[int(np.argmax(table[:, column]))],
                    "highest": float(table[:, column].max()),
                    "median": float(np.median(table[:, column])),
                    "lowest": float(table[:, column].min()),
                }
                for column, year in enumerate(years())
            ],
            "persistence": persistence(nodes, table),
        }
    return out


def summarise(daily: dict[str, Daily]) -> dict[str, Any]:
    ranked, counted, left_out = common_days(daily)
    tables = yearly(daily, ranked, counted)
    sites = one_per_site(ranked)
    rows = [ranked.index(node) for node in sites]
    every_day = {d.toordinal() for d in days(FIRST_DAY, LAST_DAY)}
    return {
        "days_counted": len(counted),
        "days_not_counted": [
            date.fromordinal(d).isoformat() for d in sorted(every_day - set(counted))
        ],
        "left_out": left_out,
        "all_grid_points": describe(ranked, tables),
        "one_per_site": describe(sites, {m: t[rows] for m, t in tables.items()}),
        "revenue": {
            node: {m: tables[m][row].round(1).tolist() for m in METHODS}
            for row, node in enumerate(ranked)
        },
    }


def run_ranking(data_dir: Path, workers: int = 3, repo: Path = Path(".")) -> Path:
    """Rank every grid point with complete prices and write the result."""
    changes = git(repo, "status", "--porcelain", "--", ".", f":!{RESULT.as_posix()}")
    if changes:
        raise RunRefused(f"commit or remove these changes first:\n{changes}")
    commit = git(repo, "rev-parse", "HEAD")
    periods = sum(periods_in_day(d) for d in days(FIRST_DAY, LAST_DAY))
    nodes = nodes_with_every_period(
        data_dir / "processed" / "prices", FIRST_DAY, LAST_DAY, periods, repo
    )
    print(f"{len(nodes)} grid points have every half hour", flush=True)
    folders = cache_folders(data_dir)
    fill(data_dir, nodes, folders, workers, repo)
    result = {
        "commit": commit,
        "first": FIRST_DAY.isoformat(),
        "last": LAST_DAY.isoformat(),
        "units": "NZD per MW per year, 1 MW / 2 MWh; shares are of the year's best",
        **summarise(read_cache(nodes, folders)),
        "data": checksums(data_dir, LAST_DAY),
    }
    out = repo / RESULT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii", newline="\n")
    return out
