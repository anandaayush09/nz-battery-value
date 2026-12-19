# nz-battery-value

How much more money can a grid battery make with a better price forecast than
the one the system operator already publishes for free? And if I pick a
location on last year's ranking, how much do I lose this year?

I study both questions on New Zealand's half-hourly nodal electricity prices.

**In short:** on 699 held-out days my model earned 3,080 NZD per MW per year more
than the operator's forecast (95% interval 932 to 5,665), for a 1 MW / 2 MWh
battery. The gain is narrow: ten days give 72% of it.

![Revenue on the held-out days](docs/figures/held_out_revenue.png)

The work step by step, with figures, is in the [report](docs/report.md). See also
the [model card](docs/model_card.md), [data card](docs/data_card.md),
[architecture](docs/architecture.md),
[limitations and future scope](LIMITATIONS_AND_FUTURE_SCOPE.md),
[evaluation plan](docs/evaluation_plan.md) and
[literature review](docs/literature_review.md).

## Status

Both questions have an answer, each with limits.

1. On 699 held-out days, January 2025 to November 2026, scored once, my final
   model earned more than both the operator's forecast and a corrected version of
   it, at one grid point. The margin is modest and rests on a few days.
2. Across 232 grid points, the ranking for battery revenue mostly held from one
   year to the next. Picking last year's best lost, on average, 2.4% of the best
   revenue with actual prices and 4.9% with the operator forecast, against 21%
   and 29% for the median grid point.

