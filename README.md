# ERCOT Grid Analytics

A data pipeline that collects Texas power grid data, finds the mistakes in it, fixes what can be fixed and keeps a clean hourly history from 2019 to today.

It runs by itself in the cloud. The clean tables are ready for work on demand, fuel mix, batteries and weather.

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

## One thing the data shows

Battery capacity on the ERCOT grid went from 5,038 MW on December 5, 2023 to 22,696 MW on December 28, 2026, about 4.5 times as much in three years.

## Engineering

- **Python** for downloads, retries and loading
- **PostgreSQL on AWS** for storage, with the cleaning and checks written in **SQL**
- **GitHub Actions** for the schedule and for 25 automated tests on every push
- No AWS keys are stored. Each run signs in with a short-lived role, opens the database to its own address only and closes it when done.
- If ERCOT's battery reports fail, the rest of the refresh still finishes and the failure is logged.

The project started on SQL Server and was moved to PostgreSQL to run in the cloud.

## Limits

- The refresh is scheduled every hour, but GitHub often delays or skips scheduled jobs. In late December 2026 it ran about 3 to 5 times a day. Late runs catch up on what was missed.
- EIA publishes some data a day or more late, so this is a history, not a live feed.
- ERCOT's day-ahead forecast is missing for 144 hours at the source. Those hours are left empty.

For a live view of the grid, see [Howdy Texas](https://narasimha-31.github.io/howdy-texas).

## Sources

US Energy Information Administration, ERCOT public reports, and [Open-Meteo](https://open-meteo.com) weather data (CC BY 4.0).

This is an independent project. ERCOT and EIA did not make it or approve it.
