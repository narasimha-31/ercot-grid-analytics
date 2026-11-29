USE ercot;
GO
IF SCHEMA_ID('clean') IS NULL EXEC('CREATE SCHEMA clean');
GO
DROP TABLE IF EXISTS clean.grid_hourly, clean.weather, clean.zone_demand, clean.fuel_gen, clean.events;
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

SELECT city,
       CAST(time + ':00' AS datetime2(0))   AS hour_utc,
       CAST(temperature_f AS decimal(4, 1)) AS temperature_f,
       CAST(humidity_pct AS tinyint)        AS humidity_pct
INTO clean.weather
FROM raw.weather;
GO

ALTER TABLE clean.weather ALTER COLUMN city varchar(20) NOT NULL;
ALTER TABLE clean.weather ALTER COLUMN hour_utc datetime2(0) NOT NULL;
GO
ALTER TABLE clean.weather ADD PRIMARY KEY (city, hour_utc);
GO

SELECT CAST(subba AS varchar(4))                               AS zone,
       CAST(REPLACE(period, 'T', ' ') + ':00' AS datetime2(0)) AS hour_utc,
       CAST(value AS int)                                      AS demand_mwh
INTO clean.zone_demand
FROM raw.zone_demand;
GO

ALTER TABLE clean.zone_demand ALTER COLUMN zone varchar(4) NOT NULL;
ALTER TABLE clean.zone_demand ALTER COLUMN hour_utc datetime2(0) NOT NULL;
GO
ALTER TABLE clean.zone_demand ADD PRIMARY KEY (zone, hour_utc);
GO

-- eia put battery charging under UES until 2025-12-15, so fold it back into BAT
SELECT CAST(REPLACE(period, 'T', ' ') + ':00' AS datetime2(0)) AS hour_utc,
       CAST(CASE WHEN fueltype = 'UES' THEN 'BAT' ELSE fueltype END AS varchar(5)) AS fuel_type,
       SUM(CAST(value AS int)) AS generation_mwh
INTO clean.fuel_gen
FROM raw.fuel_gen
GROUP BY period,
         CASE WHEN fueltype = 'UES' THEN 'BAT' ELSE fueltype END;
GO

ALTER TABLE clean.fuel_gen ALTER COLUMN hour_utc datetime2(0) NOT NULL;
ALTER TABLE clean.fuel_gen ALTER COLUMN fuel_type varchar(5) NOT NULL;
GO
ALTER TABLE clean.fuel_gen ADD PRIMARY KEY (hour_utc, fuel_type);
GO

-- on these days eia filed gas as OTH; the hourly total matches, so move it back
UPDATE n
SET n.generation_mwh = n.generation_mwh + o.generation_mwh
FROM clean.fuel_gen    AS n
JOIN clean.fuel_gen    AS o
  ON o.hour_utc = n.hour_utc
 AND o.fuel_type = 'OTH'
JOIN clean.grid_hourly AS g
  ON g.hour_utc = n.hour_utc
WHERE n.fuel_type = 'NG'
  AND g.day_central IN ('2019-12-18', '2020-01-08', '2020-01-15', '2020-01-22', '2020-03-18');

UPDATE o
SET o.generation_mwh = 0
FROM clean.fuel_gen    AS o
JOIN clean.grid_hourly AS g
  ON g.hour_utc = o.hour_utc
WHERE o.fuel_type = 'OTH'
  AND g.day_central IN ('2019-12-18', '2020-01-08', '2020-01-15', '2020-01-22', '2020-03-18');
GO

-- days when demand was cut or far off normal, left out of training
CREATE TABLE clean.events (
    event_name varchar(30) NOT NULL PRIMARY KEY,
    first_day  date        NOT NULL,
    last_day   date        NOT NULL
);
INSERT INTO clean.events (event_name, first_day, last_day)
VALUES ('Winter Storm Uri', '2021-02-15', '2021-02-25');
GO
