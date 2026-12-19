CREATE SCHEMA IF NOT EXISTS clean;

DROP TABLE IF EXISTS clean.grid_hourly, clean.weather, clean.zone_demand, clean.fuel_gen, clean.events;

-- one row per hour, the four eia types side by side
CREATE TABLE clean.grid_hourly AS
WITH hours AS (
    SELECT (replace(period, 'T', ' ') || ':00')::timestamp(0) AS hour_utc,
           MAX(CASE WHEN type = 'D'  THEN value::int END) AS demand_mwh,
           MAX(CASE WHEN type = 'DF' THEN value::int END) AS ercot_forecast_mwh,
           MAX(CASE WHEN type = 'NG' THEN value::int END) AS net_generation_mwh,
           MAX(CASE WHEN type = 'TI' THEN value::int END) AS interchange_mwh
    FROM raw.grid_hourly
    GROUP BY period
),
with_central AS (
    SELECT hours.*,
           (hour_utc AT TIME ZONE 'UTC' AT TIME ZONE 'America/Chicago')::timestamp(0) AS hour_central
    FROM hours
)
-- timestamps mark the end of the hour, so step back one before taking the day
SELECT hour_utc,
       hour_central,
       demand_mwh,
       ercot_forecast_mwh,
       net_generation_mwh,
       interchange_mwh,
       (hour_central - interval '1 hour')::date                     AS day_central,
       EXTRACT(hour FROM hour_central - interval '1 hour')::int + 1 AS hour_ending,
       trim(to_char(hour_central - interval '1 hour', 'Day'))       AS day_name
FROM with_central;

ALTER TABLE clean.grid_hourly ADD PRIMARY KEY (hour_utc);

CREATE TABLE clean.weather AS
SELECT city::varchar(20)                               AS city,
       (replace(time, 'T', ' ') || ':00')::timestamp(0) AS hour_utc,
       temperature_f::numeric(4, 1)                     AS temperature_f,
       humidity_pct::smallint                           AS humidity_pct
FROM raw.weather;

ALTER TABLE clean.weather ADD PRIMARY KEY (city, hour_utc);

CREATE TABLE clean.zone_demand AS
SELECT subba::varchar(4)                                  AS zone,
       (replace(period, 'T', ' ') || ':00')::timestamp(0) AS hour_utc,
       value::int                                         AS demand_mwh
FROM raw.zone_demand;

ALTER TABLE clean.zone_demand ADD PRIMARY KEY (zone, hour_utc);

-- eia put battery charging under UES until 2025-12-15, so fold it back into BAT
CREATE TABLE clean.fuel_gen AS
SELECT (replace(period, 'T', ' ') || ':00')::timestamp(0)                 AS hour_utc,
       (CASE WHEN fueltype = 'UES' THEN 'BAT' ELSE fueltype END)::varchar(5) AS fuel_type,
       SUM(value::int)                                                    AS generation_mwh
FROM raw.fuel_gen
GROUP BY 1, 2;

ALTER TABLE clean.fuel_gen ADD PRIMARY KEY (hour_utc, fuel_type);

-- on these days eia filed gas as OTH; the hourly total matches, so move it back
UPDATE clean.fuel_gen AS n
SET generation_mwh = n.generation_mwh + o.generation_mwh
FROM clean.fuel_gen AS o, clean.grid_hourly AS g
WHERE o.hour_utc = n.hour_utc
  AND o.fuel_type = 'OTH'
  AND g.hour_utc = n.hour_utc
  AND n.fuel_type = 'NG'
  AND g.day_central IN ('2019-12-18', '2020-01-08', '2020-01-15', '2020-01-22', '2020-03-18');

UPDATE clean.fuel_gen AS o
SET generation_mwh = 0
FROM clean.grid_hourly AS g
WHERE g.hour_utc = o.hour_utc
  AND o.fuel_type = 'OTH'
  AND g.day_central IN ('2019-12-18', '2020-01-08', '2020-01-15', '2020-01-22', '2020-03-18');

-- days when demand was cut or far off normal, left out of training
CREATE TABLE clean.events (
    event_name varchar(30) NOT NULL PRIMARY KEY,
    first_day  date        NOT NULL,
    last_day   date        NOT NULL
);
INSERT INTO clean.events (event_name, first_day, last_day)
VALUES ('Winter Storm Uri', '2021-02-15', '2021-02-25');
