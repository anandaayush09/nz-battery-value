# Model card

## The model

Ridge regression, one for each half hour of the day, forecasting tomorrow's 48
half-hourly prices at one grid point. Penalty 100, inputs standardised on the
training rows, prices passed through an asinh transform scaled on the training
rows. Refitted on the first day of each month on everything known by then.

It was chosen as the variant earning the most revenue on the development years,
out of 24: ridge or LightGBM, three sizes, with or without the transform, with or
without the operator forecast. Neither kind of model draws at random as set up.

## Intended use

To study what a better forecast is worth to a battery that plans a day ahead.
**It is not for trading, bidding or investment decisions.** It has not been run
live, and it was judged by the revenue of one simple battery.

## Inputs

All known at 15:00 the day before:

- half hour, weekday, time of year
- price at the same half hour two days and one week before, the typical price
  over 28 days, and summaries of the last known day and week
- the operator's forecast from the newest run stamped by 14:30, its daily mean,
  each half hour's difference from that mean, and its recent error

See the [data card](data_card.md).

## Training data

Final prices and operator forecasts from the Electricity Authority's EMI site
(CC BY 4.0). The first day used for fitting is 30 October 2018. No trained model
is saved: `nz-battery models` fits them again from the data.

## Metrics, on 699 held-out days

January 2025 to November 2026 at OTA2201, scored once.

| Measure | This model | Operator forecast |
|---|---|---|
| Revenue of a 1 MW / 2 MWh battery, NZD per year | 42,352 | 39,272 |
| Share of the perfect plan | 52.1% | 48.3% |
| Mean absolute error, NZD per MWh | 34.7 | 32.1 |
| Root mean squared error, NZD per MWh | 67.3 | 71.1 |
| Rank correlation within a day | 0.54 | 0.56 |
| Four cheapest half hours found | 29% | 36% |
| Four dearest half hours found | 33% | 34% |

Extra revenue over the operator forecast: 3,080 NZD per MW per year, 95% interval
932 to 5,665.

## Slices

Looked at after the run; the evaluation plan did not ask for them.

| Held-out days | Extra revenue over the operator forecast, NZD per MW per year |
|---|---|
| 2025 | 4,131 |
| 2026, to November | 1,932 |
| Summer | 1,827 |
| Autumn | 6,329 |
| Winter | 3,955 |
| Spring | -63 |

The five worst days against the operator forecast lost between 179 and 616 NZD
each; the worst was 24 February 2025. Over all days the model gained 17,642 NZD
on the days it was ahead and lost 11,743 on the days it was behind.

## Limits

- **Often behind.** It earned more than the operator forecast on 357 days and
  less on 339.
- **Worse at finding the cheapest half hours**, and worse on mean absolute error.
- **One grid point.** On the development years it earned more than the operator
  forecast at 229 of 232 points when refitted at each, which is not a held-out
  result.
- **One market**, with a change of pricing rules inside the training data.

More in [limitations](../LIMITATIONS_AND_FUTURE_SCOPE.md).

## People

The data are market prices and forecasts. No personal data is used.
