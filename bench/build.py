"""Turn the whole forecast archive into one Parquet file a month.

    uv run python bench/build.py

Every run of every day is kept. Stops at the end of 2024, before the held-out
days.
"""

import zipfile
from datetime import date, timedelta
from pathlib import Path

import polars as pl

from nz_battery import forecasts, holdout
from nz_battery.timegrid import days

FIRST, LAST = date(2019, 1, 1), date(2024, 12, 31)
KEEP = ["node", "trade_date", "period", "price", "run_time"]


def months() -> list[tuple[date, date]]:
    out, start = [], FIRST
    while start <= LAST:
        after = (start + timedelta(days=32)).replace(day=1)
        out.append((start, after - timedelta(days=1)))
        start = after
    return out


def month_of_forecasts(data: Path, first: date, last: date) -> pl.DataFrame:
    frames = []
    # A run also covers the day after it was made, so start two days early.
    for run_day in days(first - timedelta(days=2), last):
        path = forecasts.zip_path(data, run_day)
        if not path.exists():
            continue
        with zipfile.ZipFile(path) as archive:
            for _, member in forecasts.run_times(archive):
                frame = forecasts.parse_run(forecasts.read_member(archive, member))
                wanted = pl.col("trade_date").is_between(first, last)
                frames.append(frame.filter(wanted).select(KEEP))
    return pl.concat(frames)


def main(data: Path = Path("data")) -> None:
    holdout.check_access(LAST, frozen=False, scoring=False)
    out = data / "bench"
    for name in ("forecasts", "prices"):
        (out / name).mkdir(parents=True, exist_ok=True)
    prices = pl.scan_parquet(data / "processed" / "prices" / "*.parquet")
    for first, last in months():
        name = f"{first:%Y%m}.parquet"
        target = out / "forecasts" / name
        if not target.exists():
            partial = target.with_suffix(".partial")
            month_of_forecasts(data, first, last).write_parquet(partial)
            partial.replace(target)  # a file under its final name is complete
        prices.filter(pl.col("trade_date").is_between(first, last)).select(
            KEEP[:4]
        ).collect().write_parquet(out / "prices" / name)
        print(name, flush=True)


if __name__ == "__main__":
    main()
