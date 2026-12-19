import gzip
import io
import re
import zipfile
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pytest
from pandera.errors import SchemaError

import nz_battery
from nz_battery import audit, emi, forecasts, holdout, prices, timegrid

HEADER = "TradingDate,TradingPeriod,PointOfConnection,DollarsPerMegawattHour\n"


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2024, 4, 7), 50),  # clocks go back
        (date(2024, 9, 29), 46),  # clocks go forward
        (date(2024, 6, 1), 48),
    ],
)
def test_periods_follow_the_clock(day: date, expected: int) -> None:
    assert timegrid.periods_in_day(day) == expected


def test_listing_is_parsed_with_its_next_page() -> None:
    xml = (
        b"<EnumerationResults><Blobs><Blob><Name>a/PRSL20200101.zip</Name>"
        b"<Properties><Content-Length>12</Content-Length></Properties></Blob>"
        b"</Blobs><NextMarker>m1</NextMarker></EnumerationResults>"
    )
    blobs, marker = emi.parse_listing(xml)
    assert blobs == [emi.Blob("a/PRSL20200101.zip", 12)]
    assert marker == "m1"


def test_only_expected_file_names_in_range_are_downloaded() -> None:
    blobs = [
        emi.Blob("x/PRSL20191231.zip", 1),
        emi.Blob("x/PRSL20200101.zip", 1),
        emi.Blob("x/../evil.exe", 1),
    ]
    kept = emi.forecast_blobs(blobs, date(2020, 1, 1), date(2020, 1, 31))
    assert [b.name for b in kept] == ["PRSL20200101.zip"]
    months = [emi.Blob("x/202001_FinalEnergyPrices.csv", 1)]
    assert emi.price_blobs(months, date(2020, 1, 1), date(2020, 1, 31)) == months


def test_price_file_is_typed_and_duplicates_are_refused() -> None:
    row = "2024-06-01,1,OTA2201,-3.50\n"
    frame = prices.read_price_csv((HEADER + row).encode())
    assert frame.row(0) == (date(2024, 6, 1), 1, "OTA2201", -3.5)
    with pytest.raises(SchemaError):
        prices.read_price_csv((HEADER + row + row).encode())


def test_holdout_opens_only_for_the_scoring_run_of_a_frozen_plan() -> None:
    holdout.check_access(date(2024, 12, 31), frozen=False, scoring=False)
    for frozen, scoring in [(False, False), (False, True), (True, False)]:
        with pytest.raises(holdout.HoldoutError):
            holdout.check_access(date(2025, 1, 1), frozen=frozen, scoring=scoring)
    holdout.check_access(date(2025, 1, 1), frozen=True, scoring=True)


@pytest.mark.parametrize(
    ("load", "folder"),
    [(prices.load_prices, "prices"), (forecasts.load_day_ahead, "day_ahead")],
)
def test_both_loaders_are_behind_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    load: Callable[..., pl.DataFrame],
    folder: str,
) -> None:
    day = date(2025, 1, 1)
    out = tmp_path / "processed" / folder
    out.mkdir(parents=True)
    pl.DataFrame(
        {"node": ["OTA2201"], "trade_date": [day], "period": [1], "price": [10.0]}
    ).write_parquet(out / "202501.parquet")
    monkeypatch.setattr(holdout, "plan_is_frozen", lambda repo: True)
    with pytest.raises(holdout.HoldoutError):
        load(tmp_path, day, day, "OTA2201")
    assert load(tmp_path, day, day, "OTA2201", scoring=True).height == 1


def test_no_other_module_reads_processed_data_itself() -> None:
    package = Path(nz_battery.__file__).parent
    readers = {
        module.name
        for module in package.glob("*.py")
        if re.search(r"(read|scan)_parquet", module.read_text(encoding="utf-8"))
    }
    # The audit reads only node, day and half hour, never a price.
    # nodes.py reads prices only through 2023, behind check_access.
    assert readers == {"holdout.py", "audit.py", "nodes.py"}


def run_file(stamp: datetime, day: date, periods: int, price: float) -> str:
    return "".join(
        f"OTA2201,{day:%d/%m/%Y},{p},{price},{stamp:%d/%m/%Y %H:%M:%S},G,0\n"
        for p in range(1, periods + 1)
    )


