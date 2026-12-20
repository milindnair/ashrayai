"""Create the DynamoDB user profile table used by AshrayAI Cognito accounts.

Run after setting AWS_REGION and DYNAMODB_USERS_TABLE in backend/.env:
    python create_users_table.py

The table stores one profile item per Cognito `sub` (user_id). Incident and
reservation records remain in their existing tables and include the same user_id.
"""
import os
import boto3
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()
region = os.getenv("AWS_REGION", "ap-south-1")
table_name = os.getenv("DYNAMODB_USERS_TABLE", "AshrayUsers").strip()
if not table_name:
    raise SystemExit("Set DYNAMODB_USERS_TABLE before creating the table")

ddb = boto3.resource("dynamodb", region_name=region)
try:
    table = ddb.create_table(
        TableName=table_name,
        KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    print(f"Creating {table_name} in {region}...")
    table.wait_until_exists()
    print(f"Created {table_name}")
except ClientError as exc:
    if exc.response.get("Error", {}).get("Code") == "ResourceInUseException":
        print(f"{table_name} already exists; leaving it unchanged")
    else:
        raise
