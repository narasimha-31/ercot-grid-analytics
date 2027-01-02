# ERCOT Grid Analytics

A data pipeline that collects Texas power grid data, finds the mistakes in it, fixes what can be fixed and keeps a clean hourly history from 2019 to today.

It runs by itself in the cloud. On top of the clean data, my own models forecast Texas power demand and prices.

**Live forecast dashboard:** https://d1p955x240cqbj.cloudfront.net (password needed, see the end of this page)

## Why it exists

Public grid data looks clean but is not. Some days are copies of the day before. Some hours are missing. Battery charging is counted in different ways at different times. Anyone who charts or models the data without checking gets wrong answers.

This project checks federal data (EIA) against the grid operator's own reports (ERCOT) and records every problem it finds.

## What is in it

| Data | Source | From |
|---|---|---|
| Demand, ERCOT's day-ahead forecast, generation, flows to other grids | EIA | 2019 |
| Demand in 8 Texas zones | EIA | May 2019 |
| Generation by fuel | EIA, with ERCOT plant data on bad days | 2019 |
| Battery charging, discharging and capacity | ERCOT daily reports, with EIA as backup | December 2023 |
| Temperature and humidity in Houston, Dallas, San Antonio and Austin | Open-Meteo | 2019 |

About 1.6 million hourly records as of December 29, 2026.

## How it works

1. **Download.** Each run gets the newest data and goes back three more days, because EIA can correct its numbers later.
2. **Load.** New rows are added and changed rows are updated. Running it twice does not create duplicates.
3. **Clean.** SQL turns the raw text into typed hourly tables in both UTC and Texas time, including the 23 and 25 hour days when the clocks change.
4. **Compare.** EIA and ERCOT are checked against each other, and bad days are flagged with the reason.
5. **Check.** Demand, temperature and totals must pass before anything is saved. If a check fails, the last good tables stay in place.
6. **Log.** Every run records what was new, what changed and what went wrong.

## Problems it found

- **Copied days.** On 5 days, at least 20 hours of EIA's gas, wind and solar numbers were the same as the day before. The pipeline replaces them with ERCOT's plant output, which is published 60 days later.
- **Battery charging left out of demand.** Since November 2024, EIA's Texas demand leaves out the power batteries use to charge. The pipeline keeps demand both with and without charging.
- **Charging subtracted twice.** ERCOT's reported peak showed 9 days where EIA's demand was too low for this reason. It is added back.
- **Battery data locked in PDFs.** ERCOT publishes hourly battery use as charts in a daily PDF. The pipeline reads the values from more than 1,100 of those reports.

In total, 43 days carry at least one flag. Problems that cannot be fixed stay flagged instead of hidden.

## Forecasts

The dashboard shows live ERCOT demand, prices and generation next to my forecasts. Demand forecasts cover the next hour, the next day and two days ahead, and update every hour. Day-ahead forecasts of the real-time price cover HB_NORTH and the four main load zones.

Results on 2026, tested only on days the models had not seen:

- **Next hour demand:** 24% less error than ERCOT's forecast.
- **Two days ahead demand:** 17% less error than ERCOT's forecast. This is the one that counts for day-ahead bidding, because bids are due at 10 AM the day before.
- **Next day demand:** 10% less error than ERCOT's forecast, and 16% less when the two are averaged.
- **Next day prices:** 15.5% less error than the day-ahead market price, and better in every month and all five places.

### Demand

I tested the demand models on 2026 after training them only on data up to the end of 2025. The tests use the weather forecasts that were available at the time, not the weather that happened.

| Demand forecast, 2026 | My model | ERCOT | Average of both |
|---|---|---|---|
| Next hour | 0.64% | 0.85% | 0.65% |
| Next day | 1.35% | 1.50% | 1.26% |
| Two days ahead | 1.59% | 1.92% | 1.58% |

These are average errors (MAPE), so lower is better. The next hour test covers March 26 to December 20. The other two cover January 1 to December 20.

### Prices

| Real-time price, 2026 | My new model | Day-ahead market price | Less error |
|---|---|---|---|
| HB_NORTH | $10.30 | $12.46 | 17% |
| Houston zone | $9.43 | $11.30 | 17% |
| North zone | $11.22 | $13.42 | 16% |
| South zone | $10.58 | $11.99 | 12% |
| West zone | $12.58 | $14.92 | 16% |

These are average misses in dollars per MWh, from January 1 to December 20. Each forecast used only data from before that day. The price model starts from the published day-ahead price and adjusts it. It was closer than the day-ahead price on 240 of 354 days. The gain is largest in January's winter storm and holds without January too, at 7.6%.

The new price model now runs live beside the one on the dashboard.

These scores are from tests on past data. The dashboard has been scoring its forecasts live since late December 2026. The forecast code is private.

## What I am working on next

- **Retraining on this winter's data.** A new version goes live only after it beats the current one on days neither has seen.
- **A better combined forecast.** One did better in both the 2025 and 2026 tests. It is now running live beside the current one before I switch.
- **A forecast timed for the market.** One more run just before the 10 AM bid deadline, with the newest data of the morning.
- **Spike warnings.** An update every hour for the next three hours, with a warning when prices may pass $100 or $200. It is running privately now.
- **A longer live record.** Monthly live scores, once there are enough days to be fair.

## One thing the data shows

Battery capacity on the ERCOT grid went from 5,038 MW on December 5, 2023 to 22,696 MW on December 28, 2026, about 4.5 times as much in three years.

## Engineering

- **Python** for downloads, retries and loading
- **PostgreSQL on AWS** for storage, with the cleaning and checks written in **SQL**
- Runs every hour on a small **AWS** server that reaches the database over a private network
- **GitHub Actions** as a daily backup run and for 25 automated tests on every push
- The backup run stores no AWS keys. It signs in with a short-lived role, opens the database to its own address only and closes it when done.
- A database lock keeps two runs from writing at the same time.
- If ERCOT's battery reports fail, the rest of the refresh still finishes and the failure is logged.

The project started on SQL Server and was moved to PostgreSQL to run in the cloud.

## Good to know

- EIA publishes some data a day or more late, so the tables here are a history. The dashboard reads ERCOT directly for live numbers.
- ERCOT's day-ahead forecast is missing for 144 hours at the source, out of about 8 years. Those hours are left empty instead of guessed.

For a live map of the grid, see [Howdy Texas](https://narasimha-31.github.io/howdy-texas).

## Sources

US Energy Information Administration, ERCOT public reports, and [Open-Meteo](https://open-meteo.com) weather data (CC BY 4.0).

This is an independent project. ERCOT and EIA did not make it or approve it.

## Dashboard access

Contact narasimharoyal31@gmail.com for access to the forecast dashboard.
