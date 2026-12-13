import os
import time

import pyodbc

SETTING_NAMES = ["EIA_API_KEY", "DB_SERVER", "DB_NAME", "DB_USER", "DB_PASSWORD"]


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


def main():
    settings = read_settings(".env")
    conn = connect(connection_string(settings))
    print(conn.execute("SELECT DB_NAME()").fetchone()[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
