import json
import os
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

import psycopg
from psycopg.conninfo import make_conninfo

import esr
import sced

SETTING_NAMES = ["EIA_API_KEY", "DB_SERVER", "DB_NAME", "DB_USER", "DB_PASSWORD", "ERCOT_USERNAME", "ERCOT_PASSWORD", "ERCOT_KEY"]
EIA_URL = "https://api.eia.gov/v2/electricity/rto/"

CITIES = [
    ("Houston", 29.76, -95.37),
    ("Dallas", 32.78, -96.80),
    ("San Antonio", 29.42, -98.49),
    ("Austin", 30.27, -97.74),
]

SOURCES = [
    {
        "table": "grid_hourly",
        "route": "region-data",
        "facet": "respondent",
        "fields": ["period", "type", "type-name", "value", "value-units"],
        "columns": ["period", "type", "type_name", "value", "value_units"],
        "keys": ["period", "type"],
    },
    {
        "table": "zone_demand",
        "route": "region-sub-ba-data",
        "facet": "parent",
        "fields": ["period", "subba", "subba-name", "value", "value-units"],
        "columns": ["period", "subba", "subba_name", "value", "value_units"],
        "keys": ["period", "subba"],
    },
    {
        "table": "fuel_gen",
        "route": "fuel-type-data",
        "facet": "respondent",
        "fields": ["period", "fueltype", "type-name", "value", "value-units"],
        "columns": ["period", "fueltype", "type_name", "value", "value_units"],
        "keys": ["period", "fueltype"],
    },
]


def read_settings(path):
    settings = {}
    if os.path.exists(path):
        for line in open(path).read().splitlines():
            line = line.strip()
            if "=" in line:
                name, value = line.split("=", 1)
                settings[name.strip()] = value.strip()
    for name in SETTING_NAMES:
        if os.environ.get(name):
            settings[name] = os.environ[name]
    return settings


def connection_string(settings):
    return make_conninfo(
        host=settings["DB_SERVER"],
        port=5432,
        dbname=settings.get("DB_NAME", "ercot"),
        user=settings["DB_USER"],
        password=settings["DB_PASSWORD"],
        sslmode="verify-full",
        sslrootcert="rds-ca.pem",
        connect_timeout=60,
    )


def connect(text, open_connection=psycopg.connect, tries=4, wait_seconds=20):
    for attempt in range(1, tries + 1):
        try:
            return open_connection(text)
        except psycopg.OperationalError:
            if attempt == tries:
                raise
            time.sleep(wait_seconds)


def get_json(url):
    for attempt in range(1, 5):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return json.load(response)
        except OSError:
            if attempt == 4:
                raise
            time.sleep(10)


def start_from(latest, days):
    latest_time = datetime.strptime(latest, "%Y-%m-%dT%H")
    start = latest_time - timedelta(days=days)
    return start.strftime("%Y-%m-%dT%H")


def fetch_eia(route, facet, start, key, get_json):
    url = EIA_URL + route + "/data/?api_key=" + key
    url += "&frequency=hourly&data[0]=value"
    url += "&facets[" + facet + "][]=ERCO"
    url += "&start=" + start
    url += "&sort[0][column]=period&sort[0][direction]=asc"
    url += "&length=5000"
    rows = []
    total = 1
    while len(rows) < total:
        answer = get_json(url + "&offset=" + str(len(rows)))
        total = int(answer["response"]["total"])
        page = answer["response"]["data"]
        if len(page) == 0:
            break
        rows.extend(page)
    return rows


def to_values(rows, fields):
    values = []
    for row in rows:
        one = []
        for field in fields:
            one.append(row[field])
        values.append(tuple(one))
    return values


def as_text(value):
    if value is None:
        return None
    return str(value)


def fetch_weather(city, lat, lon, start_day, now_utc, get_json):
    days_back = (now_utc.date() - date.fromisoformat(start_day)).days
    days_back = max(1, min(days_back, 92))
    url = "https://api.open-meteo.com/v1/forecast"
    url += "?latitude=" + str(lat) + "&longitude=" + str(lon)
    url += "&hourly=temperature_2m,relative_humidity_2m"
    url += "&temperature_unit=fahrenheit&timezone=GMT"
    url += "&past_days=" + str(days_back) + "&forecast_days=1"
    hourly = get_json(url)["hourly"]
    this_hour = now_utc.strftime("%Y-%m-%dT%H:00")
    rows = []
    for i in range(len(hourly["time"])):
        hour = hourly["time"][i]
        if hour < this_hour:
            temperature = as_text(hourly["temperature_2m"][i])
            humidity = as_text(hourly["relative_humidity_2m"][i])
            rows.append((city, hour, temperature, humidity))
    return rows


