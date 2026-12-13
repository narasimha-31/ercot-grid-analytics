import pyodbc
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


def test_connection_string_local():
    text = refresh.connection_string({})
    assert "Trusted_Connection=yes" in text
    assert "SERVER=localhost" in text
    assert "DATABASE=ercot" in text


def test_connection_string_azure():
    text = refresh.connection_string({"DB_SERVER": "s", "DB_USER": "u", "DB_PASSWORD": "p"})
    assert "UID=u" in text
    assert "PWD=p" in text
    assert "Encrypt=yes" in text
    assert "Trusted_Connection" not in text


def test_connect_retries_then_succeeds():
    calls = []

    def fake_open(text, timeout):
        calls.append(text)
        if len(calls) < 3:
            raise pyodbc.Error("paused")
        return "conn"

    assert refresh.connect("x", open_connection=fake_open, wait_seconds=0) == "conn"
    assert len(calls) == 3


def test_connect_gives_up():
    def fake_open(text, timeout):
        raise pyodbc.Error("down")

    with pytest.raises(pyodbc.Error):
        refresh.connect("x", open_connection=fake_open, tries=2, wait_seconds=0)
