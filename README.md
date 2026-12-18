# nz-battery-value

How much more money can a grid battery make with a better price forecast than
the one the system operator already publishes for free? And if I pick a
location on last year's ranking, how much do I lose this year?

I study both questions on New Zealand's half-hourly nodal electricity prices.

## Status

The data is downloaded, checked and described in the
[data card](docs/data_card.md). The battery optimiser and four forecasts that
need no model have been run on the development years, 2021 to 2024
([results](results/baselines_development.json)). There are no model results yet.
The [evaluation plan](docs/evaluation_plan.md) is fixed before any model is
scored.

## Approach

1. One grid point first (OTA2201, Auckland), with a 1 MW / 2 MWh battery that
   is too small to move prices.
2. A linear program chooses when to charge and discharge. The ceiling is the
   same program run with perfect knowledge of prices.
3. My forecasts are compared with simple baselines and with the operator's
   published forecast, using only information available at decision time.
4. The last stretch of data is held out and scored once.
5. Then the same work on every grid point with usable history.

New Zealand has no day-ahead auction. Fixing tomorrow's battery plan the day
before is a rule of this study, not of the market.

## Data

Prices and operator forecasts come from the Electricity Authority's EMI site,
licensed CC BY 4.0: www.emi.ea.govt.nz provided by the Electricity Authority
(New Zealand). Downloaded files are not stored in this repository.

## Run

You need [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.

```
uv sync --locked
uv run pytest
```

To fetch and check the data (about 4 GB):

```
uv run nz-battery download
uv run nz-battery build
uv run nz-battery audit
```

To run the baselines on the development years (about 10 minutes):

```
uv run nz-battery baselines
```

## Licence

Code: MIT, see [LICENSE](LICENSE). Data keeps its own licence, given above.
