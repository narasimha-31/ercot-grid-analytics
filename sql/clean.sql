USE ercot;
GO
IF SCHEMA_ID('clean') IS NULL EXEC('CREATE SCHEMA clean');
GO
DROP TABLE IF EXISTS clean.grid_hourly;
GO

-- one row per hour, the four eia types side by side
SELECT CAST(REPLACE(period, 'T', ' ') + ':00' AS datetime2(0)) AS hour_utc,
       CAST(CAST(REPLACE(period, 'T', ' ') + ':00' AS datetime2(0))
                AT TIME ZONE 'UTC'
                AT TIME ZONE 'Central Standard Time' AS datetime2(0)) AS hour_central,
       MAX(CASE WHEN type = 'D'  THEN CAST(value AS int) END) AS demand_mwh,
       MAX(CASE WHEN type = 'DF' THEN CAST(value AS int) END) AS ercot_forecast_mwh,
       MAX(CASE WHEN type = 'NG' THEN CAST(value AS int) END) AS net_generation_mwh,
       MAX(CASE WHEN type = 'TI' THEN CAST(value AS int) END) AS interchange_mwh
INTO clean.grid_hourly
FROM raw.grid_hourly
GROUP BY period;
GO

ALTER TABLE clean.grid_hourly ALTER COLUMN hour_utc datetime2(0) NOT NULL;
GO
ALTER TABLE clean.grid_hourly ADD PRIMARY KEY (hour_utc);

-- timestamps mark the end of the hour, so step back one before taking the day
ALTER TABLE clean.grid_hourly ADD
    day_central AS CAST(DATEADD(hour, -1, hour_central) AS date),
    hour_ending AS DATEPART(hour, DATEADD(hour, -1, hour_central)) + 1,
    day_name    AS DATENAME(weekday, DATEADD(hour, -1, hour_central));
GO
