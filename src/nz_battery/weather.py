"""Weather forecasts made two days ahead, from the Open-Meteo previous runs archive.

Weather data by Open-Meteo.com (https://open-meteo.com/), CC BY 4.0. The free service
is for non-commercial use only. The model is the JMA global model, which has no solar
radiation.
"""

import json
import time as clock
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np

from nz_battery.emi import USER_AGENT
from nz_battery.forecasts import CUTOFF
from nz_battery.holdout import check_access
from nz_battery.timegrid import NZ, days, periods_in_day

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
MODEL = "jma_gsm"
LEAD_DAYS = 2  # each value was forecast this many days before the hour it is for
FIRST, LAST = date(2018, 10, 1), date(2024, 12, 31)
VARIABLES = ("temperature_2m", "wind_speed_10m", "cloud_cover", "precipitation")
PLACES = {  # name: (latitude, longitude)
    "auckland": (-36.85, 174.76),  # demand
    "christchurch": (-43.53, 172.64),  # demand
    "wellington": (-41.29, 174.78),  # wind farms
    "palmerston_north": (-40.36, 175.61),  # wind farms
    "twizel": (-44.26, 170.10),  # hydro catchment
}
Hourly = dict[datetime, float]


def _file(data_dir: Path, place: str, year: int) -> Path:
    return data_dir / "raw" / "weather" / f"{place}_{year}.json"


def download(data_dir: Path) -> None:
    """One request for each place and year that is not on disk yet."""
    names = ",".join(f"{v}_previous_day{LEAD_DAYS}" for v in VARIABLES)
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, timeout=120.0) as client:
        for place, (latitude, longitude) in PLACES.items():
            for year in range(FIRST.year, LAST.year + 1):
                target = _file(data_dir, place, year)
                if target.exists():
                    continue
                reply = client.get(
                    URL,
                    params={
                        "latitude": latitude,
                        "longitude": longitude,
                        "start_date": max(FIRST, date(year, 1, 1)).isoformat(),
                        "end_date": min(LAST, date(year, 12, 31)).isoformat(),
                        "hourly": names,
                        "models": MODEL,
                        "timezone": "GMT",
                    },
                )
                reply.raise_for_status()
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_suffix(".part")
                part.write_bytes(reply.content)
                part.replace(target)
                print(f"{target.name}: {len(reply.content)} bytes", flush=True)
                clock.sleep(1)


def read_hourly(data_dir: Path, place: str) -> dict[str, Hourly]:
    """Every saved value of one place, by variable and UTC hour. Gaps are left out."""
    out: dict[str, Hourly] = {v: {} for v in VARIABLES}
    for year in range(FIRST.year, LAST.year + 1):
        hourly = json.loads(_file(data_dir, place, year).read_bytes())["hourly"]
        hours = [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in hourly["time"]]
        for variable in VARIABLES:
            values = hourly[f"{variable}_previous_day{LEAD_DAYS}"]
            for hour, value in zip(hours, values, strict=True):
                if value is not None:
                    out[variable][hour] = float(value)
    return out


def hours_of(day: date) -> list[datetime]:
    """The UTC hour in which each trading period of a New Zealand day starts."""
    midnight = datetime.combine(day, datetime.min.time(), NZ).astimezone(UTC)
    starts = (midnight + timedelta(minutes=30 * k) for k in range(periods_in_day(day)))
    return [t.replace(minute=0) for t in starts]


def check_issued(valid: datetime, day: date, lead_days: int = LEAD_DAYS) -> None:
    """Refuse a value that did not exist when the plan for the day was made."""
    decided = datetime.combine(day - timedelta(days=1), CUTOFF, NZ)
    if valid - timedelta(days=lead_days) > decided:
        raise ValueError(f"the forecast for {valid} was not issued in time for {day}")


def day_inputs(
    series: dict[str, dict[str, Hourly]], day: date
) -> dict[str, np.ndarray] | None:
    """The weather inputs of one delivery day, or None if a value is missing."""
    hours = hours_of(day)
    check_issued(hours[-1], day)  # the latest hour is the last to be forecast
    n, once = len(hours), sorted(set(hours))
    try:

        def along(place: str, variable: str) -> np.ndarray:
            return np.array([series[place][variable][h] for h in hours])

        cloud = np.mean([along(place, "cloud_cover") for place in PLACES])
        rain = sum(series["twizel"]["precipitation"][h] for h in once)
        return {
            "temperature_auckland": along("auckland", "temperature_2m"),
            "temperature_christchurch": along("christchurch", "temperature_2m"),
            "wind_wellington": along("wellington", "wind_speed_10m"),
            "wind_palmerston": along("palmerston_north", "wind_speed_10m"),
            "cloud_day_mean": np.full(n, cloud),
            "rain_twizel": np.full(n, rain),
        }
    except KeyError:
        return None


def load(data_dir: Path, first: date, last: date) -> dict[str, dict[date, np.ndarray]]:
    """The weather inputs of every day that has all of them."""
    check_access(last, frozen=False, scoring=False)
    series = {place: read_hourly(data_dir, place) for place in PLACES}
    out: dict[str, dict[date, np.ndarray]] = {}
    for day in days(first, last):
        made = day_inputs(series, day)
        for name, values in (made or {}).items():
            out.setdefault(name, {})[day] = values
    return out
