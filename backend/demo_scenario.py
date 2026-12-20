#!/usr/bin/env python3
"""Apply/restore a reversible, non-destructive AshrayAI video-demo scenario.

This script NEVER creates, truncates, deletes, or re-seeds DynamoDB tables/rows.
It scans existing AshrayShelters rows and updates operational fields only.
A local JSON snapshot is required for restore and is deliberately git-ignored.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR / ".env")

REGION = os.getenv("AWS_REGION", "ap-south-1")
TABLE_NAME = os.getenv("DYNAMODB_SHELTERS_TABLE", "AshrayShelters").strip() or "AshrayShelters"
STAYS_TABLE_NAME = os.getenv("DYNAMODB_STAYS_TABLE", "AshrayStays").strip() or "AshrayStays"
RESERVATIONS_TABLE_NAME = os.getenv("DYNAMODB_RESERVATIONS_TABLE", "AshrayReservations").strip() or "AshrayReservations"
DEMO_LAT = float(os.getenv("DEMO_FIXED_GPS_LAT", "28.5725"))
DEMO_LON = float(os.getenv("DEMO_FIXED_GPS_LON", "77.2165"))
DEMO_LABEL = os.getenv("DEMO_FIXED_GPS_LABEL", "AIIMS Aurobindo Marg, New Delhi (demo location)")
BACKUP_PATH = BACKEND_DIR / "demo_shelter_scenario_backup.json"
WEATHER_OVERRIDE_PATH = Path(os.getenv("DEMO_WEATHER_OVERRIDE_PATH", str(BACKEND_DIR / "demo_weather_override.json")))

# Only these existing fields may be changed. Shelter identity, addresses, coordinates,
# contacts, capacity definitions and all unrelated attributes are deliberately preserved.
MUTABLE_FIELDS = [
    "available_beds", "occupied_beds", "toilet_working", "drinking_water",
    "blankets_available", "bathing_facility", "accessibility_friendly",
    "food_status", "food_note", "health_hygiene_status", "amenity_status",
    "amenity_updated_at", "demo_scenario_tag",
    "last_auto_overflow_sos_at", "last_auto_overflow_sos_id",
]

PROFILES = [
    {"available": 1, "toilet": True, "water": True, "blankets": True, "bathing": True,
     "food": "HOT_MEAL_TODAY", "hygiene": "CLEAN_BEDDING", "note": "Demo scenario: final bed available; check-in will trigger overflow SOS."},
    {"available": 2, "toilet": True, "water": True, "blankets": True, "bathing": False,
     "food": "DRY_RATION", "hygiene": "CLEAN_BEDDING", "note": "Demo scenario: low but usable capacity; suitable receiving shelter."},
    {"available": 4, "toilet": False, "water": True, "blankets": False, "bathing": False,
     "food": "NONE", "hygiene": "NEEDS_CLEANING", "note": "Demo scenario: sanitation and food constraints; agent should explain diversion."},
    {"available": 6, "toilet": True, "water": False, "blankets": True, "bathing": True,
     "food": "DRY_RATION", "hygiene": "NEEDS_CLEANING", "note": "Demo scenario: drinking-water issue and hygiene follow-up required."},
    {"available": 10, "toilet": True, "water": True, "blankets": True, "bathing": True,
     "food": "HOT_MEAL_TODAY", "hygiene": "CLEAN_BEDDING", "note": "Demo scenario: higher-capacity alternative with good reported amenities."},
]


def _clean(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _resource():
    try:
        import boto3
    except ImportError as exc:
        raise SystemExit("boto3 is missing. Activate backend/.venv and install backend/requirements.txt") from exc
    return boto3.Session(region_name=REGION).resource("dynamodb")


def _table():
    return _resource().Table(TABLE_NAME)


def _active_shelter_ids(resource) -> set[str]:
    """Protect inventory invariants: never apply over existing active stays/holds."""
    active: set[str] = set()
    stays = resource.Table(STAYS_TABLE_NAME)
    for row in _scan_all(stays):
        if str(row.get("status") or "").upper() == "CHECKED_IN":
            active.add(str(row.get("shelter_id") or ""))
    reservations = resource.Table(RESERVATIONS_TABLE_NAME)
    active_reservation_statuses = {"RESERVED", "RESCUE_ASSIGNED", "PICKED_UP", "ARRIVAL_REPORTED", "CHECKED_IN", "COMPLETED"}
    for row in _scan_all(reservations):
        if str(row.get("status") or "").upper() in active_reservation_statuses:
            active.add(str(row.get("shelter_id") or ""))
    active.discard("")
    return active


def _scan_all(table) -> list[dict]:
    rows: list[dict] = []
    kwargs: dict[str, Any] = {"ConsistentRead": True}
    while True:
        response = table.scan(**kwargs)
        rows.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return rows


def _nearest_rows(rows: list[dict], limit: int = 5) -> list[dict]:
    eligible = []
    for row in rows:
        try:
            lat, lon = float(row["latitude"]), float(row["longitude"])
            distance = _distance_km(DEMO_LAT, DEMO_LON, lat, lon)
            capacity = int(row.get("total_capacity") or row.get("verified_capacity") or 0)
            if capacity > 0 and distance <= 5.0:
                eligible.append((distance, row))
        except (KeyError, TypeError, ValueError):
            continue
    eligible.sort(key=lambda pair: (pair[0], str(pair[1].get("shelter_id", ""))))
    return [{**row, "_demo_distance_km": round(distance, 2)} for distance, row in eligible[:limit]]


def _make_updates(row: dict, profile: dict, rank: int) -> dict:
    capacity = int(row.get("total_capacity") or row.get("verified_capacity") or 0)
    reserved = int(row.get("reserved_beds") or 0)
    unavailable = int(row.get("unavailable_beds") or 0)
    available = int(profile["available"])
    occupied = capacity - reserved - unavailable - available
    if occupied < 0:
        raise ValueError(
            f"{row.get('shelter_id')} capacity={capacity} cannot fit available={available}, "
            f"reserved={reserved}, unavailable={unavailable}. Refusing inconsistent update."
        )
    stamp = datetime.now(timezone.utc).isoformat()
    return {
        "available_beds": available,
        "occupied_beds": occupied,
        "toilet_working": profile["toilet"],
        "drinking_water": profile["water"],
        "blankets_available": profile["blankets"],
        "bathing_facility": profile["bathing"],
        "food_status": profile["food"],
        "food_note": profile["note"],
        "health_hygiene_status": profile["hygiene"],
        "amenity_status": "NEEDS_ATTENTION" if not profile["toilet"] or not profile["water"] else "WORKING",
        "amenity_updated_at": stamp,
        "demo_scenario_tag": f"ASHRAYAI_VIDEO_DEMO_{rank}",
        # Clear any old per-shelter cooldown marker while preserving it in backup.
        "last_auto_overflow_sos_at": None,
        "last_auto_overflow_sos_id": None,
    }


def _update_existing_row(table, shelter_id: str, fields: dict, restore_missing: list[str] | None = None) -> None:
    sets: list[str] = []
    removes: list[str] = []
    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    for index, (field, value) in enumerate(fields.items()):
        name_token = f"#n{index}"
        names[name_token] = field
        if value is None:
            removes.append(name_token)
        else:
            value_token = f":v{index}"
            values[value_token] = value
            sets.append(f"{name_token} = {value_token}")
    if restore_missing:
        for offset, field in enumerate(restore_missing, start=len(fields)):
            name_token = f"#n{offset}"
            names[name_token] = field
            removes.append(name_token)
    parts = []
    if sets:
        parts.append("SET " + ", ".join(sets))
    if removes:
        parts.append("REMOVE " + ", ".join(removes))
    if not parts:
        return
    table.update_item(
        Key={"shelter_id": shelter_id},
        UpdateExpression=" ".join(parts),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values if values else None,
        ConditionExpression="attribute_exists(shelter_id)",
    )


def command_apply(args) -> None:
    if BACKUP_PATH.exists() and not args.overwrite_backup:
        raise SystemExit(
            f"Backup already exists: {BACKUP_PATH}\nRestore the previous scenario first, or pass --overwrite-backup only after copying it safely."
        )
    resource = _resource()
    table = resource.Table(TABLE_NAME)
    rows = _scan_all(table)
    active_shelters = _active_shelter_ids(resource)
    safe_rows = [row for row in rows if str(row.get("shelter_id") or "") not in active_shelters]
    targets = _nearest_rows(safe_rows, 5)
    if len(targets) < 5:
        raise SystemExit(
            f"Only {len(targets)} existing shelters with coordinates were found within 5 km of {DEMO_LABEL}. "
            "No changes were made. Check out/cancel existing test guests/holds or confirm existing shelter coordinates first."
        )
    # Validate all changes before first write, then create a full restore point.
    prepared = []
    for index, row in enumerate(targets):
        profile = PROFILES[index]
        changes = _make_updates(row, profile, index + 1)
        prepared.append((row, changes))
    backup = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "region": REGION,
        "table": TABLE_NAME,
        "gps_anchor": {"label": DEMO_LABEL, "latitude": DEMO_LAT, "longitude": DEMO_LON},
        "shelters": [],
    }
    for row, changes in prepared:
        original = {field: _clean(row[field]) for field in MUTABLE_FIELDS if field in row}
        missing = [field for field in MUTABLE_FIELDS if field not in row]
        backup["shelters"].append({"shelter_id": row["shelter_id"], "fields": original, "missing_fields": missing})
    temp_path = BACKUP_PATH.with_suffix(".tmp")
    temp_path.write_text(json.dumps(backup, indent=2), encoding="utf-8")
    temp_path.replace(BACKUP_PATH)
    print(f"Restore snapshot saved: {BACKUP_PATH}")
    completed = []
    try:
        for index, (row, changes) in enumerate(prepared):
            _update_existing_row(table, str(row["shelter_id"]), changes)
            completed.append(str(row["shelter_id"]))
            print(
                f"[{index + 1}/5] {row.get('name', row['shelter_id'])} "
                f"· {row['_demo_distance_km']} km · {changes['available_beds']} available · "
                f"toilet={'OK' if changes['toilet_working'] else 'OUT'} · food={changes['food_status']}"
            )
    except Exception:
        print("A shelter update failed. The restore snapshot is retained; run `restore` before trying again.")
        raise
    print("\nDemo shelter scenario applied to existing rows only. No rows/tables were created or deleted.")


def command_restore(args) -> None:
    if not BACKUP_PATH.exists():
        raise SystemExit(f"No restore snapshot found at {BACKUP_PATH}; no shelter changes were made.")
    backup = json.loads(BACKUP_PATH.read_text(encoding="utf-8"))
    if backup.get("table") != TABLE_NAME:
        raise SystemExit(f"Backup is for table {backup.get('table')!r}, but current table is {TABLE_NAME!r}. Refusing restore.")
    resource = _resource()
    table = resource.Table(TABLE_NAME)
    rows = {str(row.get("shelter_id")): row for row in _scan_all(table)}
    selected_ids = {str(entry["shelter_id"]) for entry in backup.get("shelters", [])}
    active_ids = _active_shelter_ids(resource) & selected_ids
    if active_ids:
        raise SystemExit(
            "Active check-ins/reservations still exist at: " + ", ".join(sorted(active_ids)) +
            ". Check out demo guests and cancel/release demo reservations before restoring counters. Backup retained."
        )
    for entry in backup.get("shelters", []):
        shelter_id = str(entry["shelter_id"])
        if shelter_id not in rows:
            raise SystemExit(f"Shelter {shelter_id} is missing; refusing partial restore. Backup retained.")
    for entry in backup.get("shelters", []):
        fields = dict(entry.get("fields") or {})
        _update_existing_row(table, str(entry["shelter_id"]), fields, entry.get("missing_fields") or [])
        print(f"Restored {entry['shelter_id']}")
    BACKUP_PATH.unlink()
    print("Original shelter inventory and amenity fields restored. Backup removed after successful restore.")


def command_weather_severe(args) -> None:
    now = datetime.now(timezone.utc)
    dates = [(now.astimezone(timezone(timedelta(hours=5, minutes=30))) + timedelta(days=i)).date().isoformat() for i in range(5)]
    temps = [3.0, 2.0, 4.0, 3.5, 5.0]
    payload = {
        "enabled": True,
        "current_weather": {
            "provider": "AshrayAI demo override", "location": "New Delhi", "country": "IN",
            "temperature_c": 4.0, "feels_like_c": 1.0, "humidity_percent": 92,
            "wind_speed_mps": 13.5, "description": "severe cold and storm conditions (demo)",
            "condition": "Thunderstorm", "icon": "11d", "observed_at": now.isoformat(),
        },
        "cold_wave_alert": {
            "provider": "AshrayAI demo override", "location": "New Delhi service area",
            "latitude": DEMO_LAT, "longitude": DEMO_LON,
            "forecast_days": [{"date": day, "minimum_temperature_c": temp} for day, temp in zip(dates, temps)],
            "minimum_temperature_c": min(temps), "alert_level": "COLD_WAVE_ALERT",
            "headline": "Severe cold-wave alert (demo scenario)",
            "message": "DEMO ALERT: Severe cold-wave conditions simulated. Prioritise blankets, hot meals, overnight capacity checks and volunteer readiness.",
            "fetched_at": now.isoformat(), "cache_ttl_seconds": 0,
            "cache_hit": False, "stale": False,
        },
    }
    WEATHER_OVERRIDE_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Severe demo weather enabled: {WEATHER_OVERRIDE_PATH}")
    print("Refresh the browser pages to show the alert. No DynamoDB data was changed.")


def command_weather_actual(args) -> None:
    if WEATHER_OVERRIDE_PATH.exists():
        WEATHER_OVERRIDE_PATH.unlink()
    print("Demo weather override removed. The API will return live provider data (or its normal unavailable state).")


def command_status(args) -> None:
    resource = _resource()
    table = resource.Table(TABLE_NAME)
    rows = _scan_all(table)
    active_ids = _active_shelter_ids(resource)
    nearest = _nearest_rows(rows, 12)
    safe_targets = [row for row in nearest if str(row.get("shelter_id") or "") not in active_ids][:5]
    print(f"Demo GPS: {DEMO_LABEL} ({DEMO_LAT:.6f}, {DEMO_LON:.6f})")
    print(f"Table: {TABLE_NAME} · existing rows scanned: {len(rows)}")
    print("Nearest existing shelters (ACTIVE rows will be skipped by apply):")
    for index, row in enumerate(nearest, start=1):
        active = str(row.get("shelter_id") or "") in active_ids
        marker = "ACTIVE — excluded from scenario" if active else "eligible"
        print(f"{index}. {row.get('name')} [{row.get('shelter_id')}] · {row['_demo_distance_km']} km · available {row.get('available_beds', 'derived')} · {marker}")
    print(f"Safe existing candidates for five profiles: {len(safe_targets)}/5")
    print(f"Shelter backup present: {BACKUP_PATH.exists()}")
    print(f"Severe weather override present: {WEATHER_OVERRIDE_PATH.exists()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    apply_parser = sub.add_parser("apply", help="Apply reversible five-shelter video scenario")
    apply_parser.add_argument("--overwrite-backup", action="store_true", help="Overwrite an existing local backup; only use after backing it up yourself")
    apply_parser.set_defaults(func=command_apply)
    restore_parser = sub.add_parser("restore", help="Restore the exact pre-demo fields from the local snapshot")
    restore_parser.set_defaults(func=command_restore)
    sub.add_parser("weather-severe", help="Enable severe weather demo override (local file only)").set_defaults(func=command_weather_severe)
    sub.add_parser("weather-actual", help="Remove severe weather override and resume real weather").set_defaults(func=command_weather_actual)
    sub.add_parser("status", help="Show nearest existing shelters and local demo state").set_defaults(func=command_status)
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
