# Architecture

One Python package, `nz_battery`, run from the command line. Data lives in files
under `data/`, which is not committed. Results are JSON files under `results/`,
which are.

```mermaid
flowchart LR
    EMI[EMI public files] --> emi[emi.py download]
    emi --> raw[(data/raw)]
    raw --> prices[prices.py and forecasts.py parse]
    prices --> parquet[(data/processed, Parquet)]
    parquet --> lock[holdout.py lock]
    lock --> load[backtest.py load]
    load --> base[baselines.py]
    load --> feat[features.py and models.py]
    base --> plan[dispatch.py linear program]
    feat --> plan
    plan --> score[study.py, scoring.py and the studies]
    score --> results[(results/*.json)]
    results --> figures[docs/make_figures.py]
```

## The parts

| File in `src/nz_battery/` | What it does |
|---|---|
| `cli.py` | the `nz-battery` command and its subcommands |
| `emi.py` | lists and downloads the public files, resumably |
| `prices.py`, `forecasts.py` | parse and check them; pick the newest forecast run before the cut-off |
| `timegrid.py` | trading periods, including 46 and 50 period days |
| `audit.py`, `nodes.py` | what is missing, by day and by grid point |
| `holdout.py` | refuses held-out days outside the allowed runs |
| `baselines.py` | forecasts that need no model |
| `features.py`, `models.py` | model inputs; monthly walk-forward ridge and LightGBM |
| `dispatch.py` | the charge and discharge plan, as a linear program with on and off switches only when needed |
| `evaluate.py` | error measures, block bootstrap, Diebold-Mariano |
| `backtest.py`, `study.py`, `scoring.py` | baselines, model selection, the one held-out run |
| `ranking.py`, `spread.py`, `shared.py` | the studies over all grid points |
| `sensitivity.py`, `timing.py` | battery settings; decision time and re-planning |

`bench/` is separate: it compares four data engines and has its own image.

## How one day flows through

For a delivery day D at one grid point:

1. `backtest.load` reads actual prices and the chosen operator forecast through
   `prices.load_prices` and `forecasts.load_day_ahead`, both behind the lock in
   `holdout.py`.
2. `baselines.forecasts` builds the simple forecasts for D. `features.build`
   makes one row of inputs for each half hour, using nothing later than the
   decision time.
3. `models.walk_forward` forecasts D with the model fitted at the start of its
   month.
4. `dispatch.plan` turns each forecast into a plan of 48 charge and discharge
   values (46 or 50 on clock-change days).
5. `dispatch.revenue` pays that plan at the actual prices.
6. The studies add up the days and write a file under `results/`.

## Choices behind it

- **Files, not a database server.** The data fits on one laptop, and Polars reads
  the Parquet files directly.
- **Long runs save as they go**, so an interrupted one carries on.
- **A saved piece of work is reused only if what made it is unchanged**: its file
  name includes a fingerprint of the data, the days and the code.
