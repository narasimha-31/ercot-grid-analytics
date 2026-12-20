from datetime import date

import psycopg
import pytest

import refresh


def test_read_settings_file_and_environment(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("EIA_API_KEY=abc=1\nDB_NAME=ercot\n")
    monkeypatch.setenv("DB_NAME", "other")
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    settings = refresh.read_settings(str(env_file))
    assert settings["EIA_API_KEY"] == "abc=1"
    assert settings["DB_NAME"] == "other"


def test_connection_string_checks_the_certificate():
    text = refresh.connection_string({"DB_SERVER": "s", "DB_USER": "u", "DB_PASSWORD": "p"})
    assert "host=s" in text
    assert "dbname=ercot" in text
    assert "sslmode=verify-full" in text
    assert "sslrootcert=rds-ca.pem" in text


def test_connection_string_quotes_odd_passwords():
    text = refresh.connection_string({"DB_SERVER": "s", "DB_USER": "u", "DB_PASSWORD": "a b;c"})
    assert "password='a b;c'" in text


def test_connect_retries_then_succeeds():
    calls = []

    def fake_open(text):
        calls.append(text)
        if len(calls) < 3:
            raise psycopg.OperationalError("waking up")
        return "conn"

    assert refresh.connect("x", open_connection=fake_open, wait_seconds=0) == "conn"
    assert len(calls) == 3


def test_connect_gives_up():
    def fake_open(text):
        raise psycopg.OperationalError("down")

    with pytest.raises(psycopg.OperationalError):
        refresh.connect("x", open_connection=fake_open, tries=2, wait_seconds=0)


def test_start_from_steps_back_days():
    assert refresh.start_from("2026-11-11T05", 3) == "2026-11-08T05"


def test_fetch_eia_reads_every_page():
    urls = []

    def fake_get_json(url):
        urls.append(url)
        offset = int(url.split("offset=")[1].split("&")[0])
        size = min(5000, 12000 - offset)
        rows = []
        for i in range(size):
            rows.append({"period": str(offset + i)})
        return {"response": {"total": "12000", "data": rows}}

    rows = refresh.fetch_eia("region-data", "respondent", "2026-11-08T05", "k", fake_get_json)
    assert len(rows) == 12000
    assert len(urls) == 3
    assert "offset=10000" in urls[2]


def test_to_values_keeps_field_order():
    rows = [{"b": "2", "a": "1", "c": "3"}]
    assert refresh.to_values(rows, ["a", "b"]) == [("1", "2")]


def fake_weather(times, temps, hums):
    def get_json(url):
        return {"hourly": {"time": times, "temperature_2m": temps, "relative_humidity_2m": hums}}
    return get_json


def test_weather_keeps_only_past_hours():
    from datetime import datetime
    get_json = fake_weather(
        ["2026-12-13T10:00", "2026-12-13T11:00", "2026-12-13T12:00"], [50.0, 51.0, 52.0], [70, 71, 72]
    )
    rows = refresh.fetch_weather("Houston", 29.76, -95.37, "2026-12-10", datetime(2026, 12, 13, 11, 30), get_json)
    assert rows == [("Houston", "2026-12-13T10:00", "50.0", "70")]


def test_weather_values_are_text():
    from datetime import datetime
    get_json = fake_weather(["2026-12-13T10:00"], [55.3], [None])
    rows = refresh.fetch_weather("Austin", 30.27, -97.74, "2026-12-10", datetime(2026, 12, 13, 15, 0), get_json)
    assert rows == [("Austin", "2026-12-13T10:00", "55.3", None)]


def test_pick_start_ignores_dead_types():
    from datetime import datetime
    rows = [
        ("UES", datetime(2025, 12, 15, 6), 363),
        ("NG", datetime(2026, 12, 12, 5), 1),
        ("SUN", datetime(2026, 12, 13, 5), 0),
    ]
    start, ignored = refresh.pick_start(rows, 30)
    assert start == "2026-12-12T05"
    assert ignored == ["UES (363 days behind)"]


def test_pick_start_keeps_types_up_to_the_limit():
    from datetime import datetime
    rows = [("D", datetime(2026, 11, 13, 5), 30), ("DF", datetime(2026, 12, 13, 5), 0)]
    start, ignored = refresh.pick_start(rows, 30)
    assert start == "2026-11-13T05"
    assert ignored == []


def test_flags_message_lists_day_and_problem():
    flags = [(date(2026, 9, 3), "copied day"), (date(2026, 9, 3), "battery disagree")]
    assert refresh.flags_message(flags) == "2026-09-03 copied day; 2026-09-03 battery disagree"


def test_no_flags_no_message():
    assert refresh.flags_message([]) is None
