# Data card

## Source and licence

Data from the Electricity Authority's EMI site (New Zealand), licensed CC BY 4.0:
www.emi.ea.govt.nz provided by the Electricity Authority (New Zealand).

I convert the files to Parquet and keep only one forecast run a day. I do not
change any price. No downloaded data is stored in this repository.

| Dataset | What it is | Files used |
|---|---|---|
| Final energy prices | price at each grid point for each half hour, NZD per MWh | one CSV a month, October 2018 to November 2026 |
| Forecast prices, long price-responsive schedule (PRSL) | the system operator's own price forecast, run about every two hours, up to 72 half hours ahead | one zip a day, 20 October 2018 to 30 November 2026 |

The download is about 4 GB. The converted files take about 170 MB.

## Time

- A trading period is a half hour counted from midnight, New Zealand time. A day
  has 48, or 50 when clocks go back and 46 when they go forward.
- The publisher does not state the time zone of forecast run times. On the eight
  days clocks went forward, no run is stamped between 02:00 and 03:00. On the
  eight days they went back, two runs are. I therefore read the stamps as New
  Zealand local time.

## Which forecast counts

The battery plan for a day is fixed at 15:00 the day before. I use the newest
forecast run stamped 14:30 or earlier.

The publisher's archive receives each day's runs early the next morning. I assume
each run was visible on the market's own publishing system soon after it was
made. I cannot check that from the archive.

## Coverage, 21 October 2018 to 30 November 2026

Full figures are in [data_audit.json](../results/data_audit.json).

**Prices**

- All 142,224 half hours are present, including the 16 days with 46 or 50 periods.
- 257 grid points appear. 232 have every half hour. 14 start later and 11 stop
  earlier. None has a gap in the middle.
- The publisher labels December 2025 as incomplete: its monthly file stops at the
  30th, so I take the 31st from the daily file.

**Forecasts**, 2,963 delivery days

- 2,958 days have a usable run, 2,946 of them the run made just after 14:00.
- 5 days have none, because there is no file: 24 to 27 February 2023 and
  11 August 2024.
- The zips for 7 to 9 August 2020 hold gzipped run files. They are read like the
  others.
- On 9 of the 2,958 days the run does not cover every grid point for the whole day. On 5
  of those the newest run is from the morning and does not reach midnight.

How these days are treated is fixed in the evaluation plan, before any scoring.

## Inputs built for the models

One row for each half hour of a delivery day. Everything in it is known at the
decision time.

| Inputs | Built from |
|---|---|
| half hour, weekday, time of year | the calendar |
| price at the same half hour two days before, and a week before | past prices |
| typical price at that half hour | median over the last 28 known days |
| mean and highest price of the latest known day, mean of the latest seven | past prices |
| operator forecast, its daily mean, and each half hour minus that mean | the chosen forecast run |
| recent forecast error at that half hour | median of actual minus forecast over the last 28 known days |

The models without the operator forecast use only the first four rows.

A day is used only if it has an operator forecast and the 28 days of prices
behind it are complete, so the first day fitted is 30 October 2018. Scaling and
the price transform are learned from the training rows of each monthly refit,
never from later days.

## Known limits

- On 1 November 2022 the market moved to real-time pricing, so prices before and
  after are made differently.
- I assume prices up to the end of two days before delivery are known when the
  plan is made. I have not verified when prices were published before November
  2022.
- The forecast files carry a seventh column that the publisher does not describe.
  I ignore it.

## Held-out period

Delivery days from 1 January 2025 are held out. The loaders for prices and
forecasts refuse them, except to the single scoring run of the frozen
[evaluation plan](evaluation_plan.md). The ranking of grid points has its own way
in, which opens only once that run's result is committed (see the plan's changes
after freezing). The scoring run was made once, on 18 December
2026, from commit eb1918c. Before it I had only counted rows, periods and grid
points in the period and seen one price while checking the file layout. The
result, with a checksum of every converted file the run could read, is in
[holdout.json](../results/holdout.json).

## Rebuild

```
uv sync --locked
uv run nz-battery download
uv run nz-battery build
uv run nz-battery audit
```
