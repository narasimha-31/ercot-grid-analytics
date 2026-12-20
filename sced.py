import csv
import io
import json
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import esr
import refresh

TEXAS = ZoneInfo("America/Chicago")
# eia counts ercot's DSL units as gas
FUEL = {
    "CCGT90": "NG", "SCGT90": "NG", "GSREH": "NG", "CCLE90": "NG", "SCLE90": "NG",
    "GSSUP": "NG", "GSNONR": "NG", "DSL": "NG",
    "WIND": "WND", "PVGR": "SUN", "CLLIG": "COL", "NUC": "NUC", "HYDRO": "WAT",
}
SKIP = {"PWRSTR", "ESR"}
COLUMNS = ["day", "hour_utc", "fuel_type", "generation_mwh"]


def hour_end_utc(stamp, repeated):
    moment = datetime.strptime(stamp, "%m/%d/%Y %H:%M:%S")
    start = moment.replace(minute=0, second=0, fold=1 if repeated == "Y" else 0, tzinfo=TEXAS)
    return (start.astimezone(timezone.utc) + timedelta(hours=1)).replace(tzinfo=None)


def fuel_hours(lines, day):
    reader = csv.reader(lines)
    head = [name.strip() for name in next(reader)]
    type_column = head.index("Resource Type")
    output_column = head.index("Telemetered Net Output")
    totals = defaultdict(float)
    stamps = defaultdict(set)
    for row in reader:
        if datetime.strptime(row[0], "%m/%d/%Y %H:%M:%S").date() != day or row[type_column] in SKIP:
            continue
        hour = hour_end_utc(row[0], row[1])
        stamps[hour].add(row[0])
        if row[output_column]:
            totals[(hour, FUEL.get(row[type_column], "OTH"))] += float(row[output_column])
    values = []
    for (hour, fuel), total in sorted(totals.items()):
        values.append((day, hour, fuel, round(total / len(stamps[hour]))))
    return values


def days_to_fill(cursor):
    if cursor.execute("SELECT to_regclass('clean.day_flags')").fetchone()[0] is None:
        return []
    sql = "SELECT DISTINCT f.day FROM clean.day_flags AS f"
    sql += " WHERE f.problem IN ('copied day', 'fuel mix missing', 'charging taken twice') AND f.day <= current_date - 61"
    sql += " AND NOT EXISTS (SELECT 1 FROM raw.sced_fuel AS s WHERE s.day = f.day)"
    sql += " ORDER BY f.day LIMIT 2"
    return [row[0] for row in cursor.execute(sql).fetchall()]


# ercot posts each day's plant output 60 days later
def refresh_sced(cursor, settings, token):
    values = []
    for day in days_to_fill(cursor):
        start = (day + timedelta(days=60)).isoformat() + "T00:00:00"
        end = (day + timedelta(days=61)).isoformat() + "T00:00:00"
        path = "/archive/np3-965-er?postDatetimeFrom=" + start + "&postDatetimeTo=" + end
        listed = json.loads(esr.ercot_get(settings, token, path))["archives"]
        listed = [a for a in listed if a.get("friendlyName") == "60_Day_SCED_Disclosure"]
        if not listed:
            continue
        data = esr.ercot_get(settings, token, "/archive/np3-965-er?download=" + str(listed[0]["docId"]))
        archive = zipfile.ZipFile(io.BytesIO(data))
        name = [n for n in archive.namelist() if "Gen_Resource_Data" in n][0]
        values += fuel_hours(io.TextIOWrapper(archive.open(name), encoding="utf-8"), day)
    rows_new, rows_changed = refresh.upsert(cursor, "sced_fuel", ["hour_utc", "fuel_type"], COLUMNS, values)
    return len({value[0] for value in values})