def run_sql_file(cursor, path):
    cursor.execute(open(path, encoding="utf-8").read())


def upsert(cursor, table, keys, columns, values):
    raw_table = "raw." + table
    stage_table = "raw." + table + "_stage"
    cursor.execute("DELETE FROM " + stage_table)
    if len(values) > 0:
        slots = ", ".join(["%s"] * len(columns))
        cursor.executemany(
            "INSERT INTO " + stage_table + " (" + ", ".join(columns) + ") VALUES (" + slots + ")",
            values,
        )

    key_matches = []
    for key in keys:
        key_matches.append("s." + key + " = r." + key)
    join_on = " AND ".join(key_matches)

    other_columns = []
    for column in columns:
        if column not in keys:
            other_columns.append(column)

    set_parts = []
    differ_parts = []
    for column in other_columns:
        set_parts.append(column + " = s." + column)
        differ_parts.append("r." + column + " IS DISTINCT FROM s." + column)

    update_sql = "UPDATE " + raw_table + " AS r SET " + ", ".join(set_parts)
    update_sql += " FROM " + stage_table + " AS s"
    update_sql += " WHERE " + join_on + " AND (" + " OR ".join(differ_parts) + ")"
    cursor.execute(update_sql)
    rows_changed = cursor.rowcount

    insert_sql = "INSERT INTO " + raw_table + " (" + ", ".join(columns) + ")"
    insert_sql += " SELECT s." + ", s.".join(columns) + " FROM " + stage_table + " AS s"
    insert_sql += " WHERE NOT EXISTS (SELECT 1 FROM " + raw_table + " AS r WHERE " + join_on + ")"
    cursor.execute(insert_sql)
    rows_new = cursor.rowcount

    return rows_new, rows_changed


def latest_per_group(cursor, table, group_column, time_column):
    sql = "WITH latest_per_type AS ("
    sql += " SELECT " + group_column + " AS name,"
    sql += " (replace(left(MAX(" + time_column + "), 13), 'T', ' ') || ':00')::timestamp(0) AS latest"
    sql += " FROM raw." + table + " GROUP BY " + group_column + ")"
    sql += " SELECT name, latest,"
    sql += " (SELECT MAX(latest) FROM latest_per_type)::date - latest::date AS days_behind"
    sql += " FROM latest_per_type"
    return cursor.execute(sql).fetchall()


def pick_start(rows, max_days_behind):
    slowest = None
    ignored = []
    for name, latest, days_behind in rows:
        if days_behind > max_days_behind:
            ignored.append(name + " (" + str(days_behind) + " days behind)")
        elif slowest is None or latest < slowest:
            slowest = latest
    return slowest.strftime("%Y-%m-%dT%H"), ignored


def refresh_eia(cursor, source, key):
    rows = latest_per_group(cursor, source["table"], source["keys"][1], "period")
    latest, ignored = pick_start(rows, 30)
    start = start_from(latest, 3)
    eia_rows = fetch_eia(source["route"], source["facet"], start, key, get_json)
    values = to_values(eia_rows, source["fields"])
    rows_new, rows_changed = upsert(cursor, source["table"], source["keys"], source["columns"], values)
    return len(values), rows_new, rows_changed, ignored


def refresh_weather(cursor, now_utc):
    rows = latest_per_group(cursor, "weather", "city", "time")
    latest, ignored = pick_start(rows, 30)
    start_day = start_from(latest, 3)[:10]
    values = []
    for city, lat, lon in CITIES:
        values.extend(fetch_weather(city, lat, lon, start_day, now_utc, get_json))
    columns = ["city", "time", "temperature_f", "humidity_pct"]
    rows_new, rows_changed = upsert(cursor, "weather", ["city", "time"], columns, values)
    return len(values), rows_new, rows_changed, ignored


def count_missing_hours(cursor):
    sql = "SELECT EXTRACT(epoch FROM MAX(hour_utc) - MIN(hour_utc))::int / 3600 + 1 - COUNT(*)"
    sql += " FROM clean.grid_hourly"
    sql += " WHERE hour_utc >= (SELECT MAX(hour_utc) FROM clean.grid_hourly) - interval '30 days'"
    return cursor.execute(sql).fetchone()[0]


def ignored_message(ignored):
    if len(ignored) == 0:
        return None
    return "ignored " + ", ".join(ignored)


def recent_flags(cursor):
    sql = "SELECT day, problem FROM clean.day_flags"
    sql += " WHERE day >= (SELECT MAX(day_central) FROM clean.grid_hourly) - 3 ORDER BY day, problem"
    return cursor.execute(sql).fetchall()


