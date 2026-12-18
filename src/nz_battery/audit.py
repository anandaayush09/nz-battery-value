"""Structural checks on the stored data. No price values are summarised."""

import json
from collections import Counter
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from nz_battery.forecasts import DayRecord, clock_change_run_hours
from nz_battery.timegrid import days, periods_in_day


def calendar(first: date, last: date) -> list[tuple[date, int]]:
    """Every day in the range with the number of periods it should have."""
    return [(day, periods_in_day(day)) for day in days(first, last)]


def price_gaps(glob: str, first: date, last: date) -> dict[str, Any]:
    """Days whose period count differs from the calendar, and complete nodes."""
    con = duckdb.connect(config={"memory_limit": "1GB", "threads": 4})
    con.execute("CREATE TABLE calendar (trade_date DATE, expected INTEGER)")
    con.executemany("INSERT INTO calendar VALUES (?, ?)", calendar(first, last))
    # A view cannot take bound parameters; the path and dates are our own values.
    quoted = glob.replace("'", "''")
    con.execute(
        "CREATE VIEW keys AS SELECT node, trade_date, period "
        f"FROM read_parquet('{quoted}') "
        f"WHERE trade_date BETWEEN DATE '{first}' AND DATE '{last}'"
    )
    bad_days = con.sql(
        """
        WITH by_day AS (
            SELECT trade_date, count(DISTINCT period) AS found, max(period) AS last
            FROM keys GROUP BY trade_date
        )
        SELECT trade_date, expected, coalesce(found, 0), coalesce(last, 0)
        FROM calendar LEFT JOIN by_day USING (trade_date)
        WHERE coalesce(found, 0) <> expected OR coalesce(last, 0) <> expected
        ORDER BY trade_date
        """
    ).fetchall()
    nodes = con.sql(
        """
        SELECT node, count(*) AS rows, min(trade_date), max(trade_date)
        FROM keys GROUP BY node ORDER BY node
        """
    ).fetchall()
    expected_rows = sum(expected for _, expected in calendar(first, last))
    return {
        "first": first.isoformat(),
        "last": last.isoformat(),
        "expected_periods": expected_rows,
        "days_with_wrong_periods": [
            {"day": d.isoformat(), "expected": e, "found": f, "last_period": p}
            for d, e, f, p in bad_days
        ],
        "nodes_seen": len(nodes),
        "nodes_complete": sum(rows == expected_rows for _, rows, _, _ in nodes),
        "nodes_opened_later": sum(start > first for _, _, start, _ in nodes),
        "nodes_closed_earlier": sum(end < last for _, _, _, end in nodes),
        "nodes_with_inner_gaps": sum(
            rows < expected_rows and start == first and end == last
            for _, rows, start, end in nodes
        ),
        "rows": sum(rows for _, rows, _, _ in nodes),
    }


def forecast_summary(records: list[DayRecord]) -> dict[str, Any]:
    ok = [r for r in records if r.status == "ok"]
    short = [r for r in ok if r.complete_nodes < r.nodes]
    return {
        "days": len(records),
        "status": dict(Counter(r.status for r in records)),
        "failed_days": [asdict(r) for r in records if r.status != "ok"],
        "run_hour_of_chosen_run": dict(
            sorted(Counter(r.run_time[11:13] for r in ok if r.run_time).items())
        ),
        "days_with_incomplete_nodes": len(short),
        "incomplete_examples": [asdict(r) for r in short[:20]],
        "min_complete_nodes": min((r.complete_nodes for r in ok), default=0),
    }


def run_audit(
    data_dir: Path, records: list[DayRecord], first: date, last: date, out: Path
) -> dict[str, Any]:
    glob = (data_dir / "processed" / "prices" / "*.parquet").as_posix()
    changes = [d for d in days(first, last) if periods_in_day(d) != 48]
    result = {
        "source": "Electricity Authority (New Zealand), www.emi.ea.govt.nz, CC BY 4.0",
        "prices": price_gaps(glob, first, last),
        "day_ahead_forecasts": forecast_summary(records),
        "run_times_on_clock_change_days": clock_change_run_hours(data_dir, changes),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii")
    return result
