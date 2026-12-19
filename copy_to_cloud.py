import pyodbc

import refresh

LOCAL = "DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost;DATABASE=ercot;Trusted_Connection=yes;TrustServerCertificate=yes;"

TABLES = {
    "grid_hourly": ["period", "type", "type_name", "value", "value_units"],
    "zone_demand": ["period", "subba", "subba_name", "value", "value_units"],
    "fuel_gen": ["period", "fueltype", "type_name", "value", "value_units"],
    "weather": ["city", "time", "temperature_f", "humidity_pct"],
}


def count_tables(cursor):
    sql = "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'raw'"
    return cursor.execute(sql).fetchone()[0]


def count_rows(cursor, table):
    return cursor.execute("SELECT COUNT(*) FROM raw." + table).fetchone()[0]


def copy_table(local, cloud, table, columns):
    if count_rows(cloud, table) > 0:
        print(table, "already has rows in the cloud, skipped")
        return
    names = ", ".join(columns)
    local.execute("SELECT " + names + " FROM raw." + table)
    with cloud.copy("COPY raw." + table + " (" + names + ") FROM STDIN") as copy:
        for row in local:
            copy.write_row(tuple(row))
    print(table, "copied")


def main():
    settings = refresh.read_settings(".env")
    local = pyodbc.connect(LOCAL).cursor()
    cloud_conn = refresh.connect(refresh.connection_string(settings))
    cloud = cloud_conn.cursor()

    if count_tables(cloud) == 0:
        refresh.run_sql_file(cloud, "sql/create_raw.sql")
    for table, columns in TABLES.items():
        copy_table(local, cloud, table, columns)
    cloud_conn.commit()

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
