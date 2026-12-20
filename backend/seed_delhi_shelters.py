#!/usr/bin/env python3
"""Idempotently seed the 49 Delhi night shelters supplied for AshrayAI.

Coordinates for most RCC/porta shelters are approximate public-map landmark references. Tent locations 501/502/505/507/509 use neighbourhood
landmark centroids because a reliable public shelter pin was not available when
this seed was prepared. Do not interpret any seed capacity as live occupancy.

By default existing inventory counters are preserved on repeated runs. Pass
--reset-inventory only when you explicitly want to reset every shelter to its
full starting capacity.
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from dotenv import load_dotenv
from botocore.exceptions import BotoCoreError, ClientError

load_dotenv()

REGION = os.getenv("AWS_REGION", "ap-south-1")
TABLE_NAME = os.getenv("DYNAMODB_SHELTERS_TABLE", "AshrayShelters").strip() or "AshrayShelters"

# ns_code, name, type, capacity, latitude, longitude, coordinate_source
SHELTERS: list[tuple[str, str, str, int, float, float, str]] = [
    ("001", "Delhi Gate (GF - Handicapped, FF & SF - Children Drug Rehab Centre)", "RCC Building", 150, 28.642341758139, 77.238889375174, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("002", "Katra Maula Bux, Roshanara Road", "RCC Building", 310, 28.67036955, 77.2009162, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("003", "Kabool Nagar Shahdra", "RCC Building", 60, 28.6773037, 77.2894055, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("004", "Sarai Pipal Thala, 1st Floor, Adarsh Nagar", "RCC Building", 200, 28.71963, 77.16720, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("005", "Shahzada Bagh", "RCC Building", 220, 28.72668568, 77.16776549, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("006", "S.P. Mukharjee Market", "RCC Building", 70, 28.65216355, 77.20389757, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("007", "Lahori Gate", "RCC Building", 350, 28.65771, 77.21810, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("008", "Raja Garden-08", "RCC Building", 130, 28.65480, 77.12438, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("009", "R - Block Mangolpuri", "RCC Building", 190, 28.692429999999, 77.085566666666, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("010", "Nizamuddin Basti near Hazrat Nizamuddin Dargah (FF)", "RCC Building", 300, 28.591781666666, 77.240886666666, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("011", "Fatehpuri Old Delhi Railway Station", "RCC Building", 450, 28.66077, 77.22433, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("013", "Prop. NO. 10615, Jhandewalan Road", "RCC Building", 90, 28.65129706, 77.21088028, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("014", "Property No. 10788-89, Jhandewalan Road", "RCC Building", 70, 28.65112, 77.21199, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("015", "Prop. No. 6108, Gali Ravi Dass", "RCC Building", 100, 28.65181, 77.21393, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("016", "Gali Tel Mill, Nabi Karim", "RCC Building", 80, 28.6515143, 77.21395121, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("018", "Community Hall, Regharpura, Karol Bagh (Ladies Shelter)", "RCC Building", 110, 28.64868, 77.18602, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("020", "Kabir Basti Malka Ganj", "RCC Building", 110, 28.67325762, 77.20891628, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("021", "Ist Floor community Hall Sarai Phoosh", "RCC Building", 60, 28.66589833, 77.21140562, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("022", "Phool Mandi Building, Mori Gate", "RCC Building", 250, 28.664203, 77.2237393, "OPENSTREETMAP_MORI_GATE_NEIGHBOURHOOD_REFERENCE"),
    ("023", "759/1 Chabi Ganj Community Center", "RCC Building", 280, 28.66488381, 77.22789303, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("024", "Kotla Mubarakpur, Ground Floor, De-addiction (Men)", "RCC Building", 80, 28.57484243, 77.2237176, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("025", "Property No.1546-51/VIII (Gali Borian, Ajmere Gate)", "RCC Building", 120, 28.64153, 77.23611, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("026", "Community Center Hanuman Mandir Yamuna Bazar (First Floor)", "RCC Building", 210, 28.66226931, 77.237259, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("027", "Ganda Nallah (1st Floor) MCD Community Center, Kashmire Gate", "RCC Building", 100, 28.66422039, 77.2256287, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("028", "Commercial Building, Motia Khan", "RCC Building", 540, 28.65183907, 77.2080388, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("029", "Chamelian Road, 6562/XIV", "RCC Building", 60, 28.65693544, 77.20488414, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("030", "Property No. 9090/XV, Gali No.2, Multani Dhanda, Pahar Ganj", "RCC Building", 30, 28.646310000000, 77.210788333333, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("032", "9386-87/XV, Pahar Ganj", "RCC Building", 50, 28.65095029, 77.21223154, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("034", "L-Block, Pratap Nagar, Near Shastri Nagar", "RCC Building", 220, 28.67060991, 77.19537192, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("035", "Kharian Mohalla, Roshanara Road", "RCC Building", 210, 28.66850316, 77.20292207, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("036", "Kilokari Village near circle office, Ring Road", "RCC Building", 90, 28.57724, 77.26316, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("037", "Tank Road, Bapa Nagar, Karol Bagh", "RCC Building", 50, 28.64993, 77.18320, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("038", "A-Block Motia Khan", "RCC Building", 30, 28.647553333333, 77.210046666666, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("039", "Padam Nagar", "RCC Building", 20, 28.66764059, 77.19147715, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("041", "Sector-3, PH-I, Dwarka", "RCC Building", 70, 28.60840432, 77.05198156, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("042", "Sector-3, PH-II, Dwarka", "RCC Building", 70, 28.61203693, 77.0435881, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("019", "Nand Nagari", "Porta Cabin", 120, 28.69640205, 77.31310376, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("080", "GTB chowk Near GTB Hospital", "Porta Cabin", 50, 28.70529069, 77.26821298, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("081", "Majnu ka Tilla", "Porta Cabin", 50, 28.69834739, 77.22443184, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("083", "Himmat Garh, Ram Leela Ground", "Porta Cabin", 50, 28.643044280340, 77.227396174232, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("084", "Bangla Sahib for Male", "Porta Cabin", 50, 28.62786, 77.20935, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("085", "Bangla Sahib-1", "Porta Cabin", 50, 28.62769, 77.20932, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("501", "AIIMS near Footover Bridge Gate No.3, Opposite Side (2 Tents)", "Tent", 20, 28.5658, 77.2098, "APPROXIMATE_LANDMARK_CENTROID"),
    ("502", "Sarai Kale Khan Parking Side near NS 662 - 1 (2 Tents)", "Tent", 20, 28.5882, 77.2587, "APPROXIMATE_LANDMARK_CENTROID"),
    ("505", "Raja Garden under flyover 1 (2 Tents)", "Tent", 20, 28.6525, 77.1223, "APPROXIMATE_LANDMARK_CENTROID"),
    ("507", "Nehru Place DDA Park near Flyover (2 Tents)", "Tent", 20, 28.5494, 77.2515, "APPROXIMATE_LANDMARK_CENTROID"),
    ("509", "Okhla Mandi-1 opposite Modi Flour Mill (2 Tents)", "Tent", 20, 28.5484, 77.2830, "APPROXIMATE_LANDMARK_CENTROID"),
    ("520", "Deepali Chowk Rohini (2 Tents)", "Tent", 20, 28.704574, 77.130588, "PUBLIC_MAP_LANDMARK_REFERENCE"),
    ("536", "AIIMS Behind Hanger (2 Tents)", "Tent", 20, 28.56510, 77.21348, "PUBLIC_MAP_LANDMARK_REFERENCE"),
]


def special_attributes(ns_code: str, name: str) -> dict[str, Any]:
    lower = name.lower()
    tags: list[str] = []
    attrs: dict[str, Any] = {
        "women_safe": False,
        "family_accommodation": False,
        "male_only": False,
        "accessibility_need": False,
        "children_drug_rehab": False,
        "purpose_tags": tags,
    }
    if "handicapped" in lower:
        tags.append("handicapped")
        attrs["accessibility_need"] = True
        attrs["accessibility_friendly"] = True
    if "children drug rehab" in lower:
        tags.append("children_drug_rehabilitation")
        attrs["children_drug_rehab"] = True
    if "ladies shelter" in lower:
        tags.append("ladies_shelter")
        attrs["women_safe"] = True
        attrs["gender_tag"] = "women"
    if "de-addiction" in lower:
        tags.extend(["men", "de_addiction"])
        attrs["male_only"] = True
        attrs["gender_tag"] = "men"
    if "for male" in lower:
        tags.append("male_only")
        attrs["male_only"] = True
        attrs["gender_tag"] = "men"
    return attrs


def build_item(row: tuple[str, str, str, int, float, float, str], seeded_at: str) -> dict[str, Any]:
    ns_code, name, shelter_type, capacity, latitude, longitude, coordinate_source = row
    tags = special_attributes(ns_code, name)
    coordinate_precision = "neighborhood" if coordinate_source in {"APPROXIMATE_LANDMARK_CENTROID", "OPENSTREETMAP_MORI_GATE_NEIGHBOURHOOD_REFERENCE"} else "approximate_map_pin"
    address = f"{name}, Delhi, India"
    return {
        # Preserve the existing partition-key format so previously stored reservations/stays
        # continue to resolve. This is an internal legacy identifier, not a live data integration.
        "shelter_id": f"dusib-{ns_code}",
        "ns_code": ns_code,
        "name": name,
        "address": address,
        "shelter_type": shelter_type,
        "category": shelter_type,
        "latitude": Decimal(str(latitude)),
        "longitude": Decimal(str(longitude)),
        "total_capacity": capacity,
        "verified_capacity": capacity,
        "paper_capacity": capacity,
        "available_beds": capacity,
        "occupied_beds": 0,
        "reserved_beds": 0,
        "unavailable_beds": 0,
        "verified": True,
        "verification_status": "VERIFIED_OK",
        "sanitation_status": "WORKING",
        "toilet_working": True,
        "drinking_water": True,
        "blankets_available": False,
        "bathing_facility": False,
        "accessibility_friendly": bool(tags.get("accessibility_friendly", False)),
        "amenity_status": "WORKING",
        # No amenity_updated_at is set during seeding: the UI will correctly show
        # the first field pulse as overdue/stale instead of claiming a live check.
        "inventory_seeded_at": seeded_at,
        "availability_source": "INITIAL_SEED_CAPACITY_NOT_LIVE_OCCUPANCY",
        "coordinate_source": coordinate_source,
        "coordinate_precision": coordinate_precision,
        "source": "SHELTER_REGISTRY_SEED",
        "verification_source": "SEED_DEFAULT_REQUESTED_NOT_FIELD_AUDITED",
        "sanitation_source": "SEED_DEFAULT_REQUESTED_NOT_FIELD_AUDITED",
        "verification_note": "Initial seed defaults requested for application setup; perform a current field audit before operational routing.",
        "city": "New Delhi",
        "state": "Delhi",
        **tags,
    }


def upsert_shelter(table, item: dict[str, Any], reset_inventory: bool) -> None:
    key = {"shelter_id": item["shelter_id"]}
    expression_names: dict[str, str] = {}
    expression_values: dict[str, Any] = {}
    metadata_fields = [
        "ns_code", "name", "address", "shelter_type", "category", "latitude", "longitude",
        "total_capacity", "verified_capacity", "paper_capacity",
        "last_verified_at",
        "availability_source", "coordinate_source", "coordinate_precision", "source", "verification_source", "sanitation_source", "city", "state",
        "women_safe", "family_accommodation", "male_only", "accessibility_need",
        "children_drug_rehab", "purpose_tags", "gender_tag", "inventory_seeded_at",
    ]
    # Use expression-name aliases for reserved words and consistent naming.
    for index, field in enumerate(metadata_fields):
        if field not in item:
            continue
        name_key = f"#f{index}"
        value_key = f":v{index}"
        expression_names[name_key] = field
        expression_values[value_key] = item[field]
    set_parts = [
        f"#f{index} = :v{index}"
        for index, field in enumerate(metadata_fields)
        if field in item
    ]

    # Operational/field-controlled values must survive a later seed run. The seed
    # supplies initial defaults only for newly-created shelter records.
    preserve_if_present = [
        "verified", "verification_status", "sanitation_status", "toilet_working",
        "drinking_water", "blankets_available", "bathing_facility",
        "accessibility_friendly", "amenity_status", "verification_note",
    ]
    for index, field in enumerate(preserve_if_present):
        if field not in item:
            continue
        name_key = f"#p{index}"
        value_key = f":p{index}"
        expression_names[name_key] = field
        expression_values[value_key] = item[field]
        set_parts.append(f"{name_key} = if_not_exists({name_key}, {value_key})")

    if reset_inventory:
        set_parts.extend([
            "available_beds = :capacity", "occupied_beds = :zero", "reserved_beds = :zero", "unavailable_beds = :zero",
        ])
        expression_values.update({":capacity": item["total_capacity"], ":zero": 0})
    else:
        set_parts.extend([
            "available_beds = if_not_exists(available_beds, :capacity)",
            "occupied_beds = if_not_exists(occupied_beds, :zero)",
            "reserved_beds = if_not_exists(reserved_beds, :zero)",
            "unavailable_beds = if_not_exists(unavailable_beds, :zero)",
        ])
        expression_values.update({":capacity": item["total_capacity"], ":zero": 0})

    update_expression = "SET " + ", ".join(set_parts)
    table.update_item(
        Key=key,
        UpdateExpression=update_expression,
        ExpressionAttributeNames=expression_names,
        ExpressionAttributeValues=expression_values,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Upsert the 49 Delhi night shelter registry records")
    parser.add_argument("--reset-inventory", action="store_true", help="Reset every shelter to full capacity; destructive to live inventory counters")
    parser.add_argument("--region", default=REGION)
    parser.add_argument("--table", default=TABLE_NAME)
    args = parser.parse_args()

    codes = [row[0] for row in SHELTERS]
    if len(SHELTERS) != 49 or len(set(codes)) != 49:
        raise SystemExit(f"Seed data validation failed: expected 49 unique shelters, got {len(SHELTERS)} rows / {len(set(codes))} codes")
    for row in SHELTERS:
        _, _, _, capacity, lat, lon, _ = row
        if capacity <= 0 or not (27.0 <= lat <= 29.5 and 76.0 <= lon <= 78.5):
            raise SystemExit(f"Invalid seed row coordinates/capacity: {row}")

    session = boto3.Session(region_name=args.region)
    table = session.resource("dynamodb").Table(args.table)
    stamp = datetime.now(timezone.utc).isoformat()
    print(f"Upserting {len(SHELTERS)} shelters into {args.table} ({args.region})")
    if args.reset_inventory:
        print("WARNING: --reset-inventory resets current bed counts for all 49 records.")

    success = 0
    try:
        for row in SHELTERS:
            item = build_item(row, stamp)
            upsert_shelter(table, item, args.reset_inventory)
            success += 1
            print(f"[{success:02d}/49] {item['ns_code']} {item['name']} — {item['total_capacity']} beds")
    except (BotoCoreError, ClientError) as exc:
        print(f"Seed failed after {success} shelters: {exc}")
        return 1

    print(f"Completed: {success} shelter records upserted. Re-running this script will not duplicate records or reset inventory.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
