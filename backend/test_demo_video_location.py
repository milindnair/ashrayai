from pathlib import Path
import json

import main


def test_fixed_demo_origin_overrides_typed_location(monkeypatch):
    monkeypatch.setattr(main, "DEMO_FIXED_GPS_ENABLED", True)
    monkeypatch.setattr(main, "DEMO_FIXED_GPS_LAT", 28.5725)
    monkeypatch.setattr(main, "DEMO_FIXED_GPS_LON", 77.2165)
    monkeypatch.setattr(main, "DEMO_FIXED_GPS_LABEL", "AIIMS Aurobindo Marg (demo)")
    monkeypatch.setattr(main, "_get_shelters", lambda: [])
    result = main._resolve_search_origin("Karol Bagh", None, None, False)
    assert result["latitude"] == 28.5725
    assert result["longitude"] == 77.2165
    assert result["source"] == "fixed_demo_gps"
    assert result["spoken_location_query"] == "Karol Bagh"


def test_demo_weather_override_returns_severe_current_weather_and_alert(monkeypatch, tmp_path):
    override_file = tmp_path / "demo_weather_override.json"
    override_file.write_text(json.dumps({
        "enabled": True,
        "current_weather": {"temperature_c": 4.0, "condition": "Thunderstorm"},
        "cold_wave_alert": {"alert_level": "COLD_WAVE_ALERT", "minimum_temperature_c": 2.0},
    }), encoding="utf-8")
    monkeypatch.setattr(main, "DEMO_WEATHER_OVERRIDE_PATH", override_file)
    current = main.current_weather(lat=28.5725, lon=77.2165)
    alert = main._open_meteo_weather_alert()
    assert current["condition"] == "Thunderstorm"
    assert current["demo_override"] is True
    assert alert["alert_level"] == "COLD_WAVE_ALERT"
    assert alert["demo_override"] is True


def test_demo_weather_override_removed_restores_real_provider_path(monkeypatch, tmp_path):
    override_file = tmp_path / "demo_weather_override.json"
    monkeypatch.setattr(main, "DEMO_WEATHER_OVERRIDE_PATH", override_file)
    assert main._read_demo_weather_override() is None


def test_demo_scenario_counters_preserve_reserved_and_unavailable():
    import demo_scenario

    row = {
        "shelter_id": "existing-test-shelter",
        "total_capacity": 100,
        "reserved_beds": 3,
        "unavailable_beds": 2,
    }
    changes = demo_scenario._make_updates(row, demo_scenario.PROFILES[0], 1)
    assert changes["available_beds"] == 1
    assert changes["occupied_beds"] == 94
    assert changes["occupied_beds"] + row["reserved_beds"] + row["unavailable_beds"] + changes["available_beds"] == 100
    assert changes["last_auto_overflow_sos_at"] is None


def test_demo_nearest_shelter_selection_never_invents_rows():
    import demo_scenario

    rows = [
        {"shelter_id": "existing-1", "latitude": 28.5725, "longitude": 77.2165, "total_capacity": 10},
        {"shelter_id": "existing-2", "latitude": 28.5730, "longitude": 77.2165, "total_capacity": 20},
        {"shelter_id": "far-away", "latitude": 19.0760, "longitude": 72.8777, "total_capacity": 30},
    ]
    selected = demo_scenario._nearest_rows(rows, 5)
    assert [row["shelter_id"] for row in selected] == ["existing-1", "existing-2"]


class _FakeTable:
    def __init__(self, rows):
        self.rows = rows

    def scan(self, **kwargs):
        return {"Items": self.rows}


class _FakeResource:
    def __init__(self, stays, reservations):
        self.tables = {"AshrayStays": _FakeTable(stays), "AshrayReservations": _FakeTable(reservations)}

    def Table(self, name):
        return self.tables[name]


def test_completed_reservations_are_treated_as_active_until_checked_out():
    import demo_scenario

    resource = _FakeResource(
        stays=[{"shelter_id": "s1", "status": "CHECKED_OUT"}],
        reservations=[
            {"shelter_id": "s1", "status": "COMPLETED"},
            {"shelter_id": "s2", "status": "RESERVED"},
        ],
    )
    assert demo_scenario._active_shelter_ids(resource) == {"s1", "s2"}
