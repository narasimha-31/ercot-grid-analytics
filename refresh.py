import json
import os
import time
import urllib.request
from datetime import date, datetime, timedelta

import pyodbc

SETTING_NAMES = ["EIA_API_KEY", "DB_SERVER", "DB_NAME", "DB_USER", "DB_PASSWORD"]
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
    server = settings.get("DB_SERVER", "localhost")
    database = settings.get("DB_NAME", "ercot")
    text = "DRIVER={ODBC Driver 18 for SQL Server};"
    text += "SERVER=" + server + ";DATABASE=" + database + ";"
    if settings.get("DB_USER"):
        text += "UID=" + settings["DB_USER"] + ";PWD=" + settings["DB_PASSWORD"] + ";"
        text += "Encrypt=yes;TrustServerCertificate=no;"
    else:
        text += "Trusted_Connection=yes;TrustServerCertificate=yes;"
    return text


def connect(text, open_connection=pyodbc.connect, tries=4, wait_seconds=20):
    for attempt in range(1, tries + 1):
        try:
            return open_connection(text, timeout=60)
        except pyodbc.Error:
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


def split_batches(text):
    batches = []
    current = []
    for line in text.splitlines():
        if line.strip().upper() == "GO":
            batches.append("\n".join(current).strip())
            current = []
        else:
            current.append(line)
    batches.append("\n".join(current).strip())
    result = []
    for batch in batches:
        if batch != "":
            result.append(batch)
    return result


def run_sql_file(cursor, path):
    text = open(path, encoding="utf-8").read()
    for batch in split_batches(text):
        cursor.execute(batch)
        while cursor.nextset():
            pass


def main():
    settings = read_settings(".env")
    conn = connect(connection_string(settings))
    print(conn.execute("SELECT DB_NAME()").fetchone()[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
