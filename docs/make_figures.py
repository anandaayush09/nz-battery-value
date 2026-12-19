"""Draw the figures of the README and the report into docs/figures, and print
the cuts of the held-out result that the report quotes.

    uv run --group figures python docs/make_figures.py

All but one figure come from the files in results/. The price figure needs the
downloaded data and is skipped without it; it reads development years only.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import polars as pl
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures"

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
GREY, INK, MUTED, GRID = "#a8a8a8", "#191919", "#666666", "#e6e6e6"
THOUSANDS = FuncFormatter(lambda v, _: f"{v:,.0f}")

NAMES = {
    "ridge_with_operator": "Ridge with operator forecast (final)",
    "lightgbm_with_operator": "LightGBM with operator forecast",
    "operator": "Operator forecast",
    "corrected_operator": "Corrected operator forecast",
    "ridge_without_operator": "Ridge without it",
    "lightgbm_without_operator": "LightGBM without it",
    "typical_day": "Typical day",
    "last_week": "Last week",
}

plt.rcParams.update(
    {
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
        "font.size": 10,
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "axes.edgecolor": GRID,
        "axes.titlesize": 11,
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "grid.color": GRID,
        "legend.frameon": False,
        "lines.linewidth": 2,
    }
)


def read(name: str) -> dict[str, Any]:
    return json.loads((ROOT / "results" / name).read_text(encoding="ascii"))


def save(figure: plt.Figure, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    figure.savefig(OUT / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    print(name)


def held_out_revenue() -> None:
    cases = read("holdout.json")["cases"]["main"]
    order = sorted(NAMES, key=lambda m: cases[m]["per_mw_year"])
    values = [cases[m]["per_mw_year"] for m in order]
    colours = [
        BLUE
        if m.startswith(("ridge", "lightgbm"))
        else ORANGE
        if "operator" in m
        else GREY
        for m in order
    ]
    figure, axes = plt.subplots(figsize=(8, 4.2))
    axes.barh([NAMES[m] for m in order], values, color=colours, height=0.7)
    for row, value in enumerate(values):
        axes.text(value + 700, row, f"{value:,.0f}", va="center", color=INK)
    ceiling = cases["ceiling"]["per_mw_year"]
    axes.axvline(ceiling, color=MUTED, linestyle="--", linewidth=1)
    axes.text(
        ceiling - 900,
        0,
        f"ceiling with actual\nprices: {ceiling:,.0f}",
        ha="right",
        va="center",
        color=MUTED,
    )
    axes.set_xlim(0, ceiling * 1.02)
    axes.xaxis.set_major_formatter(THOUSANDS)
    axes.set_xlabel("NZD per MW per year")
    axes.set_title("Revenue on 699 held-out days, 1 MW / 2 MWh at OTA2201")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLUE, ORANGE, GREY)]
    axes.legend(
        handles,
        ["my models", "operator forecast", "simple baselines"],
        loc="upper center",
        bbox_to_anchor=(0.4, -0.15),
        ncols=3,
    )
    save(figure, "held_out_revenue.png")


def held_out_added() -> None:
    against = read("holdout.json")["final_model_against"]
    order = sorted(against, key=lambda m: against[m]["added_per_mw_year"], reverse=True)
    figure, axes = plt.subplots(figsize=(8, 3.6))
    for row, method in enumerate(order):
        added = against[method]["added_per_mw_year"]
        low, high = against[method]["interval_95"]["block_7"]
        axes.plot([low, high], [row, row], color=BLUE)
        axes.plot(added, row, "o", color=BLUE, markersize=8)
        axes.text(high + 400, row, f"{added:,.0f}", va="center")
    axes.set_yticks(range(len(order)), [NAMES[m] for m in order])
    axes.axvline(0, color=MUTED, linewidth=1)
    axes.set_xlim(-800, 29_500)
    axes.grid(axis="x")
    axes.xaxis.set_major_formatter(THOUSANDS)
    axes.set_xlabel("NZD per MW per year, with 95% interval")
    axes.set_title("What the final model earns over each other method, held-out days")
    save(figure, "held_out_added.png")


def held_out_cumulative() -> None:
    daily = read("holdout.json")["daily"]
    when = [date.fromisoformat(d) for d in daily["day"]]
    mine = np.array(daily["ridge_with_operator"])
    figure, axes = plt.subplots(figsize=(8, 3.8))
    for method, label, colour in (
        ("corrected_operator", "over the corrected operator forecast", AQUA),
        ("operator", "over the operator forecast", ORANGE),
    ):
        total = np.cumsum(mine - np.array(daily[method]))
        axes.plot(when, total, color=colour, label=label)
        axes.text(when[-1], total[-1], f"  {total[-1]:,.0f}", va="center")
        if method == "operator":
            for day, name in (
                (date(2025, 7, 21), "21 July 2025"),
                (date(2025, 12, 8), "8 December 2025"),
            ):
                i = when.index(day)
                axes.annotate(
                    name,
                    (day, total[i]),
                    xytext=(-45, 22),
                    textcoords="offset points",
                    ha="right",
                    color=MUTED,
                    arrowprops={"arrowstyle": "-", "color": MUTED},
                )
    axes.axhline(0, color=MUTED, linewidth=1)
    axes.grid(axis="y")
    axes.yaxis.set_major_formatter(THOUSANDS)
    axes.set_ylabel("NZD per MW, running total")
    axes.set_title("Where the held-out gain came from")
    axes.legend(loc="upper left")
    save(figure, "held_out_cumulative.png")


def held_out_slices() -> None:
    """The cuts by year and season quoted in the report and the model card."""
    daily = read("holdout.json")["daily"]
    when = [date.fromisoformat(d) for d in daily["day"]]
    mine = np.array(daily["ridge_with_operator"])
    operator = np.array(daily["operator"])
    seasons = ("summer", "autumn", "winter", "spring")
    cuts = {str(y): [d.year == y for d in when] for y in (2025, 2026)}
    for i, season in enumerate(seasons):
        cuts[season] = [d.month % 12 // 3 == i for d in when]
    for name, keep in cuts.items():
        ours, theirs = mine[keep].mean() * 365, operator[keep].mean() * 365
        print(
            f"{name}: {sum(keep)} days, model {ours:,.0f}, "
            f"operator {theirs:,.0f}, added {ours - theirs:,.0f}"
        )
    gains = mine - operator
    print(
        f"worst day {gains.min():,.0f}, best day {gains.max():,.0f}, "
        f"won {gains[gains > 0].sum():,.0f}, lost {-gains[gains < 0].sum():,.0f}"
    )


def price_shape() -> None:
    folder = ROOT / "data" / "processed" / "prices"
    if not folder.exists():
        print("price_shape.png skipped: no data")
        return
    from nz_battery import holdout

    frame = holdout.read_node(
        folder, date(2021, 1, 1), date(2024, 12, 31), "OTA2201", ROOT, scoring=False
    )
    figure, grid = plt.subplots(1, 4, figsize=(9, 2.8), sharey=True)
    for axes, year in zip(grid, range(2021, 2025), strict=True):
        by_time = (
            frame.filter(pl.col("trade_date").dt.year() == year, pl.col("period") <= 48)
            .group_by("period")
            .agg(
                low=pl.col("price").quantile(0.1),
                middle=pl.col("price").median(),
                high=pl.col("price").quantile(0.9),
            )
            .sort("period")
        )
        hours = (by_time["period"].to_numpy() - 1) / 2
        axes.fill_between(
            hours, by_time["low"], by_time["high"], color=BLUE, alpha=0.18, linewidth=0
        )
        axes.plot(hours, by_time["middle"], color=BLUE)
        axes.set_title(str(year))
        axes.set_xticks([0, 6, 12, 18, 24])
        axes.grid(axis="y")
    grid[0].set_ylabel("NZD per MWh")
    figure.supxlabel("hour of day", color=MUTED, fontsize=10)
    figure.suptitle(
        "Price at OTA2201 by time of day: median, and the middle 80% of days",
        x=0.01,
        ha="left",
        fontsize=11,
    )
    figure.tight_layout()
    save(figure, "price_shape.png")


def spread() -> None:
    revenue = read("spread_development.json")["revenue"]
    added = np.array([r["model"] - r["operator"] for r in revenue.values()])
    here = revenue["OTA2201"]["model"] - revenue["OTA2201"]["operator"]
    figure, axes = plt.subplots(figsize=(8, 3.4))
    axes.hist(added, bins=np.arange(-500, 5751, 250), color=BLUE, rwidth=0.92)
    axes.axvline(0, color=MUTED, linewidth=1)
    axes.axvline(here, color=INK, linestyle="--", linewidth=1)
    axes.annotate(
        f"OTA2201, where the model was chosen: {here:,.0f}",
        (here, 44),
        xytext=(2500, 44),
        ha="center",
        va="center",
        color=MUTED,
        arrowprops={"arrowstyle": "->", "color": MUTED},
    )
    axes.grid(axis="y")
    axes.xaxis.set_major_formatter(THOUSANDS)
    axes.set_xlabel("model minus operator forecast, NZD per MW per year, 2021 to 2024")
    axes.set_ylabel("grid points")
    axes.set_title(f"What the model adds at each of {len(added)} grid points")
    save(figure, "spread.png")


def ranking() -> None:
    result = read("ranking.json")["all_grid_points"]
    figure, grid = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
    for axes, key, title in (
        (grid[0], "ceiling", "planned on actual prices"),
        (grid[1], "operator", "planned on the operator forecast"),
    ):
        pairs = result[key]["persistence"]
        years = [p["year"] for p in pairs]
        for field, label, colour in (
            ("median_shortfall_share", "median grid point", GREY),
            ("regret_share", "last year's best point", BLUE),
        ):
            axes.plot(
                years,
                [100 * p[field] for p in pairs],
                marker="o",
                color=colour,
                label=label,
            )
        axes.set_title(title)
        axes.set_xticks(years, [str(y) for y in years], rotation=45)
        axes.set_ylim(-2, 50)
        axes.grid(axis="y")
    grid[0].set_ylabel("% below that year's best")
    grid[0].legend(loc="upper left")
    figure.suptitle(
        "Revenue lost by picking last year's best grid point",
        x=0.01,
        ha="left",
        fontsize=11,
    )
    figure.tight_layout()
    save(figure, "ranking.png")


def sensitivity() -> None:
    summary = read("sensitivity_development.json")["summary"]
    outcomes = (
        ("capture", "Share of ceiling"),
        ("added", "Model minus operator"),
        ("model", "Model revenue"),
    )
    settings = (
        ("energy_mwh", "energy stored", BLUE),
        ("cycle_cost", "cycling cost", ORANGE),
        ("efficiency", "efficiency", AQUA),
    )
    figure, axes = plt.subplots(figsize=(8, 3.6))
    rows = np.arange(len(outcomes))
    for i, (key, label, colour) in enumerate(settings):
        values = [summary[o]["sobol_first_and_total"][key][1] for o, _ in outcomes]
        places = rows + (1 - i) * 0.26
        axes.barh(places, values, height=0.24, color=colour, label=label)
        for place, value in zip(places, values, strict=True):
            axes.text(value + 0.008, place, f"{value:.2f}", va="center", fontsize=9)
    axes.set_yticks(rows, [name for _, name in outcomes])
    axes.set_xlim(0, 0.72)
    axes.set_xlabel("total Sobol index (share of the variation)")
    axes.set_title("Which battery setting drives each outcome")
    axes.legend(loc="upper center", bbox_to_anchor=(0.45, -0.17), ncols=3)
    save(figure, "sensitivity.png")


def timing() -> None:
    ways = read("timing_development.json")["ways"]
    times = ("12:30", "14:30", "18:30", "23:30")
    figure, axes = plt.subplots(figsize=(8, 3.4))
    places = range(len(times))
    for key, label, colour in (
        ("model", "final model", BLUE),
        ("operator", "operator forecast", ORANGE),
    ):
        values = [ways[f"{key}_{t.replace(':', '')}"]["per_mw_year"] for t in times]
        axes.plot(places, values, marker="o", markersize=8, color=colour, label=label)
        for place, value in zip(places, values, strict=True):
            axes.annotate(
                f"{value:,.0f}",
                (place, value),
                xytext=(0, 9 if key == "model" else -15),
                textcoords="offset points",
                ha="center",
            )
    replanned = ways["replanned"]["per_mw_year"]
    axes.axhline(replanned, color=MUTED, linestyle="--", linewidth=1)
    axes.text(
        3.3,
        replanned + 150,
        f"re-planned in the day: {replanned:,.0f}",
        ha="right",
        color=MUTED,
    )
    axes.set_xticks(places, times)
    axes.set_xlim(-0.3, 3.35)
    axes.set_ylim(58_000, 66_500)
    axes.grid(axis="y")
    axes.yaxis.set_major_formatter(THOUSANDS)
    axes.set_xlabel("newest forecast run used, stamped by (the day before)")
    axes.set_ylabel("NZD per MW per year")
    axes.set_title("Deciding later (the axis does not start at zero)")
    axes.legend(loc="upper left")
    save(figure, "timing.png")


def engines() -> None:
    cases = read("engines.json")["cases"]
    figure, axes = plt.subplots(figsize=(8, 4))
    for key, label, colour in (
        ("duckdb", "DuckDB", BLUE),
        ("polars", "Polars", ORANGE),
        ("pyspark", "Spark", AQUA),
        ("pandas", "pandas", YELLOW),
    ):
        done = [c for c in cases if c["engine"] == key and "failed" not in c]
        months = [c["months"] for c in done]
        seconds = [c["median_seconds"] for c in done]
        axes.plot(months, seconds, marker="o", markersize=8, color=colour, label=label)
        end = label
        if key == "pyspark":
            end = "Spark (over 30 min at 72)"
        if key == "pandas":
            end = "pandas (out of memory from 12)"
        axes.annotate(
            end,
            (months[-1], seconds[-1]),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
        )
    axes.set_xscale("log")
    axes.set_yscale("log")
    axes.xaxis.set_major_locator(FixedLocator([1, 3, 12, 36, 72]))
    axes.xaxis.set_minor_locator(NullLocator())
    axes.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    axes.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    axes.set_xlim(0.85, 140)
    axes.grid(axis="y")
    axes.set_xlabel("months of forecasts (log scale)")
    axes.set_ylabel("median seconds (log scale)")
    axes.set_title("Time for one join and group, 3 GB of memory")
    save(figure, "engines.png")


def main() -> None:
    held_out_revenue()
    held_out_added()
    held_out_cumulative()
    held_out_slices()
    price_shape()
    spread()
    ranking()
    sensitivity()
    timing()
    engines()


if __name__ == "__main__":
    main()
