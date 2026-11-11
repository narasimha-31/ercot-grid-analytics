IF DB_ID('ercot') IS NULL CREATE DATABASE ercot;
GO
USE ercot;
GO
IF SCHEMA_ID('raw') IS NULL EXEC('CREATE SCHEMA raw');
GO
-- raw keeps everything as text, typing happens in the clean step
DROP TABLE IF EXISTS raw.zone_demand, raw.grid_hourly, raw.fuel_gen, raw.weather;

CREATE TABLE raw.zone_demand (
    period      varchar(13),
    subba       varchar(10),
    subba_name  varchar(50),
    value       varchar(20),
    value_units varchar(30)
);

CREATE TABLE raw.grid_hourly (
    period      varchar(13),
    type        varchar(10),
    type_name   varchar(50),
    value       varchar(20),
    value_units varchar(30)
);

CREATE TABLE raw.fuel_gen (
    period      varchar(13),
    fueltype    varchar(10),
    type_name   varchar(50),
    value       varchar(20),
    value_units varchar(30)
);

CREATE TABLE raw.weather (
    city          varchar(20),
    time          varchar(16),
    temperature_f varchar(10),
    humidity_pct  varchar(10)
);
