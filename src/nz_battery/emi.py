"""Download Electricity Authority (EMI) open data, CC BY 4.0, into a local cache."""

import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import httpx

BASE_URL = "https://emidatasets.blob.core.windows.net/publicdata"
USER_AGENT = "nz-battery-value-research/0.1"
PRICE_ROOT = "Datasets/Wholesale/DispatchAndPricing/FinalEnergyPrices/"
PRICE_PREFIX = PRICE_ROOT + "ByMonth/"
FORECAST_PREFIX = "Datasets/Wholesale/ForecastPrices/PRSL/{year}/"

PRICE_NAME = re.compile(r"(\d{6})_FinalEnergyPrices(_incomplete)?\.csv")
DAILY_NAME = re.compile(r"(\d{8})_FinalEnergyPrices\.csv")
FORECAST_NAME = re.compile(r"PRSL(\d{8})\.zip")


@dataclass(frozen=True)
class Blob:
    path: str
    size: int

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]


def parse_listing(xml: bytes) -> tuple[list[Blob], str]:
    """Return the blobs on one listing page and the marker of the next page."""
    root = ET.fromstring(xml)
    blobs = [
        Blob(b.findtext("Name", ""), int(b.findtext("Properties/Content-Length", "0")))
        for b in root.iter("Blob")
    ]
    return blobs, root.findtext("NextMarker", "") or ""


def list_blobs(client: httpx.Client, prefix: str) -> list[Blob]:
    found: list[Blob] = []
    marker = ""
    while True:
        params = {"restype": "container", "comp": "list", "prefix": prefix}
        if marker:
            params["marker"] = marker
        reply = client.get(BASE_URL, params=params)
        reply.raise_for_status()
        blobs, marker = parse_listing(reply.content)
        found += blobs
        if not marker:
            return found


def price_blobs(blobs: Iterable[Blob], first: date, last: date) -> list[Blob]:
    """One monthly price file per month in range, the complete one if both exist."""
    low, high = f"{first:%Y%m}", f"{last:%Y%m}"
    months: dict[str, Blob] = {}
    for blob in blobs:
        match = PRICE_NAME.fullmatch(blob.name)
        if (
            match
            and low <= match[1] <= high
            and (match[1] not in months or not match[2])
        ):
            months[match[1]] = blob
    return [months[month] for month in sorted(months)]


def unfinished_months(blobs: Iterable[Blob]) -> list[str]:
    """Months published only as "_incomplete", which need their daily files too."""
    return [
        match[1]
        for blob in blobs
        if (match := PRICE_NAME.fullmatch(blob.name)) and match[2]
    ]


def forecast_blobs(blobs: Iterable[Blob], first: date, last: date) -> list[Blob]:
    """Daily forecast zips whose day lies between first and last."""
    kept = []
    for blob in blobs:
        match = FORECAST_NAME.fullmatch(blob.name)
        if match and first <= datetime.strptime(match[1], "%Y%m%d").date() <= last:
            kept.append(blob)
    return kept


def fetch(client: httpx.Client, blob: Blob, folder: Path, tries: int = 4) -> bool:
    """Download one blob unless a copy of the right size exists.

    Returns True if it was downloaded.
    """
    target = folder / blob.name
    if target.exists() and target.stat().st_size == blob.size:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    for attempt in range(1, tries + 1):
        try:
            with client.stream("GET", f"{BASE_URL}/{blob.path}") as reply:
                reply.raise_for_status()
                with part.open("wb") as handle:
                    for chunk in reply.iter_bytes():
                        handle.write(chunk)
            if part.stat().st_size != blob.size:
                raise OSError(f"{blob.name}: size differs from the listing")
            part.replace(target)
            return True
        except (httpx.HTTPError, OSError):
            if attempt == tries:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def download(data_dir: Path, first: date, last: date, workers: int = 4) -> None:
    """Fetch the price months and daily forecast zips that cover first to last."""
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, timeout=60.0) as client:
        folder = data_dir / "raw" / "prices"
        monthly = price_blobs(list_blobs(client, PRICE_PREFIX), first, last)
        jobs = [(blob, folder) for blob in monthly]
        for month in unfinished_months(monthly):
            daily = list_blobs(client, PRICE_ROOT + month)
            jobs += [(b, folder) for b in daily if DAILY_NAME.fullmatch(b.name)]
        for year in range(first.year, last.year + 1):
            listed = list_blobs(client, FORECAST_PREFIX.format(year=year))
            folder = data_dir / "raw" / "prsl" / str(year)
            jobs += [(blob, folder) for blob in forecast_blobs(listed, first, last)]
        _fetch_all(client, jobs, workers)


def download_history(data_dir: Path, first: date, last: date, workers: int = 4) -> None:
    """Fetch only the price files of earlier years, into a folder of their own."""
    folder = data_dir / "raw" / "history"
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60.0) as client:
        monthly = price_blobs(list_blobs(client, PRICE_PREFIX), first, last)
        _fetch_all(client, [(blob, folder) for blob in monthly], workers)


def _fetch_all(
    client: httpx.Client, jobs: list[tuple[Blob, Path]], workers: int
) -> None:
    total = sum(blob.size for blob, _ in jobs)
    print(f"{len(jobs)} files, {total / 1e9:.2f} GB listed", flush=True)
    started = time.monotonic()
    with ThreadPoolExecutor(workers) as pool:
        results = pool.map(lambda job: fetch(client, *job), jobs)
        fetched = 0
        for number, was_new in enumerate(results, start=1):
            fetched += was_new
            if number % 250 == 0 or number == len(jobs):
                spent = time.monotonic() - started
                print(f"{number}/{len(jobs)} after {spent:.0f} s", flush=True)
    print(f"downloaded {fetched}, already present {len(jobs) - fetched}")
