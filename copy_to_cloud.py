import refresh

TABLES = {
    "grid_hourly": ["period", "type", "type_name", "value", "value_units"],
    "zone_demand": ["period", "subba", "subba_name", "value", "value_units"],
    "fuel_gen": ["period", "fueltype", "type_name", "value", "value_units"],
    "weather": ["city", "time", "temperature_f", "humidity_pct"],
}


def count_rows(cursor, table):
    return cursor.execute("SELECT COUNT(*) FROM raw." + table).fetchone()[0]


def copy_table(local, cloud, table, columns, batch_size=20000):
    if count_rows(cloud, table) > 0:
        print(table, "already has rows in the cloud, skipped")
        return
    names = ", ".join(columns)
    marks = ", ".join(["?"] * len(columns))
    local.execute("SELECT " + names + " FROM raw." + table)
    cloud.fast_executemany = True
    copied = 0
    while True:
        rows = local.fetchmany(batch_size)
        if len(rows) == 0:
            break
        cloud.executemany("INSERT INTO raw." + table + " (" + names + ") VALUES (" + marks + ")", rows)
        copied += len(rows)
        print(table, copied)
    cloud.commit()


def main():
    settings = refresh.read_settings(".env")
    if not settings.get("DB_USER"):
        print("add the DB_ settings to .env first")
        return 1
    local_conn = refresh.connect(refresh.connection_string({}))
    cloud_conn = refresh.connect(refresh.connection_string(settings))
    local = local_conn.cursor()
    cloud = cloud_conn.cursor()

    for table, columns in TABLES.items():
        copy_table(local, cloud, table, columns)

    all_match = True
    for table in TABLES:
        local_count = count_rows(local, table)
        cloud_count = count_rows(cloud, table)
        print(table, "local", local_count, "cloud", cloud_count)
        if local_count != cloud_count:
            all_match = False
    if all_match:
        print("all tables match")
        return 0
    print("counts differ")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
