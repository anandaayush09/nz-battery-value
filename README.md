# nz-battery-value

How much more money can a grid battery make with a better price forecast than
the one the system operator already publishes for free? And if I pick a
location on last year's ranking, how much do I lose this year?

I study both questions on New Zealand's half-hourly nodal electricity prices.

## Status

The first question has a result on the development years, 2021 to 2024, at one grid
point. The held-out days, January 2025 to November 2026, have not been scored.
The second question has not been started.

## Results on the development years

A 1 MW / 2 MWh battery at OTA2201, 1,451 days. Revenue is NZD per MW per year.

| Forecast used to plan the day | Revenue | Share of ceiling |
|---|---|---|
| Ceiling: the actual prices, not achievable | 105,900 | 100% |
| Ridge with the operator forecast (final model) | 63,892 | 60.3% |
| LightGBM with the operator forecast | 62,312 | 58.8% |
| Ridge without it | 59,866 | 56.5% |
| Operator forecast as published | 59,203 | 55.9% |
| LightGBM without it | 55,271 | 52.2% |
| Corrected operator forecast | 54,889 | 51.8% |
| Typical day | 53,961 | 51.0% |
| Last week | 36,151 | 34.1% |

The final model earns more than both forecasts it has to beat:

| Compared with | Added revenue | 95% interval |
|---|---|---|
| Operator forecast | 4,689 | 2,859 to 6,604 |
| Corrected operator forecast | 9,003 | 7,025 to 11,183 |

**These figures are optimistic.** I picked the model and its settings from 24
variants on these same days, and the intervals do not allow for that choice. The
held-out run is the fair test.

What else the results say:

- **Price error is not the same as money.** The lowest mean absolute error of the
  24 variants was 41.0 NZD per MWh, and that model earned 61,491. The final model
  has 43.2 and earns 63,892. Against the operator forecast (42.7) its mean
  absolute error is slightly worse, its root mean squared error slightly better
  (93.3 against 94.8), and its ranking of the half hours within a day better
  (rank correlation 0.62 against 0.59).
- **The gain is concentrated.** The ten best days give 34% of the added revenue
  over the operator forecast.
- **The simple correction does not help.** It earns less than the forecast it
  corrects.
- **The margin over LightGBM is small:** 1,580, with an interval of 146 to 2,992.
- **The ridge penalty chosen is the largest I tried**, so a larger one might do
  better. I have left the list as it was.

The held-out period is shorter than the development period. If it behaved like
the development years, the interval over 699 days would be about 2,044 to 7,534
against the operator forecast and 6,128 to 12,160 against the corrected one. On
2024 alone the added revenue over the operator forecast was 3,763, with an
interval of -607 to 7,666, so a single year can fail to separate the two.

The same comparison under the other cases the plan names:

| Case | Final model | Operator | Corrected | Ceiling |
|---|---|---|---|---|
| Main: 2 MWh | 63,892 | 59,203 | 54,889 | 105,900 |
| 4 MWh | 100,074 | 94,571 | 87,806 | 162,442 |
| Cycling cost 10 NZD per MWh | 57,205 | 52,463 | 48,200 | 99,350 |
| Cycling cost 20 NZD per MWh | 50,636 | 46,053 | 41,976 | 93,098 |
| Prices known only 7 days back | 62,824 | 59,203 | 54,739 | 105,900 |

Full figures: [models](results/models_development.json),
[baselines](results/baselines_development.json). The rules, and what counts as
success on the held-out days, are in the
[evaluation plan](docs/evaluation_plan.md). Related studies are in the
[literature review](docs/literature_review.md).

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

To run the baselines and then the models on the development years:

```
uv run nz-battery baselines
uv run nz-battery models
```

The baselines take about 10 minutes and the models about half an hour on my
laptop. The model run saves each finished variant under `data/`, so an
interrupted run carries on where it stopped.

`uv run nz-battery score` rehearses the final scoring on 2024.

## Limits

One grid point and one battery so far. No reserve market income, no network
charges, no effect on prices and no battery wear beyond one cycle a day. Revenue
here is not profit. New Zealand is not a typical market, so I would not carry the
figures over to another one.

## Licence

Code: MIT, see [LICENSE](LICENSE). Data keeps its own licence, given above.
