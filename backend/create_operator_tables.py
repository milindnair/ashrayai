#!/usr/bin/env python3
"""Create DynamoDB tables used by AshrayAI operator workflows."""
import argparse
import os
import boto3
from dotenv import load_dotenv
from botocore.exceptions import ClientError

load_dotenv()

TABLES = [
    (os.getenv("DYNAMODB_STAYS_TABLE", "AshrayStays"), "stay_id"),
    (os.getenv("DYNAMODB_AMENITY_ISSUES_TABLE", "AshrayAmenityIssues"), "issue_id"),
    (os.getenv("DYNAMODB_AUDIT_TABLE", "AshrayAuditLogs"), "audit_id"),
    (os.getenv("DYNAMODB_MARKETPLACE_TABLE", "AshrayMarketplaceRequests"), "request_id"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "ap-south-1"))
    args = parser.parse_args()
    dynamodb = boto3.resource("dynamodb", region_name=args.region)
    client = boto3.client("dynamodb", region_name=args.region)
    existing = set()
    list_kwargs = {}
    while True:
        response = client.list_tables(**list_kwargs)
        existing.update(response.get("TableNames", []))
        last_name = response.get("LastEvaluatedTableName")
        if not last_name:
            break
        list_kwargs = {"ExclusiveStartTableName": last_name}
    for table_name, key_name in TABLES:
        if table_name in existing:
            print(f"Exists: {table_name}")
            continue
        try:
            table = dynamodb.create_table(
                TableName=table_name,
                KeySchema=[{"AttributeName": key_name, "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": key_name, "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST",
            )
            table.wait_until_exists()
            print(f"Created: {table_name} (PK: {key_name})")
        except ClientError as exc:
            print(f"Failed to create {table_name}: {exc}")
            return 1
    print("Operator tables are ready, including AshrayMarketplaceRequests. Runtime IAM must allow GetItem, PutItem, UpdateItem, Scan, and TransactWriteItems.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
