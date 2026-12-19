# nz-battery-value

How much more money can a grid battery make with a better price forecast than
the one the system operator already publishes for free? And if I pick a
location on last year's ranking, how much do I lose this year?

I study both questions on New Zealand's half-hourly nodal electricity prices.

## Status

Both questions have an answer, each with limits.

1. On 699 held-out days, January 2025 to November 2026, scored once, my final
   model earned more than both the operator's forecast and a corrected version of
   it, at one grid point. The margin is modest and rests on a few days.
2. Across 232 grid points, the ranking for battery revenue mostly held from one
   year to the next. Picking last year's best lost, on average, 2.4% of the best
   revenue with actual prices and 4.9% with the operator forecast, against 21%
   and 29% for the median grid point.

## Results on the held-out days

A 1 MW / 2 MWh battery at OTA2201. Revenue is NZD per MW per year. The last
column is what the final model earns over that method, with a 95% interval.

| Forecast used to plan the day | Revenue | Share of ceiling | Final model adds |
|---|---|---|---|
| Ceiling: the actual prices, not achievable | 81,225 | 100% | |
| Ridge with the operator forecast (final model) | 42,352 | 52.1% | |
| LightGBM with the operator forecast | 40,760 | 50.2% | 1,592 (263 to 3,066) |
| Operator forecast as published | 39,272 | 48.3% | 3,080 (932 to 5,665) |
| Corrected operator forecast | 38,303 | 47.2% | 4,049 (1,979 to 6,513) |
| Ridge without the operator forecast | 36,024 | 44.4% | 6,328 (3,233 to 10,119) |
| LightGBM without it | 34,488 | 42.5% | 7,863 (5,415 to 10,715) |
| Typical day | 30,946 | 38.1% | 11,405 (7,976 to 15,762) |
| Last week | 20,623 | 25.4% | 21,728 (18,304 to 25,691) |

The plan's test is met: the intervals against the operator forecast and the
corrected one are both above zero. In the words fixed beforehand, the model adds
value beyond the published forecast and a simple correction of it. With 14 and 28
day blocks the lower ends stay above zero, and the Diebold-Mariano p-values are
0.011 against the operator forecast and 0.0005 against the corrected one.

**The result is narrow. Read it with these points.**

- **A typical day is a toss-up.** The final model earned more than the operator
  forecast on 357 days, less on 339 and the same on 3. The median daily
  difference is 0.60 NZD.
- **A few days carry it.** The ten best days give 72% of the added revenue over
  the operator forecast, and 49% over the corrected one. Two days, 21 July and
  8 December 2025, give over a third of the first. The counts of days and the two
  dates are a look I took after the run; the plan did not ask for them.
- **On most forecast measures it is worse than the operator's.**

  | Measure | Final model | Operator forecast |
  |---|---|---|
  | Mean absolute error, NZD per MWh | 34.7 | 32.1 |
  | Root mean squared error, NZD per MWh | 67.3 | 71.1 |
  | Rank correlation within a day | 0.54 | 0.56 |
  | Four cheapest half hours found | 29% | 36% |
  | Four dearest half hours found | 33% | 34% |

- **The gain is smaller than on the development years**, 3,080 against 4,689. It
  was positive in both years: 4,131 in 2025 and 1,932 in the 334 days of 2026.

From the development days I had expected an interval of about 2,044 to 7,534
against the operator forecast over 699 days. It came out at 932 to 5,665.

The other cases the plan names, on the held-out days. I did not compute intervals
for these.

| Case | Final model | Operator | Corrected | Ceiling |
|---|---|---|---|---|
| Main: 2 MWh | 42,352 | 39,272 | 38,303 | 81,225 |
| 4 MWh | 67,568 | 65,722 | 61,715 | 127,496 |
| Cycling cost 10 NZD per MWh | 35,833 | 32,930 | 32,016 | 74,830 |
| Cycling cost 20 NZD per MWh | 29,208 | 27,126 | 26,288 | 68,798 |
| Prices known only 7 days back | 40,913 | 39,272 | 38,511 | 81,225 |

Full figures, including each day's revenue: [holdout](results/holdout.json).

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
held-out figures above are the fair test.

What else the results say:

- **Price error is not the same as money.** The lowest mean absolute error of the
  24 variants was 41.0 NZD per MWh, and that model earned 61,491. The final model
  has 43.2 and earns 63,892. Against the operator forecast (42.7) its mean
  absolute error is slightly worse, its root mean squared error slightly better
  (93.3 against 94.8), and its ranking of the half hours within a day better
  (rank correlation 0.62 against 0.59). That last point did not hold on the
  held-out days.
- **The gain is concentrated.** The ten best days give 34% of the added revenue
  over the operator forecast.
- **The simple correction does not help.** It earns less than the forecast it
  corrects.
- **The margin over LightGBM is small:** 1,580, with an interval of 146 to 2,992.
- **The ridge penalty chosen is the largest I tried**, so a larger one might do
  better. I have left the list as it was.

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

