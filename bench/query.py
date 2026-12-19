"""One engine answers one question once, inside the container.

    python query.py ENGINE MONTHS

Question: how does the operator's price error shrink as delivery gets closer?
Every forecast run is joined to the price that happened and grouped by whole
hours between the run and delivery. Prints one line of JSON.

Delivery time is taken as midnight plus half an hour a period, so it is an hour
out on the two clock-change days of each year.
"""

import json
import os
import sys
import threading
import time
from pathlib import Path

DATA = Path("/data")
KEYS = ["node", "trade_date", "period"]


def files(folder: str, months: int) -> list[str]:
    found = sorted(str(p) for p in (DATA / folder).glob("*.parquet"))
    if len(found) < months:
        raise SystemExit(f"only {len(found)} months prepared")
    return found[:months]


def with_pandas(forecasts: list[str], prices: list[str]) -> list[tuple]:
    import pandas as pd

    def read(path: str) -> pd.DataFrame:
        # Dates as a date type: the default, Python objects, is far slower.
        return pd.read_parquet(path, to_pandas_kwargs={"date_as_object": False})

    f = pd.concat((read(p) for p in forecasts), ignore_index=True)
    p = pd.concat((read(p) for p in prices), ignore_index=True)
    both = f.merge(p, on=KEYS, suffixes=("", "_actual"))
    start = pd.to_datetime(both["trade_date"]) + pd.to_timedelta(
        (both["period"] - 1) * 30, unit="min"
    )
    both["lead"] = (start - both["run_time"]).dt.total_seconds() // 3600
    both["error"] = both["price"] - both["price_actual"]
    both["size"] = both["error"].abs()
    out = (
        both[both["lead"] >= 0]
        .groupby("lead")
        .agg(n=("error", "size"), mae=("size", "mean"), bias=("error", "mean"))
    )
    return [(int(r.Index), int(r.n), r.mae, r.bias) for r in out.itertuples()]


def with_polars(forecasts: list[str], prices: list[str]) -> list[tuple]:
    import polars as pl

    start = pl.col("trade_date").cast(pl.Datetime("us")) + pl.duration(
        minutes=(pl.col("period").cast(pl.Int32) - 1) * 30
    )
    error = pl.col("price") - pl.col("price_actual")
    return (
        pl.scan_parquet(forecasts)
        .join(pl.scan_parquet(prices), on=KEYS, suffix="_actual")
        .with_columns(
            lead=(start - pl.col("run_time")).dt.total_microseconds() // 3_600_000_000,
            error=error,
        )
        .filter(pl.col("lead") >= 0)
        .group_by("lead")
        .agg(
            n=pl.len(),
            mae=pl.col("error").abs().mean(),
            bias=pl.col("error").mean(),
        )
        .sort("lead")
        .collect(engine="streaming")
        .rows()
    )


def with_duckdb(forecasts: list[str], prices: list[str]) -> list[tuple]:
    import duckdb

    con = duckdb.connect(
        config={"memory_limit": "2GB", "temp_directory": "/tmp/duckdb"}
    )
    return con.execute(
        """
        SELECT lead, count(*), avg(abs(error)), avg(error)
        FROM (
            SELECT floor((
                epoch(f.trade_date::TIMESTAMP) + (f.period::BIGINT - 1) * 1800
                - epoch(f.run_time)) / 3600)::BIGINT AS lead,
                f.price - p.price AS error
            FROM read_parquet(?) f
            JOIN read_parquet(?) p USING (node, trade_date, period)
        )
        WHERE lead >= 0
        GROUP BY lead ORDER BY lead
        """,
        [forecasts, prices],
    ).fetchall()


def with_pyspark(forecasts: list[str], prices: list[str]) -> list[tuple]:
    from pyspark.sql import SparkSession
    from pyspark.sql import functions as F

    spark = (
        SparkSession.builder.master("local[*]")
        .config("spark.driver.memory", "2g")
        .config("spark.sql.shuffle.partitions", "64")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .config("spark.local.dir", "/tmp/spark")
        .getOrCreate()
    )
    actual = spark.read.parquet(*prices).withColumnRenamed("price", "price_actual")
    start = (
        F.unix_timestamp(F.col("trade_date").cast("timestamp"))
        + (F.col("period") - 1) * 1800
    )
    rows = (
        spark.read.parquet(*forecasts)
        .join(actual, KEYS)
        .withColumn(
            "lead",
            F.floor((start - F.unix_timestamp(F.col("run_time"))) / 3600),
        )
        .withColumn("error", F.col("price") - F.col("price_actual"))
        .filter(F.col("lead") >= 0)
        .groupBy("lead")
        .agg(F.count("*"), F.avg(F.abs("error")), F.avg("error"))
        .orderBy("lead")
        .collect()
    )
    spark.stop()
    return [tuple(r) for r in rows]


ENGINES = {
    "pandas": with_pandas,
    "polars": with_polars,
    "duckdb": with_duckdb,
    "pyspark": with_pyspark,
}


def memory_in_use_kb() -> int:
    """Resident memory of every process in the container, the Java one included."""
    total = 0
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            text = status.read_text()
        except OSError:
            continue  # the process ended while we looked
        for line in text.splitlines():
            if line.startswith("VmRSS:"):
                total += int(line.split()[1])
    return total


def main() -> None:
    engine, months = sys.argv[1], int(sys.argv[2])
    peak, done = [0], threading.Event()

    def watch() -> None:
        while not done.wait(0.1):
            peak[0] = max(peak[0], memory_in_use_kb())

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    began = time.perf_counter()
    result = ENGINES[engine](files("forecasts", months), files("prices", months))
    seconds = time.perf_counter() - began
    done.set()
    thread.join()
    print(
        json.dumps(
            {
                "engine": engine,
                "months": months,
                "seconds": seconds,
                "peak_memory_mb": peak[0] / 1024,
                "cpus": os.cpu_count(),
                "rows_joined": sum(int(r[1]) for r in result),
                "result": result,
            }
        )
    )


if __name__ == "__main__":
    main()
