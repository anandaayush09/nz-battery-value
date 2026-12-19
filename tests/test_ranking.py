"""Ranking grid points: the lock it goes through, the measures, and resuming."""

import json
import re
import subprocess
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
import pytest

import nz_battery
from nz_battery import holdout, ranking, scoring, timegrid

FIRST, LAST = date(2024, 12, 22), date(2025, 1, 10)  # two short "years"
NODES = ["AAA0331", "AAA2201", "BBB1101"]


def git(repo: Path, *args: str) -> None:
    command = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*command, *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "results").mkdir(parents=True)
    (root / ".gitignore").write_text("data/\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "start")
    return root


def score_question_one(repo: Path) -> None:
    (repo / holdout.FIRST_RESULT).write_text("{}")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "scored")
    git(repo, "tag", holdout.FREEZE_TAG)


def test_the_ranking_waits_for_the_first_question(repo: Path) -> None:
    holdout.check_ranking_access(date(2024, 12, 31), repo)
    with pytest.raises(holdout.HoldoutError):
        holdout.check_ranking_access(date(2025, 1, 1), repo)
    git(repo, "tag", holdout.FREEZE_TAG)
    with pytest.raises(holdout.HoldoutError):
        holdout.check_ranking_access(date(2025, 1, 1), repo)
    (repo / holdout.FIRST_RESULT).write_text("{}")  # written but not committed
    with pytest.raises(holdout.HoldoutError):
        holdout.check_ranking_access(date(2025, 1, 1), repo)
    git(repo, "tag", "-d", holdout.FREEZE_TAG)
    score_question_one(repo)
    holdout.check_ranking_access(date(2025, 1, 1), repo)


def test_only_the_ranking_uses_its_way_in() -> None:
    package = Path(nz_battery.__file__).parent
    users = {
        module.name
        for module in package.glob("*.py")
        if re.search(
            r"read_for_ranking|nodes_with_every_period|check_ranking_access",
            module.read_text(encoding="utf-8"),
        )
    }
    assert users == {"holdout.py", "ranking.py"}


def write_data(data_dir: Path) -> None:
    """Made-up prices and forecasts; a fourth grid point misses one half hour."""
    rng = np.random.default_rng(0)
    for folder in ("prices", "day_ahead"):
        for month_start in (date(2024, 12, 1), date(2025, 1, 1)):
            rows = []
            for day in timegrid.days(FIRST, LAST):
                if (day.year, day.month) != (month_start.year, month_start.month):
                    continue
                n = timegrid.periods_in_day(day)
                for size, node in enumerate([*NODES, "CCC0111"], 1):
                    wave = 100 + 10 * size * np.sin(np.arange(n) / n * 2 * np.pi)
                    price = wave + rng.normal(0, 2, n)
                    for period in range(1, n + 1):
                        if node == "CCC0111" and day == FIRST and period == 1:
                            continue
                        rows.append((node, day, period, float(price[period - 1])))
            out = data_dir / "processed" / folder
            out.mkdir(parents=True, exist_ok=True)
            pl.DataFrame(
                rows, schema=["node", "trade_date", "period", "price"], orient="row"
            ).write_parquet(out / f"{month_start:%Y%m}.parquet")


@pytest.fixture
def short(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(ranking, "FIRST_DAY", FIRST)
    monkeypatch.setattr(ranking, "LAST_DAY", LAST)
    write_data(repo / "data")
    return repo


def test_a_run_ranks_complete_grid_points_and_resumes(
    short: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    score_question_one(short)
    out = ranking.run_ranking(short / "data", workers=1, repo=short)
    first = json.loads(out.read_text())
    assert list(first["revenue"]) == NODES  # CCC0111 has a gap
    assert first["days_counted"] == 20
    assert first["one_per_site"]["grid_points"] == 2
    year = first["all_grid_points"]["ceiling"]["by_year"][0]
    assert year["best"] == "BBB1101"  # the widest daily swing
    assert year["highest"] > year["median"] > year["lowest"] > 0
    ceiling, operator = (first["revenue"]["BBB1101"][m] for m in ranking.METHODS)
    assert all(c >= o for c, o in zip(ceiling, operator, strict=True))

    def no_more_work(*args: object) -> None:
        raise AssertionError("a saved grid point was computed again")

    monkeypatch.setattr(ranking, "read_for_ranking", no_more_work)
    ranking.run_ranking(short / "data", workers=1, repo=short)
    assert json.loads(out.read_text()) == first


def test_a_run_is_refused_before_question_one_or_with_changes(short: Path) -> None:
    with pytest.raises(holdout.HoldoutError):
        ranking.run_ranking(short / "data", workers=1, repo=short)
    score_question_one(short)
    (short / "stray.txt").write_text("x")
    with pytest.raises(scoring.RunRefused):
        ranking.run_ranking(short / "data", workers=1, repo=short)


def test_persistence_and_regret_on_known_numbers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ranking, "years", lambda: [2019, 2020, 2021])
    nodes = [f"N{i:02d}" for i in range(20)]
    rising = np.arange(1.0, 21.0)
    table = np.column_stack([rising, rising, rising[::-1]])
    same, turned = ranking.persistence(nodes, table)
    assert (same["top_tenth_size"], same["top_tenth_kept"]) == (2, 1.0)
    assert same["rank_correlation"] == pytest.approx(1.0)
    assert (same["picked"], same["regret_share"]) == ("N19", 0.0)
    assert turned["top_tenth_kept"] == 0.0
    assert turned["rank_correlation"] == pytest.approx(-1.0)
    assert turned["best"] == "N00"
    assert turned["regret_share"] == pytest.approx(19 / 20)
    assert turned["median_shortfall_share"] == pytest.approx(9.5 / 20)


def test_one_grid_point_per_site_is_the_highest_voltage() -> None:
    nodes = ["OTA2202", "OTA0221", "OTA2201", "ABY0111"]
    assert ranking.one_per_site(nodes) == ["ABY0111", "OTA2201"]


def test_a_grid_point_with_few_forecasts_is_left_out_not_the_days() -> None:
    all_days = np.arange(738000, 738100)
    daily = {
        "full": {"day": all_days},
        "one_short": {"day": all_days[1:]},
        "mostly_missing": {"day": all_days[:50]},
    }
    ranked, counted, left_out = ranking.common_days(daily)
    assert (ranked, left_out) == (["full", "one_short"], ["mostly_missing"])
    assert counted == all_days[1:].tolist()
