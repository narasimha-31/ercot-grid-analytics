-- Numbers for the LinkedIn post: Texas solar grew, but gas for power did not fall.
-- Read-only. Compares the same calendar window in 2024, 2025 and 2026
-- (Jan 1 through the last complete day loaded in 2026), plus December month-to-date.

WITH cutoff AS (
    -- last complete day in the data (skip today's partial day)
    SELECT MAX(day_central) - 1 AS last_day FROM clean.grid_hourly
),
hours AS (
    SELECT g.hour_utc, g.day_central, g.hour_ending,
           EXTRACT(year FROM g.day_central)::int AS yr,
           g.demand_with_charging_mwh AS demand_mwh,
           SUM(f.generation_mwh) FILTER (WHERE f.fuel_type = 'SUN') AS solar_mwh,
           SUM(f.generation_mwh) FILTER (WHERE f.fuel_type = 'NG')  AS gas_mwh,
           SUM(f.generation_mwh) FILTER (WHERE f.fuel_type = 'BAT') AS battery_net_mwh,
           SUM(f.generation_mwh)                                    AS total_gen_mwh
    FROM clean.grid_hourly AS g
    JOIN clean.fuel_gen AS f ON f.hour_utc = g.hour_utc
    CROSS JOIN cutoff
    WHERE EXTRACT(year FROM g.day_central) IN (2024, 2025, 2026)
      AND to_char(g.day_central, 'MMDD') <= to_char(cutoff.last_day, 'MMDD')
    GROUP BY g.hour_utc, g.day_central, g.hour_ending, g.demand_with_charging_mwh
),
windows AS (
    SELECT 'Jan 1 - ' || to_char((SELECT last_day FROM cutoff), 'Mon DD') AS period, * FROM hours
    UNION ALL
    SELECT 'Dec 1 - ' || to_char((SELECT last_day FROM cutoff), 'Mon DD'), * FROM hours
    WHERE EXTRACT(month FROM day_central) = 12
)
SELECT period,
       yr,
       COUNT(DISTINCT day_central)                                         AS days,
       ROUND(SUM(demand_mwh)  / 1e6, 2)                                    AS demand_twh,
       ROUND(SUM(solar_mwh)   / 1e6, 2)                                    AS solar_twh,
       ROUND(SUM(gas_mwh)     / 1e6, 2)                                    AS gas_twh,
       ROUND(100.0 * SUM(solar_mwh) / SUM(total_gen_mwh), 1)               AS solar_share_pct,
       ROUND(100.0 * SUM(gas_mwh)   / SUM(total_gen_mwh), 1)               AS gas_share_pct,
       -- evening peak (hour ending 18-21 Central): sun is down, who carries the load?
       ROUND(100.0 * SUM(gas_mwh)   FILTER (WHERE hour_ending BETWEEN 18 AND 21)
                   / SUM(total_gen_mwh) FILTER (WHERE hour_ending BETWEEN 18 AND 21), 1) AS gas_share_evening_pct,
       ROUND(100.0 * SUM(solar_mwh) FILTER (WHERE hour_ending BETWEEN 18 AND 21)
                   / SUM(total_gen_mwh) FILTER (WHERE hour_ending BETWEEN 18 AND 21), 1) AS solar_share_evening_pct,
       -- midday (hour ending 11-15): solar peak, batteries charge
       ROUND(100.0 * SUM(solar_mwh) FILTER (WHERE hour_ending BETWEEN 11 AND 15)
                   / SUM(total_gen_mwh) FILTER (WHERE hour_ending BETWEEN 11 AND 15), 1) AS solar_share_midday_pct,
       ROUND(SUM(-battery_net_mwh) FILTER (WHERE battery_net_mwh < 0) / 1e6, 2) AS battery_charge_twh,
       ROUND(SUM(battery_net_mwh)  FILTER (WHERE battery_net_mwh > 0) / 1e6, 2) AS battery_discharge_twh,
       MAX(demand_mwh)                                                     AS peak_hour_demand_mw
FROM windows
GROUP BY period, yr
ORDER BY period DESC, yr;