def write_zip(data_dir: Path, run_day: date, runs: dict[str, str]) -> None:
    path = forecasts.zip_path(data_dir, run_day)
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for stamp, text in runs.items():
            archive.writestr(f"PRSL{run_day:%Y%m%d}{stamp}.csv", text)
    path.write_bytes(buffer.getvalue())


def test_the_newest_run_before_the_cutoff_is_chosen(tmp_path: Path) -> None:
    run_day, day = date(2024, 6, 1), date(2024, 6, 2)
    runs = {
        f"{hour:02d}1000": run_file(datetime(2024, 6, 1, hour, 10), day, 48, hour)
        for hour in (10, 12, 14, 16)
    }
    write_zip(tmp_path, run_day, runs)
    frame, record = forecasts.day_ahead(tmp_path, day)
    assert frame is not None
    assert record.status == "ok"
    assert record.run_time == "2024-06-01T14:10:00"
    assert record.complete_nodes == 1
    assert frame["price"].unique().to_list() == [14.0]


def test_a_late_stamp_inside_an_early_file_is_not_used(tmp_path: Path) -> None:
    run_day, day = date(2024, 6, 1), date(2024, 6, 2)
    late = run_file(datetime(2024, 6, 1, 15, 0), day, 48, 1.0)
    write_zip(tmp_path, run_day, {"141000": late})
    frame, record = forecasts.day_ahead(tmp_path, day)
    assert frame is None
    assert record.status == "no_run_before_cutoff"


def test_a_gzipped_run_inside_the_zip_is_read(tmp_path: Path) -> None:
    day = date(2024, 6, 2)
    text = run_file(datetime(2024, 6, 1, 14, 10), day, 48, 5.0)
    path = forecasts.zip_path(tmp_path, date(2024, 6, 1))
    path.parent.mkdir(parents=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("PRSL20240601141000.csv.gz", gzip.compress(text.encode()))
    record = forecasts.day_ahead(tmp_path, day)[1]
    assert (record.status, record.complete_nodes) == ("ok", 1)


def test_missing_and_short_days_are_reported(tmp_path: Path) -> None:
    day = date(2024, 6, 2)
    assert forecasts.day_ahead(tmp_path, day)[1].status == "no_file"
    short = run_file(datetime(2024, 6, 1, 12, 10), day, 30, 1.0)
    write_zip(tmp_path, date(2024, 6, 1), {"121000": short})
    record = forecasts.day_ahead(tmp_path, day)[1]
    assert (record.status, record.nodes, record.complete_nodes) == ("ok", 1, 0)


def test_audit_lists_the_days_with_missing_periods(tmp_path: Path) -> None:
    rows = [(date(2024, 6, 1), p) for p in range(1, 49)]
    rows += [(date(2024, 6, 2), p) for p in range(1, 48)]
    frame = pl.DataFrame(
        {
            "trade_date": [d for d, _ in rows],
            "period": [p for _, p in rows],
            "node": ["OTA2201"] * len(rows),
        }
    )
    frame.write_parquet(tmp_path / "202406.parquet")
    result = audit.price_gaps(
        (tmp_path / "*.parquet").as_posix(), date(2024, 6, 1), date(2024, 6, 3)
    )
    assert [g["day"] for g in result["days_with_wrong_periods"]] == [
        "2024-06-02",
        "2024-06-03",
    ]
    assert result["nodes_complete"] == 0


def test_an_unfinished_month_is_completed_from_daily_files(tmp_path: Path) -> None:
    monthly = tmp_path / "202512_FinalEnergyPrices_incomplete.csv"
    monthly.write_text(HEADER + "2025-12-30,1,OTA2201,1.0\n")
    repeat = tmp_path / "20251230_FinalEnergyPrices.csv"
    repeat.write_text(HEADER + "2025-12-30,1,OTA2201,9.0\n")
    missing = tmp_path / "20251231_FinalEnergyPrices.csv"
    missing.write_text(HEADER + "2025-12-31,1,OTA2201,2.0\n")
    month = prices.build_month(sorted([monthly, repeat, missing]))
    assert month["price"].to_list() == [1.0, 2.0]
    blobs = [emi.Blob(f"x/{monthly.name}", 1)]
    assert emi.price_blobs(blobs, date(2025, 12, 1), date(2025, 12, 31)) == blobs
    assert emi.unfinished_months(blobs) == ["202512"]
