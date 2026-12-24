# Limitations and future scope

## Limitations

**The result itself**

- The held-out test covers one grid point, OTA2201, and one battery, 1 MW with
  2 MWh. Ten days give 72% of the gain over the operator forecast.
- The model and its settings were chosen at that point on 2021 to 2024, from 24
  variants. The development figures are optimistic for that reason. The ridge
  penalty chosen is the largest I tried in that list; larger ones were tried later
  (see the README).
- The studies at other grid points, with other battery settings and at other
  decision times use the development years. None is a fresh test.

**The studies that try to improve the forecast**

- The improvement studies use days I had already looked at, so a gain there is
  probably larger than one on new days would be.
- The ridge and LightGBM average and the penalty of 1,000 were chosen after seeing
  results on all four development years.
- Lake levels are published once a year, so a live forecast could not use them yet.
- Weather comes from one model (JMA) and has no sunshine. Other models could behave
  differently; I have not tried them.
- The networks were fitted on a laptop CPU and refitted every quarter, not every
  month like ridge and LightGBM. A different network design might do better; I tried
  only one family.
- The weights and the cap in the loss that orders the hours are guesses I did not
  tune, and the weights 5 and 10 were chosen after seeing that 2 beat 0.5.

**The battery and the money**

- Revenue comes from energy arbitrage only: no reserve market income.
- No network or connection charges, land or capital cost. Revenue is not profit.
- The battery is assumed not to move prices.
- Wear is a cap of one cycle a day. The cycling costs of 10 and 20 NZD per MWh
  are placeholders with no source.
- The plan is fixed the day before. New Zealand has no day-ahead auction, so this
  is a rule of the study, and real offers and dispatch are not modelled.

**The data**

- I assume prices up to the end of two days before delivery are known when the
  plan is made, and I use final prices where only interim ones may have existed.
  With prices known only seven days back the held-out revenue of the final model
  was 40,913 instead of 42,352.
- I assume each forecast run was visible soon after it was made. The public
  archive cannot show that.
- The market moved to real-time pricing on 1 November 2022, inside the
  development years.
- The publisher does not state the time zone of forecast run times. I read them
  as New Zealand local time, from how they behave on clock-change days.

**The engine comparison**

- One busy 8 GB laptop, one question, little tuning. Delivery time is an hour out
  on the two clock-change days of each year.

**Record keeping**

- The held-out and ranking results record the code version and data checksums.
  The development results record their settings but not the code version.

## Future scope

### Data I would need, and where I might get it

I have not checked the coverage or terms of the sources marked "to check".

| Data | What it would allow | Where |
|---|---|---|
| Reserve prices | add reserve income to the battery's revenue | the Electricity Authority's EMI site (to check) |
| Offers and cleared volumes | estimate how much a larger battery moves prices | EMI site (to check) |
| Demand, wind and inflow forecasts as known at the time | better price inputs than the operator's forecast alone | the system operator (to check what is archived) |
| When each price and forecast file was first published | replace my two assumptions about timing | the publisher |
| Connection charges and capacity by grid point | turn a revenue ranking into a siting one | the grid owner and local networks (to check) |

### Modelling I have not done, and why

| Not done | Why |
|---|---|
| A second held-out test | the held-out days are used; a fair one needs prices from after November 2026 |
| Choosing a model at each grid point | it would multiply the choices made on the same days |
| A shared model that knows which point it is looking at | the shared model was tried once, without that input |
| Price forecasts with a range, and a plan that uses the range | the study compares single forecasts with a single published one; planning over 100 possible futures built from past errors earned less |
| Re-planning with the operator's shorter-range forecasts for the next hours | only one forecast product was downloaded |
| Reserve co-optimisation and market offers | needs the data above and a different planner |
| A longer battery in the ranking | only 2 MWh was ranked |
| A cluster test of Spark | no cluster, and no budget for one |
