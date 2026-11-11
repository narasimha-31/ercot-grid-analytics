import csv, json, sys, time, urllib.request
from datetime import date, timedelta
from pathlib import Path

RAW = Path("data/raw")
EIA = "https://api.eia.gov/v2/electricity/rto"
KEY = Path(".env").read_text().strip().split("=", 1)[1]
CITIES = {
    "Houston": (29.76, -95.37),
    "Dallas": (32.78, -96.80),
    "San Antonio": (29.42, -98.49),
    "Austin": (30.27, -97.74),
}


def get(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except OSError:
            if attempt == 3:
                raise
            time.sleep(5)


def pull_eia(route, facet, cols, name):
    url = (f"{EIA}/{route}/data/?api_key={KEY}&frequency=hourly&data[0]=value"
           f"&facets[{facet}][]=ERCO&length=5000"
           f"&sort[0][column]=period&sort[0][direction]=asc"
           f"&sort[1][column]={cols[1]}&sort[1][direction]=asc")
    n, total = 0, 1
    with open(RAW / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        while n < total:
            r = get(f"{url}&offset={n}")["response"]
            total = int(r["total"])
            w.writerows([d[c] for c in cols] for d in r["data"])
            n += len(r["data"])
            print(f"\r{name} {n}/{total}", end="", flush=True)
            time.sleep(0.25)
    print()
    assert n == total, f"{name}: got {n}, api says {total}"


def pull_weather():
    end = date.today() - timedelta(days=1)
    n = 0
    with open(RAW / "weather.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["city", "time", "temperature_f", "humidity_pct"])
        for city, (lat, lon) in CITIES.items():
            h = get("https://archive-api.open-meteo.com/v1/archive"
                    f"?latitude={lat}&longitude={lon}&start_date=2019-01-01&end_date={end}"
                    "&hourly=temperature_2m,relative_humidity_2m&temperature_unit=fahrenheit")["hourly"]
            assert len(h["time"]) == len(h["temperature_2m"]) > 60000, city
            w.writerows((city, t, temp, hum) for t, temp, hum in
                        zip(h["time"], h["temperature_2m"], h["relative_humidity_2m"]))
            n += len(h["time"])
    print("weather", n)


JOBS = {
    "weather": pull_weather,
    "grid_hourly": lambda: pull_eia("region-data", "respondent", ["period", "type", "type-name", "value", "value-units"], "grid_hourly"),
    "zone_demand": lambda: pull_eia("region-sub-ba-data", "parent", ["period", "subba", "subba-name", "value", "value-units"], "zone_demand"),
    "fuel_gen": lambda: pull_eia("fuel-type-data", "respondent", ["period", "fueltype", "type-name", "value", "value-units"], "fuel_gen"),
}

RAW.mkdir(parents=True, exist_ok=True)
for name in sys.argv[1:] or JOBS:
    JOBS[name]()
