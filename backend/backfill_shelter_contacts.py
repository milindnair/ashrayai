"""Idempotently add visible DEMO phone placeholders to shelters with missing contacts.

This script never deletes, truncates, seeds, or overwrites a non-empty phone field.
Run dry first with `python backend/backfill_shelter_contacts.py`, then use --apply.
Demo numbers deliberately contain an invalid 00000 exchange and must not be called.
A verified operator can replace them later using PATCH /api/shelters/{id}/contact.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from typing import Any

import boto3
from botocore.exceptions import ClientError


def demo_phone(shelter_id: str, salt: str) -> str:
    digest = hashlib.sha256(f"{salt}:{shelter_id}".encode("utf-8")).digest()
    suffix = int.from_bytes(digest[:4], "big") % 90000 + 10000
    # Synthetic demo marker only. The UI disables tel: for placeholder fields;
    # replace it with a verified number before using it operationally.
    return f"+91 00000 {suffix:05d}"


def scan_all(table: Any) -> list[dict]:
    items: list[dict] = []
    kwargs: dict[str, Any] = {"ProjectionExpression": "shelter_id, contact_phone, volunteer_phone"}
    while True:
        response = table.scan(**kwargs)
        items.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            return items
        kwargs["ExclusiveStartKey"] = last_key


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write missing placeholders; default is dry-run")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-south-1")))
    parser.add_argument("--table", default=os.getenv("DYNAMODB_SHELTERS_TABLE", "AshrayShelters"))
    args = parser.parse_args()

    dynamodb = boto3.resource("dynamodb", region_name=args.region)
    table = dynamodb.Table(args.table)
    rows = scan_all(table)
    planned = 0
    for row in rows:
        shelter_id = str(row.get("shelter_id") or "").strip()
        if not shelter_id:
            print("SKIP row without shelter_id")
            continue
        updates: list[tuple[str, str, str]] = []
        for field, salt in (("contact_phone", "duty"), ("volunteer_phone", "volunteer")):
            if not str(row.get(field) or "").strip():
                updates.append((field, demo_phone(shelter_id, salt), f"{field}_placeholder"))
        if not updates:
            continue
        planned += len(updates)
        print(f"{ 'APPLY' if args.apply else 'DRY-RUN' } {shelter_id}: " + ", ".join(f"{field}={phone} (demo, not callable)" for field, phone, _ in updates))
        if not args.apply:
            continue
        for field, phone, marker in updates:
            # Conditional write protects any real contact entered after the scan.
            try:
                table.update_item(
                    Key={"shelter_id": shelter_id},
                    UpdateExpression=f"SET #{field} = :phone, #{marker} = :placeholder",
                    ConditionExpression=f"attribute_not_exists(#{field}) OR #{field} = :empty OR attribute_type(#{field}, :nulltype)",
                    ExpressionAttributeNames={f"#{field}": field, f"#{marker}": marker},
                    ExpressionAttributeValues={":phone": phone, ":placeholder": True, ":empty": "", ":nulltype": "NULL"},
                )
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    print(f"  SKIP {field}: value was populated concurrently")
                    continue
                raise
    print(f"Scanned {len(rows)} shelter row(s); {planned} missing contact field(s) {'written' if args.apply else 'would be written'}. Existing non-empty values were preserved.")
    if not args.apply:
        print("No data changed. Re-run with --apply to populate only missing fields.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
