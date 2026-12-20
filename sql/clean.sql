CREATE SCHEMA IF NOT EXISTS clean;

DROP TABLE IF EXISTS clean.grid_hourly, clean.weather, clean.zone_demand, clean.fuel_gen, clean.events,
    clean.day_flags, clean.battery_hourly, clean.battery_daily;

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
-- since eia's battery data began (2024-11-06) its demand leaves out charging; UES here, ercot charging below
charging AS (
    SELECT (replace(period, 'T', ' ') || ':00')::timestamp(0) AS hour_utc, -value::int AS charging_mwh
    FROM raw.fuel_gen
    WHERE fueltype = 'UES'
),
with_central AS (
    SELECT hours.*,
           hours.demand_mwh + COALESCE(c.charging_mwh, 0) AS demand_with_charging_mwh,
           (hours.hour_utc AT TIME ZONE 'UTC' AT TIME ZONE 'America/Chicago')::timestamp(0) AS hour_central
    FROM hours
    LEFT JOIN charging AS c ON c.hour_utc = hours.hour_utc
)
-- timestamps mark the end of the hour, so step back one before taking the day
SELECT hour_utc,
       hour_central,
       demand_mwh,
       demand_with_charging_mwh,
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
       SUM(value::int)                                                    AS generation_mwh,
       'eia'::varchar(5)                                                  AS source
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

CREATE TABLE clean.day_flags (
    day     date        NOT NULL,
    source  varchar(5)  NOT NULL,
    problem varchar(30) NOT NULL,
    detail  text,
    PRIMARY KEY (day, problem)
);

-- eia's newest day is still filling in, so only days before it are checked
CREATE TEMP TABLE checked_until ON COMMIT DROP AS
SELECT g.day_central AS day
FROM clean.grid_hourly AS g
WHERE g.hour_utc = (SELECT MAX(hour_utc) FROM clean.fuel_gen);

INSERT INTO clean.day_flags (day, source, problem, detail)
WITH fuel_hours AS (
    SELECT hour_utc, SUM(generation_mwh) AS fuel_mwh
    FROM clean.fuel_gen
    GROUP BY hour_utc
),
days AS (
    SELECT g.day_central AS day,
           COUNT(*)                              AS grid_hours,
           COUNT(g.interchange_mwh)              AS interchange_hours,
           COUNT(f.fuel_mwh)                     AS fuel_hours,
           SUM(f.fuel_mwh)                       AS fuel_mwh,
           SUM(g.demand_mwh + g.interchange_mwh) AS demand_plus_interchange
    FROM clean.grid_hourly AS g
    LEFT JOIN fuel_hours AS f ON f.hour_utc = g.hour_utc
    WHERE g.day_central > (SELECT MIN(hour_utc)::date FROM clean.fuel_gen)
      AND g.day_central < (SELECT day FROM checked_until)
    GROUP BY g.day_central
)
SELECT day, 'EIA', 'fuel mix missing', fuel_hours || ' of ' || grid_hours || ' hours'
FROM days
WHERE fuel_hours < grid_hours
UNION ALL
SELECT day, 'EIA', 'interchange missing', interchange_hours || ' of ' || grid_hours || ' hours'
FROM days
WHERE interchange_hours < grid_hours
UNION ALL
SELECT day, 'EIA', 'fuel total off', 'fuel ' || fuel_mwh || ' vs demand + interchange ' || demand_plus_interchange
FROM days
WHERE fuel_hours = grid_hours
  AND interchange_hours = grid_hours
  AND ABS(fuel_mwh - demand_plus_interchange) > 0.005 * demand_plus_interchange;

