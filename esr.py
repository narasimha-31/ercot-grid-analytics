import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import pypdf

import refresh

TOKEN_URL = "https://ercotb2c.b2clogin.com/ercotb2c.onmicrosoft.com/B2C_1_PUBAPI-ROPC-FLOW/oauth2/v2.0/token"
CLIENT_ID = "fec253ea-0d06-4272-a5e6-b478baeecd70"
BASE = "https://api.ercot.com/api/public-reports"
PDF_FOLDER = os.path.join("data", "raw", "esr")


def get_token(settings):
    form = urllib.parse.urlencode({
        "username": settings["ERCOT_USERNAME"],
        "password": settings["ERCOT_PASSWORD"],
        "grant_type": "password",
        "scope": "openid " + CLIENT_ID + " offline_access",
        "client_id": CLIENT_ID,
        "response_type": "id_token",
    }).encode()
    answer = urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=form), timeout=60)
    return json.load(answer)["id_token"]


def ercot_get(settings, token, path):
    request = urllib.request.Request(BASE + path)
    request.add_header("Ocp-Apim-Subscription-Key", settings["ERCOT_KEY"])
    request.add_header("Authorization", "Bearer " + token)
    for attempt in range(5):
        try:
            return urllib.request.urlopen(request, timeout=120).read()
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 4:
                raise
            time.sleep(30)


def list_reports(settings, token):
    reports = []
    page = 1
    while True:
        answer = json.loads(ercot_get(settings, token, "/archive/np4-765-er?size=500&page=" + str(page)))
        reports += answer["archives"]
        if page >= answer["_meta"]["totalPages"]:
            return reports
        page += 1


def download_all(settings):
    os.makedirs(PDF_FOLDER, exist_ok=True)
    token = get_token(settings)
    token_time = time.time()
    reports = list_reports(settings, token)
    print(len(reports), "reports listed")
    saved = 0
    for report in reports:
        path = os.path.join(PDF_FOLDER, str(report["docId"]) + ".pdf")
        if os.path.exists(path):
            continue
        if time.time() - token_time > 50 * 60:
            token = get_token(settings)
            token_time = time.time()
        data = ercot_get(settings, token, "/archive/np4-765-er?download=" + str(report["docId"]))
        with open(path, "wb") as file:
            file.write(data)
        saved += 1
        if saved % 50 == 0:
            print(saved, "saved", flush=True)
        time.sleep(2.2)
    print("done,", saved, "new files")


def number_after(label, text):
    found = re.search(re.escape(label) + r"[^\d\n]*([\d,]+)", text)
    if found is None:
        return None
    return int(found.group(1).replace(",", ""))


def hourly_percents(page):
    charts = {"discharge": {"axis": [], "labels": []}, "charge": {"axis": [], "labels": []}}
    current = None

    def visit(text, cm, tm, font, size):
        nonlocal current
        text = text.strip()
        if text.startswith("Actual ESR Discharging Output as a Percentage"):
            current = charts["discharge"]
        elif text.startswith("Actual ESR Charging Output as a Percentage"):
            current = charts["charge"]
        elif current is not None and cm[4] == 0:
            if re.fullmatch(r"\d\d\*?", text):
                current["axis"].append((tm[4], text))
            elif re.fullmatch(r"\d+\.\d%", text):
                current["labels"].append((tm[4], float(text[:-1])))

    page.extract_text(visitor_text=visit)
    result = {}
    for name, chart in charts.items():
        values = {int(text[:2]): None for _, text in chart["axis"]}
        for x, value in chart["labels"]:
            gaps = [abs(axis_x - (x + 5)) for axis_x, _ in chart["axis"]]
            nearest = gaps.index(min(gaps))
            hour = int(chart["axis"][nearest][1][:2])
            if min(gaps) > 8 or values[hour] is not None:
                raise ValueError("label at x=" + str(x) + " does not fit one hour")
            values[hour] = value
        result[name] = values
    return result


def read_report(path):
    reader = pypdf.PdfReader(path)
    pages = [page.extract_text() for page in reader.pages]
    first = pages[0]
    day = re.search(r"ESR Integration Report\s*:\s*(\d\d/\d\d/\d{4})", first).group(1)
    hourly_page = [i for i, page in enumerate(pages) if "Actual ESR Charging Output as a Percentage" in page][0]
    hourly = hourly_percents(reader.pages[hourly_page])
    return {
        "day": datetime.strptime(day, "%m/%d/%Y").date(),
        "installed_discharge_mw": number_after("Installed ESR Discharge Capacity", first),
        "total_discharge_mw": number_after("Total ESR Discharge Capacity", first),
        "installed_charge_mw": number_after("Installed ESR Charge Capacity", first),
        "total_charge_mw": number_after("Total ESR Charge Capacity", first),
        "peak_load_mw": number_after("Peak Load ", first),
        "peak_hour": number_after("Peak Load Hour (HE)", first),
        "discharge_at_peak_mw": number_after("ESR Discharge at Peak Load Hour", first),
        "charge_at_peak_mw": number_after("ESR Charge at Peak Load Hour", first),
        "discharge_pct": hourly["discharge"],
        "charge_pct": hourly["charge"],
    }


