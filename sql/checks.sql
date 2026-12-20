DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM clean.grid_hourly WHERE demand_mwh < 15000 OR demand_mwh > 120000) THEN
        RAISE EXCEPTION 'ERCOT demand outside 15,000 to 120,000 MWh';
    END IF;

    IF EXISTS (SELECT 1 FROM clean.zone_demand WHERE demand_mwh < 0 OR demand_mwh > 60000) THEN
        RAISE EXCEPTION 'Zone demand below 0 or above 60,000 MWh';
    END IF;

    IF EXISTS (SELECT 1 FROM clean.weather WHERE temperature_f < -30 OR temperature_f > 125) THEN
        RAISE EXCEPTION 'Temperature outside -30 to 125 F';
    END IF;

    IF EXISTS (SELECT 1 FROM clean.weather WHERE city NOT IN ('Houston', 'Dallas', 'San Antonio', 'Austin')) THEN
        RAISE EXCEPTION 'Unknown city in weather';
    END IF;

    IF (SELECT SUM(value::bigint) FROM raw.fuel_gen
        WHERE (replace(period, 'T', ' ') || ':00')::timestamp
              NOT IN (SELECT hour_utc FROM clean.fuel_gen WHERE source = 'ercot'))
       <> (SELECT SUM(generation_mwh) FROM clean.fuel_gen
           WHERE source = 'eia'
             AND hour_utc NOT IN (SELECT hour_utc FROM clean.fuel_gen WHERE source = 'ercot')) THEN
        RAISE EXCEPTION 'Fuel generation total in clean does not match raw';
    END IF;

    IF EXISTS (
        SELECT hour_utc
        FROM clean.weather
        WHERE hour_utc > (SELECT MAX(hour_utc) FROM clean.weather) - interval '48 hours'
        GROUP BY hour_utc
        HAVING COUNT(DISTINCT city) < 4
    ) THEN
        RAISE EXCEPTION 'Weather missing a city in the last 48 hours';
    END IF;
END $$;