INSERT INTO clean.day_flags (day, source, problem, detail)
WITH main AS (
    SELECT hour_utc,
           MAX(CASE WHEN fuel_type = 'NG'  THEN generation_mwh END) AS gas,
           MAX(CASE WHEN fuel_type = 'SUN' THEN generation_mwh END) AS solar,
           MAX(CASE WHEN fuel_type = 'WND' THEN generation_mwh END) AS wind
    FROM clean.fuel_gen
    GROUP BY hour_utc
)
SELECT g.day_central, 'EIA', 'copied day', COUNT(*) || ' hours same as the day before'
FROM main AS t
JOIN main AS y ON y.hour_utc = t.hour_utc - interval '24 hours'
JOIN clean.grid_hourly AS g ON g.hour_utc = t.hour_utc
WHERE t.gas = y.gas AND t.solar = y.solar AND t.wind = y.wind
GROUP BY g.day_central
HAVING COUNT(*) >= 20;

INSERT INTO clean.day_flags (day, source, problem, detail)
WITH all_days AS (
    SELECT generate_series(MIN(day), MAX(day), interval '1 day')::date AS day
    FROM raw.esr_daily
),
hours AS (
    SELECT day,
           COUNT(*) AS report_hours,
           EXTRACT(epoch FROM ((day + 1)::timestamp AT TIME ZONE 'America/Chicago')
                            - (day::timestamp AT TIME ZONE 'America/Chicago'))::int / 3600 AS day_hours
    FROM raw.esr_hourly
    GROUP BY day
),
capacity AS (
    SELECT day,
           installed_discharge_mw                             AS mw,
           LAG(installed_discharge_mw) OVER (ORDER BY day)  AS before,
           LEAD(installed_discharge_mw) OVER (ORDER BY day) AS after
    FROM raw.esr_daily
)
SELECT a.day, 'ERCOT', 'report missing', NULL
FROM all_days AS a
LEFT JOIN raw.esr_daily AS e ON e.day = a.day
WHERE e.day IS NULL
UNION ALL
SELECT day, 'ERCOT', 'hours short', report_hours || ' of ' || day_hours || ' hours'
FROM hours
WHERE report_hours < day_hours
  AND NOT (day_hours = 25 AND report_hours = 24)
UNION ALL
SELECT day, 'ERCOT', 'capacity typo', mw || ' MW, days around it ' || before || ' and ' || after
FROM capacity
WHERE ABS(mw - before) > 0.2 * before
  AND ABS(mw - after) > 0.2 * after;

INSERT INTO clean.day_flags (day, source, problem, detail)
WITH fall_back AS (
    SELECT day_central AS day FROM clean.grid_hourly GROUP BY day_central HAVING COUNT(*) = 25
),
ercot AS (
    SELECT h.day,
           ROUND(SUM((COALESCE(h.discharge_pct, 0) * d.installed_discharge_mw / 100
                    - COALESCE(h.charge_pct, 0) * d.installed_charge_mw / 100)
                   * CASE WHEN h.hour_ending = 2 AND h.day IN (SELECT day FROM fall_back) THEN 2 ELSE 1 END))::int AS net_mwh
    FROM raw.esr_hourly AS h
    JOIN raw.esr_daily AS d ON d.day = h.day
    GROUP BY h.day
),
eia AS (
    SELECT g.day_central AS day, SUM(f.generation_mwh) AS net_mwh
    FROM clean.fuel_gen AS f
    JOIN clean.grid_hourly AS g ON g.hour_utc = f.hour_utc
    WHERE f.fuel_type = 'BAT'
    GROUP BY g.day_central
)
SELECT e.day, 'both', 'battery disagree', 'ERCOT ' || e.net_mwh || ' vs EIA ' || a.net_mwh || ' MWh'
FROM ercot AS e
JOIN eia AS a ON a.day = e.day
WHERE ABS(e.net_mwh - a.net_mwh) > 500
  AND e.day < (SELECT day FROM checked_until);

-- from 2025-12-05 (RTC+B) ercot load leaves out charging, so eia demand should equal ercot's peak
INSERT INTO clean.day_flags (day, source, problem, detail)
SELECT DISTINCT d.day, 'EIA', 'charging taken twice',
       'ERCOT peak ' || d.peak_load_mw || ' vs EIA ' || g.demand_mwh || ' MW'