DAILY_COLUMNS = ["day", "installed_discharge_mw", "total_discharge_mw", "installed_charge_mw", "total_charge_mw",
                 "peak_load_mw", "peak_hour", "discharge_at_peak_mw", "charge_at_peak_mw"]
HOURLY_COLUMNS = ["day", "hour_ending", "discharge_pct", "charge_pct"]


def broken_report(report):
    problems = []
    for column in DAILY_COLUMNS:
        if report[column] is None:
            problems.append(column + " missing")
    if problems:
        return problems
    for name in ["discharge", "charge"]:
        hours = len(report[name + "_pct"])
        if hours < 20 or hours > 25:
            problems.append(str(hours) + " " + name + " hours")
    peak_pct = report["discharge_pct"].get(report["peak_hour"]) or 0
    capacity = report["installed_discharge_mw"]
    computed = round(peak_pct * capacity / 100)
    if abs(computed - report["discharge_at_peak_mw"]) > 0.05 * capacity / 100 + 1:
        problems.append("peak hour " + str(computed) + " MW vs stated " + str(report["discharge_at_peak_mw"]))
    return problems


def odd_report(report, capacity_day_before):
    warnings = []
    capacity = report["installed_discharge_mw"]
    if capacity_day_before and abs(capacity - capacity_day_before) > 0.2 * capacity_day_before:
        warnings.append("capacity " + str(capacity_day_before) + " -> " + str(capacity) + " MW")
    hours = len(report["discharge_pct"])
    if hours < 23:
        warnings.append(str(hours) + " hours")
    return warnings


def daily_values(reports):
    return [[report[column] for column in DAILY_COLUMNS] + [report["doc_id"]] for report in reports]


def hourly_values(reports):
    values = []
    for report in reports:
        for hour in sorted(set(report["discharge_pct"]) | set(report["charge_pct"])):
            values.append((report["day"], hour, report["discharge_pct"].get(hour), report["charge_pct"].get(hour)))
    return values


def refresh_esr(cursor, settings):
    known = {row[0] for row in cursor.execute("SELECT doc_id FROM raw.esr_daily").fetchall()}
    token = get_token(settings)
    listed = json.loads(ercot_get(settings, token, "/archive/np4-765-er?size=7"))["archives"]
    reports = []
    for item in listed:
        if item["docId"] in known:
            continue
        report = read_report(io.BytesIO(ercot_get(settings, token, "/archive/np4-765-er?download=" + str(item["docId"]))))
        report["doc_id"] = item["docId"]
        problems = broken_report(report)
        if problems:
            raise ValueError("battery report " + str(report["day"]) + ": " + "; ".join(problems))
        reports.append(report)
    warnings = []
    for report in reports:
        before = cursor.execute(
            "SELECT installed_discharge_mw FROM raw.esr_daily WHERE day < %s ORDER BY day DESC LIMIT 1",
            (report["day"],)).fetchone()
        for warning in odd_report(report, before[0] if before else None):
            warnings.append(str(report["day"]) + " " + warning)
    days_new, days_changed = refresh.upsert(cursor, "esr_daily", ["day"], DAILY_COLUMNS + ["doc_id"], daily_values(reports))
    refresh.upsert(cursor, "esr_hourly", ["day", "hour_ending"], HOURLY_COLUMNS, hourly_values(reports))
    return len(reports), days_new, days_changed, warnings


def load_all(settings):
    reports = []
    for name in sorted(os.listdir(PDF_FOLDER)):
        report = read_report(os.path.join(PDF_FOLDER, name))
        report["doc_id"] = int(name.split(".")[0])
        reports.append(report)
    with refresh.connect(refresh.connection_string(settings)) as connection:
        cursor = connection.cursor()
        refresh.run_sql_file(cursor, "sql/ops.sql")
        cursor.execute("DELETE FROM raw.esr_hourly")
        cursor.execute("DELETE FROM raw.esr_daily")
        refresh.upsert(cursor, "esr_daily", ["day"], DAILY_COLUMNS + ["doc_id"], daily_values(reports))
        refresh.upsert(cursor, "esr_hourly", ["day", "hour_ending"], HOURLY_COLUMNS, hourly_values(reports))
        connection.commit()
    print(len(reports), "days loaded")


if __name__ == "__main__":
    settings = refresh.read_settings(".env")
    if sys.argv[1:] == ["download"]:
        download_all(settings)
    if sys.argv[1:] == ["load"]:
        load_all(settings)
