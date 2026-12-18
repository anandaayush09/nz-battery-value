"""The one scored run: it refuses when it should, and reports what the plan asks."""

import json
import subprocess
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from nz_battery import backtest, evaluate, models, scoring, timegrid

Prices = dict[date, np.ndarray]
TRAIN = date(2024, 1, 1)
HELD = (date(2024, 4, 1), date(2024, 5, 10))  # longer than any block
NODE = "TEST"
CHOSEN = {
    "ridge_with_operator": models.Spec("ridge", True, "none", 1),
    "ridge_without_operator": models.Spec("ridge", False, "asinh", 10),
}


def made_up() -> tuple[Prices, Prices]:
    rng = np.random.default_rng(0)
    actual, operator = {}, {}
    for day in timegrid.days(TRAIN, HELD[1]):
        n = timegrid.periods_in_day(day)
        wave = 100 + 40 * np.sin(np.arange(n) / n * 2 * np.pi)
        actual[day] = wave + rng.normal(0, 15, n)
        operator[day] = actual[day] + rng.normal(0, 10, n)
    return actual, operator


def git(repo: Path, *args: str) -> None:
    command = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*command, *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A small committed repository with development results and made-up data."""
    root = tmp_path / "repo"
    (root / "results").mkdir(parents=True)
    development = {
        "node": NODE,
        "final_model": "ridge_with_operator",
        "chosen": {name: asdict(spec) for name, spec in CHOSEN.items()},
    }
    (root / scoring.DEVELOPMENT_RESULT).write_text(json.dumps(development))
    (root / ".gitignore").write_text("data/\n")
    for folder in ("prices", "day_ahead"):
        (root / "data" / "processed" / folder).mkdir(parents=True)
        (root / "data" / "processed" / folder / "202404.parquet").write_bytes(b"x")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "start")
    monkeypatch.setattr(scoring, "TRAIN_FROM", TRAIN)
    monkeypatch.setattr(scoring, "HELD_OUT", HELD)
    monkeypatch.setattr(scoring, "REHEARSAL", HELD)
    return root


def use_data(
    monkeypatch: pytest.MonkeyPatch, data: tuple[Prices, Prices]
) -> list[bool]:
    """Stand in for the loader and note whether it was asked to open the holdout."""
    asked: list[bool] = []

    def load(
        *args: object, scoring: bool = False, **kwargs: object
    ) -> tuple[Prices, Prices]:
        asked.append(scoring)
        return data

    monkeypatch.setattr(scoring, "load", load)
    return asked


def run(repo: Path) -> Path:
    return scoring.run_holdout(repo / "data", NODE, repo)


def test_the_run_reports_what_the_plan_asks(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = use_data(monkeypatch, made_up())
    result = json.loads(run(repo).read_text())
    assert asked == [True]
    assert result["days"] == 40 and len(result["commit"]) == 40
    assert set(result["data"]) == {"prices/202404.parquet", "day_ahead/202404.parquet"}
    main = result["cases"]["main"]
    assert set(main) == {
        "ceiling", "last_week", "typical_day", "operator", "corrected_operator",
        "ridge_with_operator", "ridge_without_operator",
    }  # fmt: skip
    assert all(row["capture"] <= 1 + 1e-9 for row in main.values())
    assert set(result["cases"]) == set(backtest.CASES)
    against = result["final_model_against"]
    assert "ceiling" not in against and "ridge_with_operator" not in against
    gain = main["ridge_with_operator"]["per_mw_year"] - main["operator"]["per_mw_year"]
    assert against["operator"]["added_per_mw_year"] == pytest.approx(gain)
    daily = result["daily"]
    assert len(daily["day"]) == len(daily["operator"]) == 40
    assert result["verdict"] in scoring.OUTCOMES.values()


def test_a_second_run_is_refused_even_after_the_result_is_deleted(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = use_data(monkeypatch, made_up())
    out = run(repo)
    with pytest.raises(scoring.RunRefused, match="already"):
        run(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "result")
    git(repo, "rm", "-q", "results/holdout.json")
    git(repo, "commit", "-qm", "gone")
    assert not out.exists()
    with pytest.raises(scoring.RunRefused, match="already"):
        run(repo)
    assert len(asked) == 1


def test_uncommitted_changes_are_refused_before_any_data_is_read(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = use_data(monkeypatch, made_up())
    (repo / "new_code.py").write_text("x = 1\n")
    with pytest.raises(scoring.RunRefused, match="commit"):
        run(repo)
    assert asked == []


def test_a_missing_held_out_day_stops_the_run_and_writes_nothing(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    actual, operator = made_up()
    del operator[HELD[0] + timedelta(days=3)]
    use_data(monkeypatch, (actual, operator))
    with pytest.raises(scoring.RunRefused, match="2024-04-04"):
        run(repo)
    assert not (repo / "results" / "holdout.json").exists()


def test_a_rehearsal_never_opens_the_holdout_or_writes_the_result(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = use_data(monkeypatch, made_up())
    out = scoring.rehearse(repo / "data", NODE, repo)
    assert asked == [False]
    assert out.parent == repo / "data"
    assert not (repo / "results" / "holdout.json").exists()


@pytest.mark.parametrize(
    ("operator_low", "corrected_low", "words"),
    [
        (1, 1, "adds value beyond"),
        (1, -1, "better than a simple correction"),
        (-1, 1, "better than the published forecast"),
        (-1, -1, "my models add value"),
    ],
)
def test_the_verdict_follows_the_plan(
    operator_low: int, corrected_low: int, words: str
) -> None:
    against = {
        "operator": {"interval_95": {"block_7": [operator_low, 9]}},
        "corrected_operator": {"interval_95": {"block_7": [corrected_low, 9]}},
    }
    assert words in scoring.verdict(against)


def test_a_flat_forecast_scores_zero_rank_correlation() -> None:
    actual = np.arange(8.0)
    assert evaluate.day_scores(actual, np.full(8, 5.0))["rank_correlation"] == 0