FROM raw.esr_daily AS d
JOIN raw.esr_hourly AS h ON h.day = d.day AND h.hour_ending = d.peak_hour
JOIN clean.grid_hourly AS g ON g.day_central = d.day AND g.hour_ending = d.peak_hour
WHERE d.day >= '2025-12-05'
  AND d.peak_load_mw - g.demand_mwh >= 10
  AND ABS(d.peak_load_mw - g.demand_mwh - h.charge_pct * d.installed_charge_mw / 100) < d.peak_load_mw - g.demand_mwh;

-- ercot by default; eia where ercot is missing or off by more than 200 MW in an hour
-- eia had charge (UES) and discharge (BAT) apart until 2025-12-15, one net BAT after
-- ercot calls the spring-forward 1-2 AM hour 2
-- on fall-back days ercot's hour 2 is the average of the second 1 AM hour and 2 AM, so eia is averaged too
CREATE TABLE clean.battery_hourly AS
WITH grid AS (
    SELECT hour_utc,
           day_central,
           CASE
               WHEN hour_ending = 3 AND day_hours = 23 THEN 2
               WHEN hour_ending = 1 AND day_hours = 25 AND hour_utc - hour_central = interval '6 hours' THEN 2
               ELSE hour_ending
           END AS hour_ending
    FROM (
        SELECT *,
               EXTRACT(epoch FROM ((day_central + 1)::timestamp AT TIME ZONE 'America/Chicago')
                                - (day_central::timestamp AT TIME ZONE 'America/Chicago'))::int / 3600 AS day_hours
        FROM clean.grid_hourly
    ) AS g
),
ercot AS (
    SELECT h.day,
           h.hour_ending,
           ROUND(COALESCE(h.discharge_pct, 0) * d.installed_discharge_mw / 100)::int AS out_mw,
           ROUND(COALESCE(h.charge_pct, 0) * d.installed_charge_mw / 100)::int    AS in_mw
    FROM raw.esr_hourly AS h
    JOIN raw.esr_daily AS d ON d.day = h.day
),
eia AS (
    SELECT g.day_central AS day,
           g.hour_ending,
           ROUND(SUM(CASE WHEN r.fueltype = 'BAT' THEN r.value::int END)::numeric / COUNT(DISTINCT r.period))::int AS bat,
           ROUND(SUM(CASE WHEN r.fueltype = 'UES' THEN r.value::int END)::numeric / COUNT(DISTINCT r.period))::int AS ues
    FROM raw.fuel_gen AS r
    JOIN grid AS g ON to_char(g.hour_utc, 'YYYY-MM-DD"T"HH24') = r.period
    WHERE r.fueltype IN ('BAT', 'UES')
      AND g.day_central NOT IN (SELECT day FROM clean.day_flags WHERE problem IN ('copied day', 'fuel mix missing'))
    GROUP BY g.day_central, g.hour_ending
),
-- dispatch instructions run below what batteries really did, so scale them by the report days around them
dispatch AS (
    SELECT p.day,
           p.hour_ending,
           ROUND(p.discharge_mw * r.out_ratio)::int AS out_mw,
           ROUND(p.charge_mw * r.in_ratio)::int     AS in_mw
    FROM raw.esr_dispatch AS p
    CROSS JOIN LATERAL (
        SELECT SUM(e.out_mw) / NULLIF(SUM(n.discharge_mw), 0) AS out_ratio,
               SUM(e.in_mw) / NULLIF(SUM(n.charge_mw), 0)     AS in_ratio
        FROM raw.esr_dispatch AS n
        JOIN ercot AS e ON e.day = n.day AND e.hour_ending = n.hour_ending
        WHERE n.day BETWEEN p.day - 3 AND p.day + 3
    ) AS r
    WHERE p.day NOT IN (SELECT day FROM raw.esr_daily)
),
all_hours AS (
    SELECT day, hour_ending FROM ercot
    UNION
    SELECT day, hour_ending FROM eia
    UNION
    SELECT day, hour_ending FROM dispatch
),
all_sources AS (
    SELECT k.day,
           k.hour_ending,
           e.out_mw,
           e.in_mw,
           a.bat + COALESCE(a.ues, 0) AS eia_net,
           a.bat,
           a.ues,
           p.out_mw                   AS dispatch_out,
           p.in_mw                    AS dispatch_in
    FROM all_hours AS k
    LEFT JOIN ercot AS e ON e.day = k.day AND e.hour_ending = k.hour_ending
    LEFT JOIN eia AS a ON a.day = k.day AND a.hour_ending = k.hour_ending
    LEFT JOIN dispatch AS p ON p.day = k.day AND p.hour_ending = k.hour_ending
),
picked AS (
    SELECT *,
           CASE
               WHEN out_mw IS NOT NULL AND (eia_net IS NULL OR ABS(out_mw - in_mw - eia_net) <= 200) THEN 'ercot'
               WHEN ues IS NOT NULL THEN 'eia split'
               WHEN dispatch_out IS NOT NULL THEN 'ercot dispatch'
               ELSE 'eia net only'
           END AS source
    FROM all_sources
    WHERE day >= (SELECT MIN(day) FROM raw.esr_daily)
)
-- the hour start is never ambiguous on clock change days, the end can be
-- on dispatch hours charge comes from eia's net when there is one, so the net stays exact
SELECT day,
       hour_ending::smallint AS hour_ending,
       (((day + (hour_ending - 1) * interval '1 hour') AT TIME ZONE 'America/Chicago') AT TIME ZONE 'UTC'
           + interval '1 hour')::timestamp(0) AS hour_utc,
       CASE source
           WHEN 'ercot' THEN out_mw
           WHEN 'eia split' THEN bat
           WHEN 'ercot dispatch' THEN dispatch_out
       END AS discharge_mw,
       CASE source
           WHEN 'ercot' THEN in_mw
           WHEN 'eia split' THEN -ues
           WHEN 'ercot dispatch' THEN COALESCE(dispatch_out - eia_net, dispatch_in)
       END AS charge_mw,
       CASE source
           WHEN 'ercot' THEN out_mw - in_mw
           WHEN 'ercot dispatch' THEN COALESCE(eia_net, dispatch_out - dispatch_in)
           ELSE eia_net
       END AS net_mw,
       eia_net AS eia_net_mw,
       source::varchar(14) AS source
