IF EXISTS (SELECT 1 FROM clean.grid_hourly WHERE demand_mwh < 15000 OR demand_mwh > 120000)
    THROW 50001, 'ERCOT demand outside 15,000 to 120,000 MWh', 1;

IF EXISTS (SELECT 1 FROM clean.zone_demand WHERE demand_mwh < 0 OR demand_mwh > 60000)
    THROW 50002, 'Zone demand below 0 or above 60,000 MWh', 1;

IF EXISTS (SELECT 1 FROM clean.weather WHERE temperature_f < -30 OR temperature_f > 125)
    THROW 50003, 'Temperature outside -30 to 125 F', 1;

IF EXISTS (SELECT 1 FROM clean.weather WHERE city NOT IN ('Houston', 'Dallas', 'San Antonio', 'Austin'))
    THROW 50004, 'Unknown city in weather', 1;

IF (SELECT SUM(CAST(value AS bigint)) FROM raw.fuel_gen)
   <> (SELECT SUM(CAST(generation_mwh AS bigint)) FROM clean.fuel_gen)
    THROW 50005, 'Fuel generation total in clean does not match raw', 1;

IF EXISTS (
    SELECT hour_utc
    FROM clean.weather
    WHERE hour_utc > DATEADD(hour, -48, (SELECT MAX(hour_utc) FROM clean.weather))
    GROUP BY hour_utc
    HAVING COUNT(DISTINCT city) < 4
)
    THROW 50006, 'Weather missing a city in the last 48 hours', 1;
