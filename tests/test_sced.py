from datetime import date, datetime

import sced


def test_hour_end_utc_normal_day():
    assert sced.hour_end_utc("09/03/2026 19:05:18", "N") == datetime(2026, 9, 4, 1, 0)


def test_hour_end_utc_repeated_fall_back_hour():
    assert sced.hour_end_utc("11/01/2026 01:05:18", "N") == datetime(2026, 11, 1, 7, 0)
    assert sced.hour_end_utc("11/01/2026 01:05:18", "Y") == datetime(2026, 11, 1, 8, 0)


def test_fuel_hours_maps_types_and_averages():
    lines = [
        "SCED Time Stamp,Repeated Hour Flag,Resource Name,Resource Type,Telemetered Net Output",
        "09/03/2026 19:05:18,N,A,CCGT90,500",
        "09/03/2026 19:05:18,N,B,DSL,100",
        "09/03/2026 19:05:18,N,C,PWRSTR,900",
        "09/03/2026 19:10:18,N,A,CCGT90,700",
        "09/03/2026 19:10:18,N,D,WIND,300",
        "09/04/2026 00:00:18,N,A,CCGT90,999",
    ]
    assert sced.fuel_hours(lines, date(2026, 9, 3)) == [
        (date(2026, 9, 3), datetime(2026, 9, 4, 1, 0), "NG", 650),
        (date(2026, 9, 3), datetime(2026, 9, 4, 1, 0), "WND", 150),
    ]
