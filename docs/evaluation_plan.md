# Evaluation plan

**Status: frozen on 18 December 2026, tag `evaluation-frozen`. No model had been
built or scored.**

I fix the questions, the rules and the meaning of success here, before any
results. Once frozen (tag `evaluation-frozen`), any change is listed at the end
with its date and reason.

## Questions

1. Does a battery planned on my price forecast earn more than one planned on the
   forecast the system operator publishes?
2. Do grid points keep their ranking for battery revenue from one year to the
   next?

Question 1 is answered first, at one grid point: `OTA2201` (Otahuhu, Auckland).

## The battery and the money

| Item | Value | Basis |
|---|---|---|
| Power | 1 MW | chosen so results read per MW |
| Stored energy | 2 MWh; 4 MWh reported separately | chosen |
| Round-trip efficiency | 85%, split evenly between charging and discharging | [NREL ATB 2024](https://atb.nlr.gov/electricity/2024/utility-scale_battery_storage) |
| Cycling | one full cycle a day: at most the stored energy (2 or 4 MWh) taken out of store | the same page assumes about one cycle a day |
| Cycling cost | zero; 10 and 20 NZD per MWh sent out as a check | placeholders, no source |
| Start and end of day | empty | chosen |

The battery is too small to move prices. Each half hour it earns the final price
at the grid point times what it sends out, less what it takes in. It never
charges and discharges in the same half hour.

## Timing and what is known

The plan for a day is fixed at **15:00 the day before** and not changed.

| Input | Rule |
|---|---|
| Operator forecast | newest run stamped 14:30 or earlier the day before |
| Past prices | up to the end of two days before delivery |
| Calendar | known in advance |

New Zealand has no day-ahead auction. Fixing the plan a day ahead is my rule, not
the market's.

**The weak point is past prices.** The publisher posts an interim price file the
morning after trading and a final file later. In the file listing on 18 December
2026, the interim file for 17 December was stamped 07:05 on 18 December, while
final files from October to December appeared two to five days after trading.
So two days back was available at decision time, but as interim values, and I
use final values. I cannot measure the difference or check earlier years. As a
check, everything is repeated using prices only up to seven days back.

## Periods

| Period | Delivery days | Use |
|---|---|---|
| Training start | from 21 October 2018 | fitting only |
| Development | 2021 to 2024 | all choices |
| Held out | 1 January 2025 to 30 November 2026 (699 days) | scored once |

Models are refitted on the first day of each month on everything known by then.
This continues through the held-out period by the same rule, with no choice
changed.

A day without a complete operator forecast at the grid point is dropped for
every method. At `OTA2201` that is 10 of 1,461 development days (22 March 2021,
27 October 2021, 24 August 2022, 23 to 27 February 2023, 27 October 2023 and
11 August 2024) and no held-out day. Clock-change days stay in. Where a rule
copies a value from another day it matches local clock time; a repeated hour
gets the same value twice.

## What is compared

Every method produces one price forecast per half hour. The same optimiser turns
each forecast into a plan, and every plan is paid at actual prices.

| Name | Forecast used |
|---|---|
| Ceiling | the actual prices (not achievable) |
| Last week | prices of the same weekday one week earlier |
| Typical day | median price of each half hour over the last 28 known days |
| Operator | the operator forecast as published |
| Corrected operator | operator forecast plus the median of (actual minus forecast) for that half hour over the last 28 known days |
| Models | ridge regression and LightGBM, each with and without the operator forecast as an input |

Models may use only the inputs in the timing table. Settings and features are
chosen on development days, and the number of variants tried is reported. The
**final model** is the one of the four that earns most on development days with
the 2 MWh battery.

## Measures

- **Revenue** in NZD per MW per year, and as a share of the ceiling.
- **Added revenue** of the final model over each other method.
- **Forecast error:** mean absolute and root mean squared error.
- **Shape of the day:** rank correlation within each day, and how many of the
  four cheapest and four dearest half hours are found.
- **Concentration:** how much of the added revenue comes from the ten best days.

## What counts as success

On the held-out days, at 2 MWh, the final model earns more than **both** the
operator forecast and the corrected operator forecast, and both 95% intervals for
the difference are above zero.

The interval comes from a paired block bootstrap on daily revenue differences:
7-day blocks, 10,000 resamples, fixed seed. I also report 14 and 28 day blocks
and a Diebold-Mariano test, which do not change the verdict. Both comparisons
must pass, so no correction for two tests is applied.

| Outcome | What I will say |
|---|---|
| beats both | the model adds value beyond the published forecast and a simple correction of it |
| beats the operator forecast only | I could not show that it does better than a simple correction |
| beats the corrected forecast only | I could not show that it does better than the published forecast |
| beats neither | I could not show that my models add value |

Before the held-out run I report, from development days, how wide the interval is
likely to be for 699 days, so a null result can be read properly.

## The held-out run

- One command scores it once and records the code version and data checksums.
- Code refuses held-out prices and forecasts before the plan is frozen, and
  outside that command. The refusal is built; the command comes later.
- A bug found afterwards is fixed in the open: both results stay in the report.

What I already know about the period: counts of rows, half hours and grid points,
and file dates; one price seen while checking the file layout; and a
[public study](https://github.com/Dev-Tiwari06/nz-battery-arbitrage) reporting
results for July 2025 to June 2026 at another grid point.

## Ranking grid points

Done after question 1, with no further tuning on held-out days.

- Grid points with complete history; yearly revenue for 2019 to 2026 (2026 runs
  to November), under the ceiling and under the operator forecast.
- **Persistence:** share of one year's top tenth still in the top tenth the next
  year, and rank correlation between years.
- **Regret:** revenue lost in a year by picking the previous year's best grid
  point, as a share of that year's best.
- Repeated with one grid point per site, since neighbours move together.

These are descriptive. There is no pass mark.

## Limits

One battery, one planning rule, no reserve market income, no network charges, no
losses beyond the round trip, no effect on prices, no battery wear beyond the
daily cap. Revenue here is not profit.

## Changes after freezing

**18 December 2026, details the plan left open** (decided while building the
baselines, before any model; no rule above changes):

- "The last 28 known days" means the 28 calendar days that end two days before
  delivery. The correction uses those of them that have an operator forecast.
- When a copied day lacks a half hour (clocks went forward), the half hour before
  it is used. When it has one twice (clocks went back), their average is used.

**18 December 2026, details settled while building the models** (fixed before the
first model run and not changed since; no rule above changes):

- A day is used for fitting only when the 28 days of prices behind it are
  complete. The price files start on 1 October 2018, so the first day fitted is
  30 October 2018, not 21 October.
- Ridge is one regression for each half hour, with inputs standardised on the
  training rows and weekday as seven indicators. The penalty is 1, 10 or 100.
- LightGBM tries 15, 31 and 63 leaves, with 400 trees, a learning rate of 0.05
  and at least 50 rows per leaf. The last three are my own choice, not tuned.
- Prices are tried as they are and after an asinh transform scaled on the
  training rows. With and without the operator forecast, that is 24 variants.
- The scoring command is now built. `nz-battery score --held-out` is the single
  held-out run; it also stops if any held-out day is incomplete. Without the flag
  it rehearses the same steps on 2024.

**19 December 2026, ranking grid points** (written before the ranking was run;
question 1 is closed and unchanged):

- One rule changes. The plan said code refuses held-out prices and forecasts
  outside the scoring command. The ranking covers 2019 to 2026, so it now has a
  second way in. Only the ranking command uses it, and for days from 2025 it
  opens only once the held-out result of question 1 is committed. The scoring
  command and the other loaders are as before. Nothing is fitted in the ranking.
- Only the 2 MWh battery is ranked.
- Complete history means every half hour from 1 January 2019 to 30 November
  2026. A grid point with no complete operator forecast on more than 30 of the
  days that others have one is left out.
- A day counts only if every ranked grid point has a complete operator forecast,
  so all are compared on the same days.
- Revenue of a year is the mean of its counted days times 365. 2026 has eleven
  months.
- The top tenth is a tenth of the ranked grid points, rounded up. Rank
  correlation is Spearman's.
- A site is the first three letters of a code. Its one grid point is the one at
  the highest voltage, then the lowest code.
- I add one figure for scale: how far the median grid point is below the best.

**19 December 2026, further studies on the development years** (both questions
are closed and unchanged; none of these reads a held-out price):

- The chosen model is fitted again at every ranked grid point, with nothing
  chosen again. One ridge model shared by all points is compared with one for
  each.
- The battery settings are varied on a full grid, with Sobol indices computed
  exactly on it. Three settings are few enough to run every combination, so
  nothing is sampled at random.
- The decision time is moved to 12:30 and 18:30, and the day is re-planned as
  newer operator runs appear. I added 23:30 after the first re-planning result, to
  separate what the evening runs add from what re-planning in the day adds. The planner can now start from a part-charged
  battery. For a whole day it gives the same figures as before.
- One rule reads held-out days: the count of which half hours each grid point has
  covers the whole archive. It uses no price or forecast.

## Outcome

The held-out run was made once, on 18 December 2026, from commit eb1918c
([result](../results/holdout.json)). At 2 MWh the final model, ridge with the
operator forecast, earned more than the operator forecast (3,080 NZD per MW per
year, 95% interval 932 to 5,665) and more than the corrected one (4,049, 1,979 to
6,513). By the table above: the model adds value beyond the published forecast
and a simple correction of it.

Ten days give 72% of the gain over the operator forecast. No rule, setting or
feature has been changed since the run.

The ranking of grid points was run on 19 December 2026, from commit 586ab1f
([result](../results/ranking.json)). It has no pass mark; the figures are in the
[README](../README.md).
