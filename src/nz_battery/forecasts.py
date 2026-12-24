"""Pick the operator forecast that was available when tomorrow had to be planned."""

import gzip
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

import polars as pl

from nz_battery.holdout import read_node
from nz_battery.timegrid import days, periods_in_day

# The plan for day D is fixed at 15:00 on D-1. A run counts only if it is stamped
# by 14:30, which leaves half an hour for publication.
CUTOFF = time(14, 30)
# An earlier view of the same day, to see what has changed. Runs look about 36 hours
# ahead, so the run of about 10:10 is the earliest that reaches the evening peak (it
# stops at 22:00).
MORNING = time(10, 30)
COLUMNS = ["node", "trade_date", "period", "price", "run_time", "price_type"]
# A few daily zips (7 to 9 August 2020) hold gzipped runs.
RUN_NAME = re.compile(r"PRSL\d{8}(\d{6})\.csv(\.gz)?")
MAX_RUN_BYTES = 20_000_000


def parse_run(raw: bytes) -> pl.DataFrame:
    """Parse one forecast run file, which has no header row."""
    frame = pl.read_csv(raw, has_header=False, infer_schema=False)
    if frame.width < len(COLUMNS):
        raise ValueError(f"expected {len(COLUMNS)} columns, found {frame.width}")
    frame = frame.select(frame.columns[: len(COLUMNS)])
    frame.columns = COLUMNS
    return frame.with_columns(
        pl.col("trade_date").str.to_date("%d/%m/%Y"),
        pl.col("period").cast(pl.Int16),
        pl.col("price").str.strip_chars().cast(pl.Float64),
        pl.col("run_time").str.to_datetime("%d/%m/%Y %H:%M:%S"),
    )


def run_times(archive: zipfile.ZipFile) -> list[tuple[time, str]]:
    """Run time and member name of every run file, newest first."""
    found = []
    for member in archive.namelist():
        if match := RUN_NAME.fullmatch(member):
            found.append((datetime.strptime(match[1], "%H%M%S").time(), member))
    return sorted(found, reverse=True)


def read_member(archive: zipfile.ZipFile, member: str) -> bytes:
    """One run file as CSV bytes, with a cap on its unpacked size."""
    with archive.open(member) as handle:
        source = gzip.GzipFile(fileobj=handle) if member.endswith(".gz") else handle
        data = source.read(MAX_RUN_BYTES + 1)
    if len(data) > MAX_RUN_BYTES:
        raise ValueError(f"{member} is unexpectedly large")
    return data


def latest_run(archive: zipfile.ZipFile, cutoff: datetime) -> pl.DataFrame | None:
    """The newest run in a daily zip with every row stamped at or before cutoff."""
    for stamp, member in run_times(archive):
        if stamp > cutoff.time():
            continue
        frame = parse_run(read_member(archive, member))
        newest = frame["run_time"].max()
        if isinstance(newest, datetime) and newest <= cutoff:
            return frame
    return None


def zip_path(data_dir: Path, run_day: date) -> Path:
    return data_dir / "raw" / "prsl" / str(run_day.year) / f"PRSL{run_day:%Y%m%d}.zip"


@dataclass(frozen=True)
class DayRecord:
    day: str
    status: str  # "ok", "no_file", "no_run_before_cutoff", "day_not_covered"
    run_time: str | None
    expected_periods: int
    nodes: int
    complete_nodes: int


def day_ahead(
    data_dir: Path, day: date, cutoff: time = CUTOFF
) -> tuple[pl.DataFrame | None, DayRecord]:
    """The forecast for one delivery day as it stood at decision time."""
    run_day = day - timedelta(days=1)
    expected = periods_in_day(day)

    def failed(status: str) -> tuple[None, DayRecord]:
        return None, DayRecord(day.isoformat(), status, None, expected, 0, 0)

    path = zip_path(data_dir, run_day)
    if not path.exists():
        return failed("no_file")
    with zipfile.ZipFile(path) as archive:
        frame = latest_run(archive, datetime.combine(run_day, cutoff))
    if frame is None:
        return failed("no_run_before_cutoff")
    target = frame.filter(pl.col("trade_date") == day)
    if target.is_empty():
        return failed("day_not_covered")
    per_node = target.group_by("node").agg(
        pl.col("period").n_unique().alias("n"), pl.col("period").max().alias("last")
    )
    complete = per_node.filter(pl.col("n") == expected, pl.col("last") == expected)
    newest = target["run_time"].max()
    record = DayRecord(
        day.isoformat(),
        "ok",
        newest.isoformat() if isinstance(newest, datetime) else None,
        expected,
        per_node.height,
        complete.height,
    )
    keep = target.select("node", "trade_date", "period", "price", "run_time")
    return keep, record


def build_day_ahead(
    data_dir: Path,
    first: date,
    last: date,
    *,
    cutoff: time = CUTOFF,
    folder: str = "day_ahead",
    node: str | None = None,
) -> list[DayRecord]:
    """Store the decision-time forecast of every day, one Parquet file a month.

    node: keep only this grid point (by default all of them).
    """
    out = data_dir / "processed" / folder
    out.mkdir(parents=True, exist_ok=True)
    records: list[DayRecord] = []
    month: list[pl.DataFrame] = []
    for day in days(first, last):
        frame, record = day_ahead(data_dir, day, cutoff)
        records.append(record)
        if frame is not None and node is not None:
            frame = frame.filter(pl.col("node") == node)
        if frame is not None:
            month.append(frame)
        if month and (day == last or (day + timedelta(days=1)).day == 1):
            pl.concat(month).write_parquet(out / f"{day:%Y%m}.parquet")
            month = []
            print(f"forecasts built to {day}", flush=True)
    return records


def load_day_ahead(
    data_dir: Path,
    first: date,
    last: date,
    node: str,
    repo: Path = Path("."),
    *,
    scoring: bool = False,
) -> pl.DataFrame:
    """Day-ahead forecasts of one node, behind the same lock as the prices."""
    folder = data_dir / "processed" / "day_ahead"
    return read_node(folder, first, last, node, repo, scoring=scoring)


def clock_change_run_hours(
    data_dir: Path, change_days: Iterable[date]
) -> dict[str, list[str]]:
    """Run times filed on clock-change days, used to test the stamps' time zone."""
    found = {}
    for day in change_days:
        path = zip_path(data_dir, day)
        if path.exists():
            with zipfile.ZipFile(path) as archive:
                found[day.isoformat()] = sorted(
                    stamp.isoformat() for stamp, _ in run_times(archive)
                )
    return found
