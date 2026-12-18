"""Keep held-out prices closed until the evaluation plan is frozen."""

import subprocess
from datetime import date
from pathlib import Path

HOLDOUT_START = date(2025, 1, 1)
FREEZE_TAG = "evaluation-frozen"


class HoldoutError(RuntimeError):
    """Raised when held-out data is requested too early."""


def plan_is_frozen(repo: Path) -> bool:
    listed = subprocess.run(
        ["git", "-C", str(repo), "tag", "--list", FREEZE_TAG],
        capture_output=True,
        text=True,
        check=True,
    )
    return listed.stdout.strip() == FREEZE_TAG


def check_access(last_day: date, *, frozen: bool) -> None:
    if last_day >= HOLDOUT_START and not frozen:
        raise HoldoutError(
            f"prices from {HOLDOUT_START} are held out until the tag "
            f"{FREEZE_TAG} exists"
        )
