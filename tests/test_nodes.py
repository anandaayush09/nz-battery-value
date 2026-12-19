"""The table of grid points."""

from datetime import date, timedelta
from pathlib import Path

import polars as pl

from nz_battery import nodes

FIRST, LAST = date(2024, 1, 1), date(2024, 1, 5)


def day_rows(node: str, day: int, periods: int = 48) -> list[tuple[str, date, int]]:
    return [(node, FIRST + timedelta(days=day), p) for p in range(1, periods + 1)]


def test_node_table_counts_life_and_gaps(tmp_path: Path) -> None:
    rows = [r for day in range(5) for r in day_rows("AAA0331", day)]
    # Opens on day 2, misses day 3 and two half hours of day 4.
    rows += day_rows("BBB0331", 1) + day_rows("BBB0331", 3, 46)
    frame = pl.DataFrame(rows, schema=["node", "trade_date", "period"], orient="row")
    frame.write_parquet(tmp_path / "202401.parquet")

    table = nodes.node_table((tmp_path / "*.parquet").as_posix(), FIRST, LAST)
    summary = nodes.summarise(table, {}, FIRST, LAST)

    late = table[1]
    assert late["first_day"] == "2024-01-02" and late["last_day"] == "2024-01-04"
    assert late["half_hours_missing"] == 48 + 2 and late["days_with_gaps"] == 2
    assert summary["complete"] == 1
    assert summary["opened_after_start"] == 1 and summary["closed_before_end"] == 1
