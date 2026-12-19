CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS raw.grid_hourly_stage (LIKE raw.grid_hourly);
CREATE TABLE IF NOT EXISTS raw.zone_demand_stage (LIKE raw.zone_demand);
CREATE TABLE IF NOT EXISTS raw.fuel_gen_stage (LIKE raw.fuel_gen);
CREATE TABLE IF NOT EXISTS raw.weather_stage (LIKE raw.weather);

CREATE TABLE IF NOT EXISTS ops.run_log (
    run_id          int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_utc     timestamp(0)  NOT NULL,
    finished_utc    timestamp(0)  NULL,
    status          varchar(10)   NOT NULL,
    source          varchar(20)   NULL,
    rows_downloaded int           NULL,
    rows_new        int           NULL,
    rows_changed    int           NULL,
    missing_hours   int           NULL,
    message         varchar(1000) NULL
);
