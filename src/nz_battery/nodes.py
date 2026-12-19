"""One row per grid point: when it has prices, what is missing, and whether its
daily price range changed when real-time pricing began.

The history columns use only node, day and half hour, over the whole archive. The
price range compares the year before the change with the year after, both inside
the development years. It describes; it does not say what caused a difference.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from nz_battery import holdout
from nz_battery.timegrid import days, periods_in_day

RESULT = Path("results") / "nodes.json"
CHANGE = date(2022, 11, 1)  # real-time pricing began
BEFORE, AFTER = date(2021, 11, 1), date(2023, 10, 31)


def node_table(glob: str, first: date, last: date) -> list[dict[str, Any]]:
    """First and last day of each grid point and the half hours missing between."""
    con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2})
    con.execute("CREATE TABLE calendar (trade_date DATE, expected INTEGER)")
    con.executemany(
        "INSERT INTO calendar VALUES (?, ?)",
        [(d, periods_in_day(d)) for d in days(first, last)],
    )
    rows = con.execute(
        """
        WITH found AS (
            SELECT node, trade_date, count(DISTINCT period) AS n
            FROM read_parquet(?) WHERE trade_date BETWEEN ? AND ?
            GROUP BY node, trade_date
        ), life AS (
            SELECT node, min(trade_date) AS first, max(trade_date) AS last
            FROM found GROUP BY node
        )
        SELECT node, life.first, life.last,
            sum(coalesce(found.n, 0))::BIGINT AS present,
            sum(calendar.expected - coalesce(found.n, 0))::BIGINT AS missing,
            count(*) FILTER (WHERE coalesce(found.n, 0) < calendar.expected)
        FROM life
        JOIN calendar ON calendar.trade_date BETWEEN life.first AND life.last
        LEFT JOIN found USING (node, trade_date)
        GROUP BY node, life.first, life.last
        ORDER BY node
        """,
        [glob, first, last],
    ).fetchall()
    return [
        {
            "node": node,
            "first_day": start.isoformat(),
            "last_day": end.isoformat(),
            "half_hours": present,
            "half_hours_missing": missing,
            "days_with_gaps": gaps,
        }
        for node, start, end, present, missing, gaps in rows
    ]


def price_range(glob: str, repo: Path = Path(".")) -> dict[str, dict[str, float]]:
    """Mean of the daily highest minus lowest price, before and after the change."""
    holdout.check_access(AFTER, frozen=holdout.plan_is_frozen(repo), scoring=False)
    con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2})
    rows = con.execute(
        """
        WITH daily AS (
            SELECT node, trade_date, max(price) - min(price) AS spread
            FROM read_parquet(?) WHERE trade_date BETWEEN ? AND ?
            GROUP BY node, trade_date
        )
        SELECT node,
            avg(spread) FILTER (WHERE trade_date < ?),
            avg(spread) FILTER (WHERE trade_date >= ?)
        FROM daily GROUP BY node HAVING count(*) = ?
        """,
        [glob, BEFORE, AFTER, CHANGE, CHANGE, (AFTER - BEFORE).days + 1],
    ).fetchall()
    return {n: {"before": round(b, 2), "after": round(a, 2)} for n, b, a in rows}


def summarise(
    table: list[dict[str, Any]],
    ranges: dict[str, dict[str, float]],
    first: date,
    last: date,
) -> dict[str, Any]:
    ratios = sorted(r["after"] / r["before"] for r in ranges.values() if r["before"])
    return {
        "grid_points_seen": len(table),
        "complete": sum(
            row["first_day"] == first.isoformat()
            and row["last_day"] == last.isoformat()
            and row["half_hours_missing"] == 0
            for row in table
        ),
        "opened_after_start": sum(r["first_day"] > first.isoformat() for r in table),
        "closed_before_end": sum(r["last_day"] < last.isoformat() for r in table),
        "with_gaps": sum(r["half_hours_missing"] > 0 for r in table),
        "daily_price_range_change": {
            "grid_points": len(ratios),
            "median_after_over_before": ratios[len(ratios) // 2] if ratios else None,
            "lowest": ratios[0] if ratios else None,
            "highest": ratios[-1] if ratios else None,
        },
    }


def run_nodes(data_dir: Path, first: date, last: date, repo: Path = Path(".")) -> Path:
    glob = (data_dir / "processed" / "prices" / "*.parquet").as_posix()
    table = node_table(glob, first, last)
    ranges = price_range(glob, repo)
    result = {
        "source": "Electricity Authority (New Zealand), www.emi.ea.govt.nz, CC BY 4.0",
        "first": first.isoformat(),
        "last": last.isoformat(),
        "change": CHANGE.isoformat(),
        "compared": [BEFORE.isoformat(), AFTER.isoformat()],
        "summary": summarise(table, ranges, first, last),
        "grid_points": [row | ranges.get(row["node"], {}) for row in table],
    }
    out = repo / RESULT
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="ascii", newline="\n")
    return out
