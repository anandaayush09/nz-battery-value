# Report

What a better price forecast is worth to a grid battery in New Zealand, and
whether the best places for one stay the best. The [README](../README.md) has the
short version and the full tables. This report goes through the work in order:
why I did each step, what I did, what I found and what I take from it.

All revenue is NZD per MW per year for a battery of 1 MW unless a line says
otherwise. Revenue is not profit.

**Development years** are 2021 to 2024. I made every choice on them. The
**held-out days** are January 2025 to November 2026, which the models were scored
on once.

- [Phase 1: one grid point](#phase-1-one-grid-point)
- [2.1 Audit every grid point](#21-audit-every-grid-point)
- [2.2 The model at every grid point](#22-the-model-at-every-grid-point)
- [2.3 Does a ranking of grid points last?](#23-does-a-ranking-of-grid-points-last)
- [2.4 Which battery settings matter](#24-which-battery-settings-matter)
- [2.5 When to decide](#25-when-to-decide)
- [2.6 Tools](#26-tools)
- [2.7 Which engine for the forecast archive](#27-which-engine-for-the-forecast-archive)
- [2.8 Trying to improve the forecast](#28-trying-to-improve-the-forecast)
- [Final results](#final-results)
- [Conclusion](#conclusion)
- [Appendix: how the work was checked](#appendix-how-the-work-was-checked)

## Phase 1: one grid point

```mermaid
flowchart TD
    A[Prices and operator forecasts from EMI] --> B[Checked and saved as Parquet]
    B --> C[Forecast of tomorrow's 48 prices]
    C --> D[Linear program plans charge and discharge]
    D --> E[Plan paid at the actual prices]
    B --> F[Lock on days from 2025]
    G[Evaluation plan, frozen and tagged] --> F
    F --> H[One scored run on the held-out days]
    E --> H
```

**Why this step.** The system operator publishes its own price forecast for free.
A forecast of mine is only worth something if a battery planned on it earns more.

**What I did.** I took one grid point, OTA2201 in Auckland, and a 1 MW / 2 MWh
battery too small to move prices. The plan for a day is fixed at 15:00 the day
before. Before building any model I wrote down the baselines, the measures and
what would count as success, and froze that as the
[evaluation plan](evaluation_plan.md). I then built four simple baselines and two
kinds of model (ridge regression and LightGBM), each with and without the
operator forecast as an input, tried 24 variants on the development years, and
scored the chosen ones once on 699 held-out days.

![Price by time of day at OTA2201](figures/price_shape.png)

A battery earns from the gap between cheap and dear half hours. The typical day
has a morning and an evening rise, and the spread between days is far wider than
the shape of the middle day. In 2022 and 2024, one day in ten was below 20 NZD
per MWh at every time of day.

**What I found.**

![Revenue on the held-out days](figures/held_out_revenue.png)

![What the final model adds](figures/held_out_added.png)

The final model, ridge with the operator forecast as an input, earned 42,352. That
is 3,080 more than the operator forecast (95% interval 932 to 5,665) and 4,049
more than a corrected version of it (1,979 to 6,513). The perfect plan, made with
the actual prices, would have earned 81,225.

![Running total of the gain](figures/held_out_cumulative.png)

The gain is uneven. Ten days give 72% of the gain over the operator forecast, and
on 357 of 699 days the model was ahead while on 339 it was behind. On most
measures of forecast error the model is worse than the operator's forecast.

I also cut the held-out result by year and by season. These cuts were not in the
plan, and I made them after the run; `docs/make_figures.py` prints them.

| Held-out days | Days | Final model | Operator | Added |
|---|---|---|---|---|
| 2025 | 365 | 43,123 | 38,992 | 4,131 |
| 2026, to November | 334 | 41,509 | 39,577 | 1,932 |
| Summer (December to February) | 149 | 34,902 | 33,075 | 1,827 |
| Autumn (March to May) | 184 | 34,705 | 28,376 | 6,329 |
| Winter (June to August) | 184 | 52,220 | 48,265 | 3,955 |
| Spring (September to November) | 182 | 46,205 | 46,268 | -63 |

In spring the model added nothing. The worst single day against the operator
forecast was 24 February 2025, when it earned 616 NZD less; the best was
21 July 2025, when it earned 1,124 more.

**What I understand from it.** A forecast can be worse by the usual error
measures and still earn more, because the battery only cares about picking the
right half hours. The margin is real under the test I fixed beforehand, but small
and resting on few days, so I would not promise it for any particular month.

## 2.1 Audit every grid point

**Why this step.** Before repeating anything at other grid points I needed to know
which of them have a full history.

**What I did.** I counted, for every grid point, the half hours present from
21 October 2018 to 30 November 2026, and compared the daily price range in the
years before and after the market moved to real-time pricing on 1 November 2022.
The count uses no price or forecast. Sources, units and time handling are in the
[data card](data_card.md).

**What I found.** 257 grid points appear. 232 have every half hour, 14 start
later, 11 stop earlier and 15 have gaps. At the median grid point the average
daily range was 19% larger in the year after the change than in the year before.

**What I understand from it.** The 232 complete points are what the later steps
use, so a point that opened or closed is not judged. I do not put the wider range
down to real-time pricing: other things differed between those two years.

## 2.2 The model at every grid point

**Why this step.** One grid point could be a lucky one.

**What I did.** I took the model and settings chosen at OTA2201, fitted it again
at each of the 232 points on that point's own prices, and compared it with the
operator forecast there, on the development years. I also fitted one ridge model
shared by all points.

**What I found.**

![What the model adds at each grid point](figures/spread.png)

The model earned more than the operator forecast at 229 of 232 points, by 3,400
on average (95% interval 1,746 to 5,055). The values fall into two groups with
few points between 2,500 and 3,000; I have not looked at why. The shared model
earned less than the separate ones at every point, by 2,057 on average (95%
interval 1,327 to 2,820).

**What I understand from it.** The result at OTA2201 was not peculiar to that
point. The shared model has no input telling it which point it is looking at,
which may be why it loses; I have not tested that. These are development years
with settings chosen at one of the points, so this is not a second held-out test.

## 2.3 Does a ranking of grid points last?

**Why this step.** Someone choosing where to put a battery only has last year's
figures.

**What I did.** For each year from 2019 to 2026 I computed what a battery would
earn at each of the 232 points, planned once with the actual prices and once with
the operator forecast. No model of mine is used.

**What I found.**

![Revenue lost by picking last year's best](figures/ranking.png)

Picking last year's best point lost, on average, 2.4% of that year's best revenue
with actual prices and 4.9% with the operator forecast. The median point lost 21%
and 29%. The worst year for the pick was 2025 with the operator forecast, at
18.8%. Keeping one point per site gives much the same figures.

**What I understand from it.** The order of grid points is far steadier than I
would have guessed from how much revenue itself changes from year to year. It is
not a siting recommendation: it leaves out land, connection cost and room on the
network, and small points are where the assumption that a battery does not move
prices is weakest.

## 2.4 Which battery settings matter

**Why this step.** Efficiency, size and wear cost are assumptions, and I wanted to
know which of them the answers depend on.

**What I did.** At OTA2201 I ran every combination of five efficiencies (0.75 to
0.95), four energy sizes (1 to 4 MWh at 1 MW) and five cycling costs (0 to 40 NZD
per MWh): 100 runs on the development years. With so few settings I could run the
whole grid and compute Sobol indices exactly, with no random sampling.

**What I found.**

![Sobol indices](figures/sensitivity.png)

The model earned more than the operator forecast in all 100. Energy size drives
revenue most. The share of the perfect plan that the model reaches hardly depends
on size, and mostly on cycling cost and efficiency.

**What I understand from it.** The sign of the result does not depend on the
battery settings in these ranges. The cycling cost values have no source, so the
revenue levels carry that uncertainty. The ranges are my own choice and the
indices would change with them.

## 2.5 When to decide

**Why this step.** Fixing the plan at 15:00 the day before is a rule I chose. A
later plan uses newer operator forecasts.

**What I did.** I moved the newest forecast used to 12:30, 18:30 and 23:30, with
the model fitted again on each. I also re-planned the rest of the day each time a
newer operator run appeared. I added 23:30 after seeing the first re-planning
result, to separate what the evening runs add from what re-planning adds.

**What I found.**

![Revenue by decision time](figures/timing.png)

Waiting to 18:30 added 3,281 for the operator forecast (95% interval 1,676 to
4,934) and much less for the model. Re-planning during the day earned 60,881,
which is 1,337 less than one plan from the 23:30 forecasts, with an interval
(-3,513 to 765) too wide to call them different.

**What I understand from it.** Most of what later information offers is already
there the evening before. A run says nothing about the next four hours or so,
which may be why re-planning does not help; I have not tested that.

## 2.6 Tools

**Why this step.** Someone else should be able to run this.

**What I did.** One command line program, `nz-battery`, covers the download, the
checks, the baselines, the models and every study. Tests, lint and type checks
run in CI on each push. A Docker image holds the environment.

**What I found.** From a clean clone, before the further studies were added,
the dependencies installed from the lock file and the tests passed, and the
baselines rerun in the Docker image matched the saved results exactly. The longer
studies save their progress and carry on after an interruption.

**What I understand from it.** The held-out run cannot be repeated by command,
on purpose. To check its figures, each day's revenue is in
[holdout.json](../results/holdout.json).

## 2.7 Which engine for the forecast archive

**Why this step.** The full forecast archive is 409 million rows, more than a
laptop can load at once.

**What I did.** One question, asked of pandas, Polars, DuckDB and Spark: join
every forecast to the price that happened and group the errors by hours ahead.
Five sizes from 1 to 72 months, three runs each, 3 GB of memory per container.

**What I found.**

![Time by engine and size](figures/engines.png)

DuckDB was quickest and used least memory at every size. Spark took about 38 times
as long as DuckDB at 36 months and did not finish 72 months in 30 minutes. pandas
ran out of memory from 12 months.

**What I understand from it.** On one machine with this job, Spark's overhead is
not repaid. The test says nothing about a cluster, which is what Spark is for, and
the laptop was busy, so the times are rough.

## 2.8 Trying to improve the forecast

**Why this step.** After the held-out run I wanted to know whether the forecast
could be better, using only the development years.

**What I did.** I tried three ideas that need no new data (mixing my model and the
operator forecast by time of day, showing the model the shape of the whole day, and
planning over several possible futures), five groups of new information (prices at
two other grid points, public holidays, morning changes in the operator forecast,
weather and lake levels), an average of two model types with a search of LightGBM
settings, and small neural networks with more days, more grid points and a loss that
counts how well each day's half hours are ordered. The tables are in the
[README](../README.md#trying-to-improve-the-forecast).

**What I found.** None beat the published model by a margin I would call proven. The
shape of the day looked like a gain only because I had raised the ridge penalty with
it. A stronger penalty alone adds 1,622 NZD per MW per year (95% interval 746 to
2,584), and the ridge and LightGBM average adds 2,271 (939 to 3,889), but I found
that average after seeing the results. Every neural network earned less than the
published model, by 7,552 to 14,766 in the judged years. More days beyond half of
them, or more grid points, did not close the gap. Training on the order of each day's
half hours earned 4,090 more than the same network without it, and with a larger
weight, chosen after seeing results, a one-point network drew level with the
published model (287 ahead, interval -3,479 to 4,725) without beating it or the
average.

**What I understand from it.** These years have been used before, so any gain is
optimistic and the model stays as it is until a test on new days. The networks had the
lowest price error and still earned less; I think the order of the hours matters more
than the size of each price error, and the last study fits that, but I have not tested
it further.

## Final results

| Question | Answer | How far to trust it |
|---|---|---|
| Does my forecast earn more than the operator's? | Yes: 3,080 more on 699 held-out days (932 to 5,665) | one grid point, one battery, few days carry it |
| Does it hold at other grid points? | at 229 of 232 | development years only |
| Does a ranking of grid points last? | mostly: last year's best loses 2.4% to 4.9% on average | seven pairs of years, no intervals |
| Which settings matter? | energy size for revenue, cycling cost and efficiency for share of the ceiling | chosen ranges, one grid point |
| Is it worth deciding later? | it helps the operator forecast more than my model | development years, one grid point |
| Does anything improve the forecast? | no gain I would call proven | development years, several ideas chosen after seeing results |

## Conclusion

A small model that takes the operator's forecast as an input can plan a battery
slightly better than the forecast alone. The gain on unseen days was positive but
narrower than on the years I used to choose the model. Where the battery sits
matters more than which of these forecasts it uses: the median grid point earns
about a fifth less than the best with perfect knowledge of prices, while the gap
between my model and the operator forecast at OTA2201 is under a tenth of what
either earns.

Limits and what I would do next are in
[LIMITATIONS_AND_FUTURE_SCOPE.md](../LIMITATIONS_AND_FUTURE_SCOPE.md).

## Appendix: how the work was checked

- **The held-out lock.** Code refuses to read days from 2025 except to the
  scoring run of the tagged plan and, after it, to the ranking. The scoring run
  refuses to run twice. Tests cover both.
- **No later information.** Tests replace everything after the decision time with
  other values and check that no input changes, and plant a cheating input to show
  the check catches it.
- **The planner.** Hand-worked cases, and a test that no plan beats the one made
  with the actual prices.
- **One error found on the way.** Three days of August 2020 store their forecast
  runs compressed, and I was skipping them as missing. A look at the raw files
  showed it; it was fixed before any model was scored, and a test covers it.
- **Engines.** All four had to give the same answer at each size.
- **Not checked.** The held-out figures have not been recomputed from a second
  implementation, and I have not verified when prices were published before
  November 2022.