FROM picked;

-- give the second fall-back 1 AM hour its own row with hour 2's average
INSERT INTO clean.battery_hourly
SELECT day, 1, hour_utc - interval '1 hour', discharge_mw, charge_mw, net_mw, eia_net_mw, source
FROM clean.battery_hourly
WHERE hour_ending = 2
  AND day IN (SELECT day_central FROM clean.grid_hourly GROUP BY day_central HAVING COUNT(*) = 25);

ALTER TABLE clean.battery_hourly ADD PRIMARY KEY (hour_utc);

UPDATE clean.grid_hourly AS g
SET demand_mwh = g.demand_mwh + ROUND(b.charge_mw)::int
FROM clean.battery_hourly AS b
WHERE b.hour_utc = g.hour_utc
  AND g.day_central IN (SELECT day FROM clean.day_flags WHERE problem = 'charging taken twice');

-- before eia's battery data its demand already had charging in it
UPDATE clean.grid_hourly AS g
SET demand_with_charging_mwh = g.demand_mwh + ROUND(b.charge_mw)::int
FROM clean.battery_hourly AS b
WHERE b.hour_utc = g.hour_utc
  AND b.charge_mw IS NOT NULL
  AND g.hour_utc >= (SELECT (replace(MIN(period), 'T', ' ') || ':00')::timestamp FROM raw.fuel_gen WHERE fueltype IN ('BAT', 'UES'));

-- from 2024-10-23 until its battery data began, eia dropped battery output from OTH
INSERT INTO clean.fuel_gen (hour_utc, fuel_type, generation_mwh, source)
SELECT b.hour_utc, 'BAT', ROUND(b.discharge_mw)::int, 'ercot'
FROM clean.battery_hourly AS b
WHERE b.day >= '2024-10-23'
  AND b.hour_utc < (SELECT (replace(MIN(period), 'T', ' ') || ':00')::timestamp FROM raw.fuel_gen WHERE fueltype IN ('BAT', 'UES'));

