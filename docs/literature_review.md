# Literature review

## The question

How much more can a grid battery earn with its own price forecast than with the
forecast the system operator already publishes, and does the ranking of grid
points by battery revenue hold from one year to the next?

This is a short review, done to fix the evaluation before any model is built. It
is not a systematic search.

## Comparison

| Source | Market and data | Method | Measure and result | What it leaves open for me |
|---|---|---|---|---|
| Sioshansi and others, 2009 | PJM, hourly, 2002 to 2007 | optimise with perfect foresight; then plan each two weeks on the previous two weeks' prices | the recent-past plan kept about 85% or more of the perfect value in each year, for the 12 hour device shown | longer storage, older market, no published forecast |
| Elliot, 2026 (preprint) | Australia, four regions | linear programme on perfect foresight and on the operator's forecasts | forecast-driven plans kept 41 to 49% of perfect energy revenue at 1 hour and 72 to 82% at 8 hours | no own forecast to compare against |
| Imannezhad and others, 2027 | South Australia, 12 chosen days and June 2025 | adjust the operator's forecast using past forecast errors | plain forecast kept about 55% of perfect value; adjusted about 60 to 61% | short test period |
| Prakash and others, 2025 | Australia | role of forward price information for storage scheduling | as summarised by Imannezhad and others, short-term forecast errors cut annual revenue by 20 to 64% | not New Zealand |
| Maciejowska and others, 2026 | Germany, day-ahead, 192 forecasts | relate forecast quality measures to battery profit | MAE and RMSE track profit weakly; measures of daily shape and extreme hours track it closely | auction market, no operator forecast |
| Hirsch and Ziel, 2026 (preprint) | Germany, day-ahead | examine trading strategies used to judge forecasts | warns that ranking forecasting models by a battery strategy can mislead | advice, not a benchmark |
| Lago and others, 2021 | five day-ahead markets | review and open benchmark | recommends strong simple benchmarks, at least a year of test data and significance tests | forecast accuracy, not storage revenue |
| Kleinman Center digest, 2026 | PJM, 339 nodes, 2019 to 2024 | arbitrage profit and congestion by node and year | of the top 5% of nodes in 2019, 23.5% stayed there in later years | one market; summary of a working paper I have not read |
| Kapoor and others, 2023 | New Zealand, daily prices at one node | regime-switching and extreme value models | forecasting study | no battery |
| Electricity Authority, 2017 | New Zealand | consultation on forecast price accuracy | forecast errors come mainly from differences in inputs such as demand and wind | its contents list a figure on battery revenue using these forecasts; the published file ends before it |
| Tiwari, 2026 (public code) | New Zealand, one Auckland node, 2023 to 2026 | five price models and a no-forecast daily pattern, then a linear programme | best model kept 31.4% of perfect profit, the daily pattern 29.5% | no operator forecast, one node, no uncertainty interval |

The results in the table are the authors' own. I have not reproduced any of them.
They use different markets, battery sizes and definitions, so the percentages
should not be compared with each other.

## What this project takes from each

**A plan from recent prices is a serious opponent** (Sioshansi and others; the
daily pattern in Tiwari's code). Both baselines of this kind stay in, scored on
the same days as the models.

**The operator's forecast should also be tried with a simple correction**
(Imannezhad and others). If removing a bias from it, or adjusting it by its own
past errors, earns much more, then beating the raw forecast says little. A
corrected operator forecast is a cheap and demanding baseline.

**Error alone will not choose the model** (Maciejowska and others; Tiwari's code
reports the same). Besides error I will report how well each forecast follows the
shape of the day and finds its cheap and dear hours.

**Revenue alone will not either** (Hirsch and Ziel). The headline result holds
for one battery and one way of planning. I will say so and report error next to
revenue.

**Testing practice** (Lago and others): a test period longer than a year, a naive
benchmark, and a test of significance. Forecasts for all half hours of a day come
from the same information, so comparisons should be made on daily totals and not
treat half hours as independent. I plan a block bootstrap (Kunsch) and report a
Diebold-Mariano test beside it.

**Leakage** (Kapoor and Narayanan): every input needs a time at which it was
known. The operator forecast carries its run time; published prices need an
assumed lag.

**Siting** (Kleinman Center digest): measure how much of last year's top group
stays in it, not only a correlation of ranks.

**Duration matters** (Elliot): results at 2 hours and 4 hours are reported
separately.

## What is already done, and what remains open

Already done by others:

- benchmarking storage against an operator's forecast (Australia)
- price forecasting and battery scheduling at a New Zealand node, with public code
- showing that the best battery nodes change over the years (PJM)
- showing that error measures and battery profit can disagree

What I did not find in this search:

- a study that replays New Zealand's published operator forecast, using only runs
  stamped before the decision, as the benchmark for a battery plan
- a comparison of that kind with a locked holdout and an interval on the
  difference
- a test of whether New Zealand grid points keep their ranking for battery
  revenue

So the contribution here is narrow: a careful, repeatable test in one market, not
a new method. A search of this size can miss work, including unpublished work by
market participants.

## How deeply each source was read

I did not read any paper from start to end.

| Read | Sources |
|---|---|
| whole web page or readme | Kleinman Center digest; Tiwari's readme |
| selected passages of the text | Sioshansi; Lago; Maciejowska; Imannezhad; the Electricity Authority consultation and its decision paper |
| abstract only | Elliot; Hirsch and Ziel; Kapoor, Wichitaksorn and Zhang; Kunsch; Prakash (first part only) |
| bibliographic record only | Diebold and Mariano; Kapoor and Narayanan |

Full references are in [references.bib](references.bib).
