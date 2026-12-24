"""How full the hydro lakes are, against what is usual for the time of year.

From the EMI hydrological modelling dataset (CC BY 4.0). The levels were measured at
the time, but the files are published once a year, so a live forecast could not have
used them this soon. Results that use them are for the development years only.
"""

from datetime import date, timedelta
from pathlib import Path

import httpx
import numpy as np
import polars as pl

from nz_battery.emi import USER_AGENT, fetch, list_blobs
from nz_battery.holdout import check_access
from nz_battery.timegrid import days, periods_in_day

PREFIX = (
    "Datasets/Environment/HydrologicalModellingDataset/"
    "3_StorageAndSpill_20251231/3.1_Storage/"
)
STORAGE = "Active storage (Mm³)"
LAG = 7  # days between the level used and the delivery day
USUAL_FROM = 1994  # the first year in which every lake has a series
WINDOW = 7  # days either side that make up the usual level


def download(data_dir: Path) -> None:
    folder = data_dir / "raw" / "lakes"
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60.0) as client:
        for blob in list_blobs(client, PREFIX):
            fetch(client, blob, folder)


def read_lake(path: Path, last: date) -> dict[date, float]:
    """Stored volume by day up to last. Days without a value are left out."""
    rows = (
        pl.read_csv(path, infer_schema=False)
        .select(
            day=pl.col("Date").str.to_date("%Y-%m-%d"),
            volume=pl.col(STORAGE).cast(pl.Float64, strict=False),
        )
        .filter(pl.col("day") <= last)
        .drop_nulls()
    )
    return dict(zip(rows["day"].to_list(), rows["volume"].to_list(), strict=True))


def total(lakes: list[dict[date, float]], first: date, last: date) -> dict[date, float]:
    """All lakes added up. A lake with no value that day keeps its last one."""
    held: list[float | None] = [None] * len(lakes)
    out = {}
    for day in days(first, last):
        for k, lake in enumerate(lakes):
            held[k] = lake.get(day, held[k])
        if all(value is not None for value in held):
            out[day] = float(sum(value for value in held if value is not None))
    return out


def against_usual(volume: dict[date, float], day: date) -> float | None:
    """Storage LAG days before delivery, minus its usual value in earlier years."""
    seen = day - timedelta(days=LAG)
    usual = []
    for year in range(USUAL_FROM, seen.year):
        # 29 February has no twin in most years; its neighbour stands in.
        middle = date(year, seen.month, min(seen.day, 28))
        near = (middle + timedelta(days=k) for k in range(-WINDOW, WINDOW + 1))
        usual += [volume[d] for d in near if d in volume]
    if seen not in volume or not usual:
        return None
    return volume[seen] - float(np.mean(usual))


def load(data_dir: Path, first: date, last: date) -> dict[str, dict[date, np.ndarray]]:
    """One input, the same all day, for every day it can be worked out."""
    check_access(last, frozen=False, scoring=False)
    files = sorted((data_dir / "raw" / "lakes").glob("*_Storage_*.csv"))
    if not files:
        raise FileNotFoundError("no lake files: run the lakes command first")
    lakes = [read_lake(path, last) for path in files]
    volume = total(lakes, date(USUAL_FROM - 1, 1, 1), last)
    out = {}
    for day in days(first, last):
        level = against_usual(volume, day)
        if level is not None:
            out[day] = np.full(periods_in_day(day), level)
    return {"lake_storage": out}