def flags_message(flags):
    if len(flags) == 0:
        return None
    return "; ".join(f"{day} {problem}" for day, problem in flags)[:1000]


def close_dead_runs(cursor):
    sql = "UPDATE ops.run_log SET status = 'dead_run', finished_utc = now() AT TIME ZONE 'utc', message = 'a dead run'"
    sql += " WHERE finished_utc IS NULL AND started_utc < now() AT TIME ZONE 'utc' - interval '1 hour'"
    return cursor.execute(sql).rowcount


def main():
    settings = read_settings(".env")
    key = settings["EIA_API_KEY"]
    conn = connect(connection_string(settings))
    cursor = conn.cursor()

    # one refresh at a time
    cursor.execute("SELECT pg_advisory_lock(1)")
    run_sql_file(cursor, "sql/ops.sql")
    dead = close_dead_runs(cursor)
    conn.commit()
    if dead > 0:
        print("closed", dead, "dead runs")
    run_id = cursor.execute(
        "INSERT INTO ops.run_log (started_utc, status) VALUES (now() AT TIME ZONE 'utc', 'running') RETURNING run_id"
    ).fetchone()[0]
    conn.commit()

    try:
        results = []
        for source in SOURCES:
            downloaded, rows_new, rows_changed, ignored = refresh_eia(cursor, source, key)
            results.append((source["table"], downloaded, rows_new, rows_changed, ignored_message(ignored)))
            print(source["table"], "downloaded", downloaded, "new", rows_new, "changed", rows_changed, "ignored", ignored)

        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        downloaded, rows_new, rows_changed, ignored = refresh_weather(cursor, now_utc)
        results.append(("weather", downloaded, rows_new, rows_changed, ignored_message(ignored)))
        print("weather downloaded", downloaded, "new", rows_new, "changed", rows_changed, "ignored", ignored)

        battery_error = None
        if settings.get("ERCOT_KEY"):
            try:
                with conn.transaction():
                    reports, days_new, days_changed, warnings = esr.refresh_esr(cursor, settings)
                results.append(("esr", reports, days_new, days_changed, "; ".join(warnings)[:1000] or None))
                print("esr reports", reports, "new", days_new, "changed", days_changed, "warnings", warnings)
            except Exception as error:
                battery_error = str(error)[:1000]
                print("esr failed:", battery_error)
            try:
                with conn.transaction():
                    days = sced.refresh_sced(cursor, settings, esr.get_token(settings))
                if days:
                    results.append(("sced_fuel", days, None, None, None))
                print("sced fuel days", days)
            except Exception as error:
                battery_error = (battery_error or "") + "sced: " + str(error)[:900]
                print("sced failed:", error)

        run_sql_file(cursor, "sql/clean.sql")
        run_sql_file(cursor, "sql/checks.sql")
        missing_hours = count_missing_hours(cursor)
        flags = recent_flags(cursor)
        if flags:
            results.append(("flags", len(flags), None, None, flags_message(flags)))
            print("data flags:", flags_message(flags))

        for table, downloaded, rows_new, rows_changed, message in results:
            cursor.execute(
                "INSERT INTO ops.run_log (started_utc, finished_utc, status, source, rows_downloaded, rows_new, rows_changed, message)"
                " SELECT started_utc, now() AT TIME ZONE 'utc', 'ok', %s, %s, %s, %s, %s FROM ops.run_log WHERE run_id = %s",
                (table, downloaded, rows_new, rows_changed, message, run_id),
            )
        if battery_error:
            cursor.execute(
                "INSERT INTO ops.run_log (started_utc, finished_utc, status, source, message)"
                " SELECT started_utc, now() AT TIME ZONE 'utc', 'failed', 'esr', %s FROM ops.run_log WHERE run_id = %s",
                (battery_error, run_id),
            )
        cursor.execute(
            "UPDATE ops.run_log SET finished_utc = now() AT TIME ZONE 'utc', status = 'ok', missing_hours = %s WHERE run_id = %s",
            (missing_hours, run_id),
        )
        conn.commit()
        print("ok, missing hours in last 30 days:", missing_hours)
        return 0
    except Exception as error:
        conn.rollback()
        message = str(error).replace(key, "***")[:1000]
        cursor.execute(
            "UPDATE ops.run_log SET finished_utc = now() AT TIME ZONE 'utc', status = 'failed', message = %s WHERE run_id = %s",
            (message, run_id),
        )
        conn.commit()
        print("failed:", message)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
