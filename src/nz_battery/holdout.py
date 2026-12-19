"""Keep held-out days closed, except to the one scoring run of a frozen plan."""

import subprocess
from datetime import date
from pathlib import Path

import polars as pl

HOLDOUT_START = date(2025, 1, 1)
FREEZE_TAG = "evaluation-frozen"
FIRST_RESULT = "results/holdout.json"  # the held-out result of question 1


class HoldoutError(RuntimeError):
    """Raised when held-out data is requested outside the scoring run."""


def plan_is_frozen(repo: Path) -> bool:
    listed = subprocess.run(
        ["git", "-C", str(repo), "tag", "--list", FREEZE_TAG],
        capture_output=True,
        text=True,
        check=True,
    )
    return listed.stdout.strip() == FREEZE_TAG


def check_access(last_day: date, *, frozen: bool, scoring: bool) -> None:
    if last_day >= HOLDOUT_START and not (frozen and scoring):
        raise HoldoutError(
            f"days from {HOLDOUT_START} are held out: only the scoring run may read "
            f"them, and only once the tag {FREEZE_TAG} exists"
        )


def read_node(
    folder: Path, first: date, last: date, node: str, repo: Path, *, scoring: bool
) -> pl.DataFrame:
    """One node's rows. Analysis code reads processed data only through this."""
    check_access(last, frozen=plan_is_frozen(repo), scoring=scoring)
    return (
        pl.scan_parquet(folder / "*.parquet")
        .filter(pl.col("node") == node, pl.col("trade_date").is_between(first, last))
        .sort("trade_date", "period")
        .collect()
    )


# The second way in, for ranking grid points (see "Changes after freezing" in the
# evaluation plan). Only ranking.py may use what follows.


def first_question_is_scored(repo: Path) -> bool:
    found = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"HEAD:{FIRST_RESULT}"],
        capture_output=True,
    )
    return found.returncode == 0


def check_ranking_access(last_day: date, repo: Path) -> None:
    if last_day < HOLDOUT_START:
        return
    if not (plan_is_frozen(repo) and first_question_is_scored(repo)):
        raise HoldoutError(
            f"days from {HOLDOUT_START} open for the ranking only once the tag "
            f"{FREEZE_TAG} exists and {FIRST_RESULT} is committed"
        )


def read_for_ranking(
    folder: Path, first: date, last: date, node: str, repo: Path
) -> pl.DataFrame:
    """One node's rows, for the ranking of grid points."""
    check_ranking_access(last, repo)
    return (
        pl.scan_parquet(folder / "*.parquet")
        .filter(pl.col("node") == node, pl.col("trade_date").is_between(first, last))
        .sort("trade_date", "period")
        .collect()
    )


def nodes_with_every_period(
    folder: Path, first: date, last: date, periods: int, repo: Path
) -> list[str]:
    """Nodes that have all the half hours of a range. No price is read."""
    check_ranking_access(last, repo)
    found = (
        pl.scan_parquet(folder / "*.parquet")
        .filter(pl.col("trade_date").is_between(first, last))
        .group_by("node")
        .agg(rows=pl.len())
        .filter(pl.col("rows") == periods)
        .collect(engine="streaming")
    )
    return sorted(found["node"].to_list())
