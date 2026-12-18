"""Read, check and store final energy prices."""

from datetime import date
from pathlib import Path

import pandera.polars as pa
import polars as pl

from nz_battery.holdout import check_access, plan_is_frozen

COLUMNS = {
    "TradingDate": "trade_date",
    "TradingPeriod": "period",
    "PointOfConnection": "node",
    "DollarsPerMegawattHour": "price",
}

SCHEMA = pa.DataFrameSchema(
    {
        "trade_date": pa.Column(pl.Date),
        "period": pa.Column(pl.Int16, pa.Check.in_range(1, 50)),
        "node": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z0-9]{7}$")),
        "price": pa.Column(pl.Float64),
    },
    unique=["trade_date", "period", "node"],
    strict=True,
)


def read_price_csv(source: Path | bytes) -> pl.DataFrame:
    """Parse one price file and check it against the declared schema."""
    raw = pl.read_csv(source, infer_schema=False)
    if raw.columns != list(COLUMNS):
        raise ValueError(f"unexpected price file header: {raw.columns}")
    frame = raw.rename(COLUMNS).with_columns(
        pl.col("trade_date").str.to_date("%Y-%m-%d"),
        pl.col("period").cast(pl.Int16),
        pl.col("price").cast(pl.Float64),
    )
    SCHEMA.validate(frame)
    return frame


def build_month(sources: list[Path]) -> pl.DataFrame:
    """Join a month's files; a daily file adds only days not already present.

    Sources are in name order, so a monthly file comes after its daily files and
    is moved to the front here.
    """
    ordered = sorted(sources, key=lambda path: path.name[6:8].isdigit())
    month = read_price_csv(ordered[0])
    for source in ordered[1:]:
        extra = read_price_csv(source)
        month = pl.concat(
            [
                month,
                extra.filter(
                    ~pl.col("trade_date").is_in(month["trade_date"].unique().implode())
                ),
            ]
        )
    return month


def build_prices(data_dir: Path) -> int:
    """Turn the raw files of every month into one checked Parquet file."""
    out = data_dir / "processed" / "prices"
    out.mkdir(parents=True, exist_ok=True)
    months: dict[str, list[Path]] = {}
    for source in sorted((data_dir / "raw" / "prices").glob("*.csv")):
        months.setdefault(source.name[:6], []).append(source)
    for month, sources in months.items():
        build_month(sources).write_parquet(out / f"{month}.parquet")
    return len(months)


def load_prices(
    data_dir: Path, first: date, last: date, node: str, repo: Path = Path(".")
) -> pl.DataFrame:
    """Prices of one node. Held-out days are refused until the plan is frozen."""
    check_access(last, frozen=plan_is_frozen(repo))
    return (
        pl.scan_parquet(data_dir / "processed" / "prices" / "*.parquet")
        .filter(pl.col("node") == node, pl.col("trade_date").is_between(first, last))
        .sort("trade_date", "period")
        .collect()
    )
