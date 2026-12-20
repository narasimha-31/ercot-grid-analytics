CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS raw.grid_hourly_stage (LIKE raw.grid_hourly);
CREATE TABLE IF NOT EXISTS raw.zone_demand_stage (LIKE raw.zone_demand);
CREATE TABLE IF NOT EXISTS raw.fuel_gen_stage (LIKE raw.fuel_gen);
CREATE TABLE IF NOT EXISTS raw.weather_stage (LIKE raw.weather);

CREATE TABLE IF NOT EXISTS raw.esr_daily (
    day                    date PRIMARY KEY,
    installed_discharge_mw int,
    total_discharge_mw     int,
    installed_charge_mw    int,
    total_charge_mw        int,
    peak_load_mw           int,
    peak_hour              smallint,
    discharge_at_peak_mw   int,
    charge_at_peak_mw      int,
    doc_id                 bigint
);

CREATE TABLE IF NOT EXISTS raw.esr_hourly (
    day           date,
    hour_ending   smallint,
    discharge_pct numeric(4,1),
    charge_pct    numeric(4,1),
    PRIMARY KEY (day, hour_ending)
);

CREATE TABLE IF NOT EXISTS raw.esr_dispatch (
    day          date,
    hour_ending  smallint,
    discharge_mw numeric(7,1),
    charge_mw    numeric(7,1),
    PRIMARY KEY (day, hour_ending)
);

CREATE TABLE IF NOT EXISTS raw.esr_daily_stage (LIKE raw.esr_daily);
CREATE TABLE IF NOT EXISTS raw.esr_hourly_stage (LIKE raw.esr_hourly);
CREATE TABLE IF NOT EXISTS raw.esr_dispatch_stage (LIKE raw.esr_dispatch);

CREATE TABLE IF NOT EXISTS raw.sced_fuel (
    day            date,
    hour_utc       timestamp(0),
    fuel_type      varchar(5),
    generation_mwh int,
    PRIMARY KEY (hour_utc, fuel_type)
);

CREATE TABLE IF NOT EXISTS raw.sced_fuel_stage (LIKE raw.sced_fuel);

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
