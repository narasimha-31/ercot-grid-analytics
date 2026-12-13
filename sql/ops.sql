IF SCHEMA_ID('ops') IS NULL EXEC('CREATE SCHEMA ops');
GO

IF OBJECT_ID('raw.grid_hourly_stage') IS NULL
    SELECT * INTO raw.grid_hourly_stage FROM raw.grid_hourly WHERE 1 = 0;
IF OBJECT_ID('raw.zone_demand_stage') IS NULL
    SELECT * INTO raw.zone_demand_stage FROM raw.zone_demand WHERE 1 = 0;
IF OBJECT_ID('raw.fuel_gen_stage') IS NULL
    SELECT * INTO raw.fuel_gen_stage FROM raw.fuel_gen WHERE 1 = 0;
IF OBJECT_ID('raw.weather_stage') IS NULL
    SELECT * INTO raw.weather_stage FROM raw.weather WHERE 1 = 0;
GO

IF OBJECT_ID('ops.run_log') IS NULL
CREATE TABLE ops.run_log (
    run_id          int IDENTITY PRIMARY KEY,
    started_utc     datetime2(0)  NOT NULL,
    finished_utc    datetime2(0)  NULL,
    status          varchar(10)   NOT NULL,
    source          varchar(20)   NULL,
    rows_downloaded int           NULL,
    rows_new        int           NULL,
    rows_changed    int           NULL,
    missing_hours   int           NULL,
    message         varchar(1000) NULL
);
GO
