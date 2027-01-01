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

I tested the demand models on 2026 after training them only on data up to the end of 2025. The tests use the weather forecasts that were available at the time, not the weather that happened.

| Demand forecast, 2026 | My model | ERCOT | Average of both |
|---|---|---|---|
| Next hour | 0.64% | 0.85% | 0.65% |
| Next day | 1.35% | 1.50% | 1.26% |
| Two days ahead | 1.59% | 1.92% | 1.58% |

These are average errors (MAPE), so lower is better. The next hour test covers March 26 to December 20. The other two cover January 1 to December 20.

| Real-time price, 2025 | My model | Day-ahead market price |
|---|---|---|
| HB_NORTH | $9.68 | $11.16 |
| Houston zone | $8.89 | $10.40 |
| North zone | $10.11 | $11.61 |
| South zone | $10.21 | $11.28 |
| West zone | $14.68 | $15.89 |

These are average misses in dollars per MWh. The price model starts from the published day-ahead price and adjusts it.

**For day-ahead bidding**, the two days ahead score is the one that counts, because bids are due at 10 AM the day before. There my model had 17% less error than ERCOT's forecast.

**Price spikes** are hard for everyone. In the 5% of hours above $75 at HB_NORTH, my model missed by about $66 and the day-ahead market by about $68.

These scores are from tests on past data. The dashboard has been scoring the forecasts live since late December 2026, including the days ERCOT does better. The forecast code is private.

## What I am working on next

- **Retraining on this winter's data.** The current model has not learned from it yet. The new version has to beat the current one on days neither has seen before it replaces it.
- **A better combined forecast.** One did better in both the 2025 and 2026 tests. It is now running live beside the current one before I switch.
- **A forecast timed for the market.** One more run just before the 10 AM bid deadline, with the newest data of the morning.
- **Spike risk.** A better forecast of the chance of a spike, not only the price, using signs of a tight grid such as low reserves and plant outages.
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

## Limits

- EIA publishes some data a day or more late, so the tables here are a history. The dashboard reads ERCOT directly for live numbers.
- ERCOT's day-ahead forecast is missing for 144 hours at the source, out of about 8 years. Those hours are left empty instead of guessed.

For a live map of the grid, see [Howdy Texas](https://narasimha-31.github.io/howdy-texas).

## Sources

US Energy Information Administration, ERCOT public reports, and [Open-Meteo](https://open-meteo.com) weather data (CC BY 4.0).

This is an independent project. ERCOT and EIA did not make it or approve it.

## Dashboard access

Contact narasimharoyal31@gmail.com for access to the forecast dashboard.
