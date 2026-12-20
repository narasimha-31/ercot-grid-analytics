from datetime import date

import esr


def good_report():
    discharge = {hour: 1.0 for hour in range(1, 25)}
    discharge[8] = 24.6
    return {
        "day": date(2026, 12, 18),
        "installed_discharge_mw": 22696,
        "total_discharge_mw": 23918,
        "installed_charge_mw": 22555,
        "total_charge_mw": 23777,
        "peak_load_mw": 61543,
        "peak_hour": 8,
        "discharge_at_peak_mw": 5579,
        "charge_at_peak_mw": 77,
        "discharge_pct": discharge,
        "charge_pct": {hour: 0.3 for hour in range(1, 25)},
    }


def test_good_report_has_no_problems():
    assert esr.broken_report(good_report()) == []


def test_missing_daily_value_breaks():
    report = good_report()
    report["installed_charge_mw"] = None
    assert esr.broken_report(report) == ["installed_charge_mw missing"]


def test_peak_hour_mismatch_breaks():
    report = good_report()
    report["discharge_pct"][8] = 22.0
    assert esr.broken_report(report) == ["peak hour 4993 MW vs stated 5579"]


def test_too_few_hours_breaks():
    report = good_report()
    report["charge_pct"] = {hour: 0.3 for hour in range(1, 13)}
    assert esr.broken_report(report) == ["12 charge hours"]


def test_hidden_zero_at_peak_counts_as_zero():
    report = good_report()
    report["discharge_pct"][8] = None
    report["discharge_at_peak_mw"] = 3
    assert esr.broken_report(report) == []


def test_odd_report_warns_on_capacity_jump_and_short_day():
    report = good_report()
    report["discharge_pct"] = {hour: report["discharge_pct"][hour] for hour in range(1, 23)}
    report["charge_pct"] = {hour: 0.3 for hour in range(1, 23)}
    assert esr.odd_report(report, 10558) == ["capacity 10558 -> 22696 MW", "22 hours"]


def test_normal_report_has_no_warnings():
    assert esr.odd_report(good_report(), 22646) == []


def test_dispatch_hours_average_and_flip_charge():
    rows = [
        {"SCEDTimestamp": "2026-03-08T19:05:18", "repeatHourFlag": False, "sumBasePointESRDischarge": 4000.0, "sumBasePointESRCharge": -100.0},
        {"SCEDTimestamp": "2026-03-08T19:10:18", "repeatHourFlag": False, "sumBasePointESRDischarge": 4200.0, "sumBasePointESRCharge": -50.0},
        {"SCEDTimestamp": "2026-11-01T01:05:18", "repeatHourFlag": True, "sumBasePointESRDischarge": 9.0, "sumBasePointESRCharge": -9.0},
    ]
    assert esr.dispatch_hours(rows) == [(date(2026, 3, 8), 20, 4100.0, 75.0)]