Further checks on the development years, including the final model at every grid
point, are [further down](#other-grid-points-and-other-batteries).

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

## Other grid points and other batteries

These use the development years, 2021 to 2024, so read them as I read the other
development figures: they are not a fresh test.

**The final model at all 232 grid points.** I took the model and settings chosen
at OTA2201, fitted it afresh at each point on that point's prices, and compared it
with the operator forecast there. Nothing was chosen again. It earned more than
the operator forecast at 229 points (159 of 162 with one point for each site).
Revenue is NZD per MW per year, on the 1,450 days that all points share.

| Added over the operator forecast | NZD per MW per year |
|---|---|
| Mean over grid points | 3,400 (95% interval 1,746 to 5,055) |
| Median grid point | 3,881 |
| Middle half of grid points | 2,085 to 4,670 |
| Weakest and strongest | -209 and 5,419 |

The interval resamples days of the average over points, because neighbouring
points move together and are not separate evidence. Full figures:
[spread](results/spread_development.json).

**One model for all points, or one for each.** I also fitted a single ridge model,
with the same inputs and penalty, on all 232 points together. It earned less than
the separate models at every point.

| Shared model minus | Earns more at | Mean, NZD per MW per year |
|---|---|---|
| Each point's own model | 0 of 232 | -2,057 (95% interval -2,820 to -1,327) |
| Operator forecast | 188 of 232 | 1,343 (95% interval -298 to 3,040) |

The shared model has no input that says which grid point it is looking at, which
I think is why it loses, though I have not tested that. It also sets its price
scaling once, from OTA2201 before 2021; on a single point that alone cost less
than 200 NZD per MW per year. Full figures:
[shared](results/shared_development.json).

**The battery settings.** At OTA2201 I ran all 100 combinations of round trip
efficiency (0.75 to 0.95), energy (1 to 4 MWh, at 1 MW) and cycling cost (0 to 40
NZD per MWh). The forecasts stay the same; only the daily plans change.

| NZD per MW per year | Lowest | Median | Highest |
|---|---|---|---|
| Final model | 17,514 | 51,632 | 124,890 |
| Operator forecast | 15,451 | 49,241 | 119,286 |
| Final model minus operator | 1,783 | 3,870 | 5,774 |

The model earned more than the operator forecast in all 100. The table below
shares the variation between the three settings (Sobol indices: first order, then
total, which includes what a setting does together with the others).

| Outcome | Energy | Cycling cost | Efficiency |
|---|---|---|---|
| Final model revenue | 0.53, 0.60 | 0.22, 0.26 | 0.18, 0.21 |
| Final model minus operator | 0.44, 0.54 | 0.33, 0.46 | 0.08, 0.16 |
| Share of ceiling | 0.03, 0.04 | 0.56, 0.57 | 0.40, 0.41 |

A larger battery earns more but takes about the same share of the ceiling. The
indices depend on the ranges, which are my own choice. Full figures:
[sensitivity](results/sensitivity_development.json).

**When the plan is made.** At OTA2201, on the 1,427 days that have every
forecast needed. A plan made later uses a newer operator run, and my model is
fitted afresh on that run.

| Plan made from the newest run stamped by | Operator forecast | Final model |
|---|---|---|
| 12:30 the day before | 59,803 | 63,409 |
| 14:30, the study's choice | 59,478 | 64,216 |
| 18:30 | 62,760 | 64,995 |
| 23:30 | 62,219 | 65,044 |

Waiting helped the operator forecast more than it helped the model: at 18:30 it
earned 3,281 more than at 14:30 (95% interval 1,676 to 4,934).

I also re-planned the rest of the day each time a newer operator run appeared.
**That did not help.** It earned 60,881, which is 1,337 less than one plan from the
23:30 forecasts, with an interval (-3,513 to 765) too wide to call them
different. It gives the same result from either starting plan, because the
evening runs already replace the whole forecast. A run says nothing about the next
four hours or so, so each new plan compares newer prices with older ones. That may
be why, but I have not tested it. Full figures:
[timing](results/timing_development.json).

**Which grid points have a full history.** The price files hold 257 grid points
from 21 October 2018 to 30 November 2026. 232 have every half hour, 14 start
later, 11 stop earlier and 15 have gaps (one point can be in more than one of
these). At the median grid point, the average daily gap between the highest and
lowest price was 19% larger in the year after real-time pricing began (1 November
2022) than in the year before. Other things differed between those years too, so I
do not put it down to the pricing change. Full figures:
[nodes](results/nodes.json).

## Which engine for the forecast archive

The largest data here is the forecast archive: every run for every grid point
from 2019 to 2024, 409 million rows, about 1 GB as Parquet. I compared pandas,
Polars, DuckDB and Spark (through PySpark) on it with one question: how large is the operator's price error, by the number
of hours between a forecast run and delivery? Each engine joins every forecast to
the price that happened and groups by hours ahead.

Median seconds of three runs, with the peak memory of the worst run in brackets:

| Months | Rows joined | DuckDB | Polars | Spark | pandas |
| --- | --- | --- | --- | --- | --- |
| 1 | 5.9 million | 0.9 (0.1 GB) | 2.1 (0.3 GB) | 44 (1.7 GB) | 13 (1.0 GB) |
| 3 | 17 million | 1.5 (0.2 GB) | 3.8 (0.5 GB) | 67 (1.7 GB) | 58 (2.1 GB) |
| 12 | 69 million | 7.9 (0.5 GB) | 12 (1.1 GB) | 338 (2.6 GB) | out of memory |
| 36 | 205 million | 23 (1.0 GB) | 46 (1.6 GB) | 862 (2.6 GB) | out of memory |
| 72 | 409 million | 396 (2.2 GB) | 609 (2.4 GB) | over 30 minutes | out of memory |

DuckDB had the lowest median time and the lowest peak memory at every size. On
one machine, Spark never paid for itself here: at 36 months it took about 38
times as long as DuckDB. All engines that finished gave the same answer at each
size. From 36 to 72 months DuckDB's time grew far more than the data did. My
guess is that the join no longer fitted in memory, but I did not check.

What these numbers are and are not:

- One laptop with 8 GB of memory that was busy and short of it. Each run had its
  own container, limited to 3 GB with no swap, on 8 virtual CPUs.
- The times are noisy. At 72 months Polars took between 396 and 898 seconds.
- A time covers loading the library, starting Java for Spark, reading, joining
  and grouping.
- DuckDB and Spark were each told to use up to 2 GB. Spark ran in local mode
  with 64 shuffle partitions and no other tuning. pandas loaded everything at
  once, with no chunking.
- Spark is built to spread work over many machines. This test has one, so it
  says nothing about how Spark does on a cluster.
- Versions: DuckDB 2.0.1, Polars 2.2.0, PySpark 4.3.0 on Java 21, pandas 3.1.2.
- Delivery time is an hour out on the two clock-change days of each year. This
  is a test of the engines, not one of the studies of prices.

The full figures are in `results/engines.json`.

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

## Project stages

| Stage | What works | Where |
|---|---|---|
| Plan frozen before any model | the questions, rules and meaning of success | tag `evaluation-frozen` |
| Phase 1 | one grid point: data, baselines, models, the one held-out run | [report](docs/report.md#phase-1-one-grid-point) |
| Phase 2 | every grid point, ranking, battery settings, decision time, tools, engine comparison | [report](docs/report.md#21-audit-every-grid-point) |

## Repository map

| Path | What is there |
|---|---|
| `src/nz_battery/` | the package and its command line |
| `tests/` | tests |
| `results/` | the figures behind every table, as JSON |
| `docs/` | report, cards, plan, review, figures and the script that draws them |
| `bench/` | the engine comparison and its image |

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

The further studies on the development years:

```
uv run nz-battery spread
uv run nz-battery sensitivity
uv run nz-battery nodes
uv run nz-battery timing
uv run nz-battery shared
```

`spread` takes over an hour on my laptop with two processes and carries on after
an interruption.

To redraw the figures from `results/` (the price figure also needs the data):

```
uv run --group figures python docs/make_figures.py
```

`uv run nz-battery score` rehearses the final scoring on 2024. The held-out run
(`score --held-out`) has been made, and the command refuses to make it again.

### With Docker

The image holds only the environment. Your checkout, with its `data/` folder, is
mounted into it, so clone the repository first; the tags come with the clone and
the held-out lock needs them.

```
docker build -t nz-battery-env .
docker run --rm -v "${PWD}:/app" nz-battery-env pytest
docker run --rm -v "${PWD}:/app" nz-battery-env nz-battery baselines
```

The same `nz-battery` commands as above work after the image name. These lines
suit PowerShell and Linux or macOS shells.

### The engine comparison

This needs Docker and the downloaded data. It has its own image, because Spark
needs Java.

```
docker build -t nz-battery-bench bench
uv run python bench/build.py
uv run python bench/run.py
```

`build.py` writes about 1 GB of Parquet under `data/bench/`. `run.py` copies it
into a Docker volume, so that reading through the Windows file share is not what
gets timed, and then takes a few hours.

## Limits

One battery and one planning rule. No reserve market income, no network or
connection charges, no effect on prices and no battery wear beyond one cycle a
day. Revenue here is not profit. New Zealand is not a typical market, so I would
not carry the figures over to another one.

The forecasting models and their settings were chosen at one grid point only. The
runs at other grid points and the further studies use the development years, so
none of them is a fresh test. For the ranking also:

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

## Credits

Data: the Electricity Authority (New Zealand). Built with Polars, DuckDB, SciPy
with HiGHS, scikit-learn and LightGBM. Studies I drew on are in the
[literature review](docs/literature_review.md). To cite this work, see
[CITATION.cff](CITATION.cff).

## Licence

Code: MIT, see [LICENSE](LICENSE). Data keeps its own licence, given above.