## Ranking grid points

The same 1 MW / 2 MWh battery at each of the 232 grid points that have every half
hour from 2019 to November 2026. Each day is planned twice, with the actual
prices (the ceiling) and with the operator forecast, and paid at actual prices.
No model of mine is used. All points are compared on the same 2,880 days; 11 days
without a complete operator forecast are not counted. These figures describe the
past; there was no pass mark.

Each figure compares one year with the next. The mean of the seven pairs of years
is given, with the smallest and largest in brackets.

| Measure | Actual prices | Operator forecast |
|---|---|---|
| Top tenth (24 points) still in the top tenth a year later | 88% (83 to 92) | 89% (83 to 96) |
| Rank correlation between the two years | 0.94 (0.90 to 0.98) | 0.97 (0.95 to 0.98) |
| Lost by picking last year's best, share of this year's best | 2.4% (0 to 7.9) | 4.9% (0 to 18.8) |
| Lost by the median grid point, the same share | 21% (16 to 31) | 29% (23 to 46) |

By luck alone about a tenth of the top tenth would stay. The largest loss, 18.8%,
was in 2025 with the operator forecast, about 10,200 NZD per MW.

Neighbouring points move together, so I repeated it with one point for each of
162 sites. Little changes: 88% and 94% of the top tenth stay (actual prices, then
operator forecast), rank correlation is 0.95 and 0.97, and last year's best loses
the same 2.4% and 4.9%.

Revenue in NZD per MW per year. 2026 is January to November.

| Year | Best point, actual prices | Median point | Best point, operator forecast | Median point |
|---|---|---|---|---|
| 2019 | FHL0331: 113,292 | 67,332 | KOE1101: 40,134 | 25,020 |
| 2020 | KOE1101: 96,535 | 79,450 | KOE1101: 55,587 | 40,853 |
| 2021 | FHL0331: 122,643 | 97,475 | KOE1101: 69,032 | 51,062 |
| 2022 | MTO0331: 97,727 | 80,511 | MTO0331: 57,755 | 43,768 |
| 2023 | WEL0331: 116,821 | 94,682 | WEL0331: 68,174 | 52,286 |
| 2024 | FHL0331: 142,091 | 107,933 | MTO0331: 76,066 | 52,414 |
| 2025 | FHL0331: 113,623 | 78,874 | FHL0331: 54,077 | 29,287 |
| 2026 | FHL0331: 79,530 | 66,626 | KOE1101: 44,003 | 33,211 |

**A high ceiling is not the same as a dependable lead.** This is a look I took
after the run; the plan did not ask for it. FHL0331 has the highest ceiling in
five of the eight years, but the ten best days give 46% of what it earns above
the median point, and with the operator forecast its place runs from 1st to 54th.
KOE1101, MTO0331 and WEL0331 lead more evenly: their ten best days give 5 to 8%,
and they stay in the first six in every year under both measures. OTA2201, the
point used for the first question, is between 31st and 42nd in every year.

I have not tested why the order lasts. A point's fixed place in the network is one
possible reason.

At OTA2201 they match the first question: the held-out days one by one, and the
2021 to 2024 averages. Every grid point's yearly revenue is in
[ranking](results/ranking.json).

## Approach

1. One grid point first (OTA2201, Auckland), with a 1 MW / 2 MWh battery that
   is too small to move prices.
2. A linear program chooses when to charge and discharge. The ceiling is the
   same program run with perfect knowledge of prices.
3. My forecasts are compared with simple baselines and with the operator's
   published forecast, using only information available at decision time.
4. The last stretch of data is held out and scored once.
5. Then the ceiling and the operator forecast at every grid point with complete
   history, to see whether the ranking lasts.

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

To rank every grid point, from a checkout with no uncommitted changes:

```
uv run nz-battery rank
```

It takes about half an hour on my laptop with three processes (`--workers`
changes that) and carries on after an interruption.

`uv run nz-battery score` rehearses the final scoring on 2024. The held-out run
(`score --held-out`) has been made, and the command refuses to make it again.

## Limits

One battery and one planning rule. No reserve market income, no network or
connection charges, no effect on prices and no battery wear beyond one cycle a
day. Revenue here is not profit. New Zealand is not a typical market, so I would
not carry the figures over to another one.

The forecasting models were tried at one grid point only. For the ranking also:

- **It is not a siting recommendation.** Costs of land and connection, and
  whether a point has room for a battery, are not considered.
- **Small grid points are the least safe case.** The battery is assumed not to
  move prices. Several of the leading points are 33 kV, where that is easier to
  doubt.
- **Only points with complete history are ranked.** Those that opened or closed
  are left out.
- **There are only seven pairs of years**, and one site per point does not remove
  the likeness between nearby sites. I give no intervals.
- **One battery size.** A 4 MWh battery might rank points differently.

## Licence

Code: MIT, see [LICENSE](LICENSE). Data keeps its own licence, given above.