-- capacity on a typo or missing day comes from the last good report before it
CREATE TABLE clean.battery_daily AS
WITH all_days AS (
    SELECT generate_series(MIN(day), MAX(day), interval '1 day')::date AS day
    FROM raw.esr_daily
),
good AS (
    SELECT *
    FROM raw.esr_daily
    WHERE day NOT IN (SELECT day FROM clean.day_flags WHERE problem = 'capacity typo')
),
totals AS (
    SELECT day,
           SUM(discharge_mw)   AS discharge_mwh,
           SUM(charge_mw)      AS charge_mwh,
           SUM(net_mw)         AS net_mwh,
           COUNT(*)            AS hours,
           COUNT(discharge_mw) AS split_hours
    FROM clean.battery_hourly
    GROUP BY day
)
SELECT a.day,
       c.installed_discharge_mw,
       c.total_discharge_mw,
       c.installed_charge_mw,
       c.total_charge_mw,
       (CASE WHEN c.day = a.day THEN 'report' ELSE 'day before' END)::varchar(10) AS capacity_source,
       e.peak_load_mw,
       e.peak_hour,
       t.discharge_mwh,
       t.charge_mwh,
       t.net_mwh,
       t.hours,
       t.split_hours
FROM all_days AS a
CROSS JOIN LATERAL (
    SELECT * FROM good WHERE good.day <= a.day ORDER BY good.day DESC LIMIT 1
) AS c
LEFT JOIN raw.esr_daily AS e ON e.day = a.day
LEFT JOIN totals AS t ON t.day = a.day;

ALTER TABLE clean.battery_daily ADD PRIMARY KEY (day);

-- on days eia copied, lost or mixed up its fuel mix, use ercot's plant output and the clean battery numbers
CREATE TEMP TABLE replaced_hours ON COMMIT DROP AS
SELECT g.hour_utc
FROM clean.grid_hourly AS g
WHERE g.day_central IN (SELECT day FROM clean.day_flags
                        WHERE problem IN ('copied day', 'fuel mix missing', 'charging taken twice'))
  AND g.day_central IN (SELECT day FROM raw.sced_fuel);

DELETE FROM clean.fuel_gen
WHERE hour_utc IN (SELECT hour_utc FROM replaced_hours);

INSERT INTO clean.fuel_gen (hour_utc, fuel_type, generation_mwh, source)
SELECT hour_utc, fuel_type, generation_mwh, 'ercot'
FROM raw.sced_fuel
WHERE hour_utc IN (SELECT hour_utc FROM replaced_hours)
UNION ALL
SELECT hour_utc, 'BAT', net_mw, 'ercot'
FROM clean.battery_hourly
WHERE hour_utc IN (SELECT hour_utc FROM replaced_hours);

-- single missing eia values come from the hour's balance: fuels = demand + interchange
CREATE TEMP TABLE fuel_hours ON COMMIT DROP AS
SELECT hour_utc, SUM(generation_mwh) AS fuel_mwh
FROM clean.fuel_gen
GROUP BY hour_utc;

UPDATE clean.grid_hourly AS g
SET demand_mwh = f.fuel_mwh - g.interchange_mwh,
    demand_with_charging_mwh = f.fuel_mwh - g.interchange_mwh
FROM fuel_hours AS f
WHERE f.hour_utc = g.hour_utc
  AND g.demand_mwh IS NULL
  AND g.interchange_mwh IS NOT NULL;

UPDATE clean.grid_hourly AS g
SET interchange_mwh = f.fuel_mwh - g.demand_mwh
FROM fuel_hours AS f
WHERE f.hour_utc = g.hour_utc
  AND g.interchange_mwh IS NULL
  AND g.demand_mwh IS NOT NULL;

UPDATE clean.grid_hourly AS g
SET net_generation_mwh = f.fuel_mwh
FROM fuel_hours AS f
WHERE f.hour_utc = g.hour_utc
  AND g.net_generation_mwh IS NULL;
