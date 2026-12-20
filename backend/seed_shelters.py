"""Seed illustrative shelter records into the configured DynamoDB table.

Run only after creating the tables and setting AWS_REGION and DYNAMODB_SHELTERS_TABLE.
The coordinates and capacities in this file are indicative seed values, not verified real-world data.
"""
import os
from decimal import Decimal
import boto3
from dotenv import load_dotenv

load_dotenv()
region = os.getenv("AWS_REGION", "ap-south-1")
table_name = os.getenv("DYNAMODB_SHELTERS_TABLE", "AshrayShelters")
table = boto3.resource("dynamodb", region_name=region).Table(table_name)

shelters = [
    {"shelter_id":"safdarjung-night-shelter","name":"Safdarjung Night Shelter","category":"Community night shelter","address":"Safdarjung Enclave, New Delhi, Delhi","latitude":28.5674,"longitude":77.2061,"paper_capacity":40,"verified_capacity":22,"occupied_beds":18,"reserved_beds":0,"unavailable_beds":0,"available_beds":4,"verified":True,"toilet_working":True,"drinking_water":True,"women_safe":True,"family_accommodation":False,"blankets_available":True,"bathing_facility":True,"last_verified_at":"2026-12-16T19:30:00+00:00","source":"SEEDED_INDICATIVE_DATA"},
    {"shelter_id":"aiims-community-shelter","name":"AIIMS Community Shelter","category":"Temporary shelter","address":"Ansari Nagar, New Delhi, Delhi","latitude":28.5672,"longitude":77.2100,"paper_capacity":35,"verified_capacity":18,"occupied_beds":11,"reserved_beds":0,"unavailable_beds":1,"available_beds":6,"verified":True,"toilet_working":True,"drinking_water":True,"women_safe":True,"family_accommodation":True,"blankets_available":True,"bathing_facility":False,"last_verified_at":"2026-12-16T18:45:00+00:00","source":"SEEDED_INDICATIVE_DATA"},
    {"shelter_id":"karol-bagh-relief-centre","name":"Karol Bagh Relief Centre","category":"Relief centre","address":"Dev Nagar, Karol Bagh, New Delhi, Delhi","latitude":28.6517,"longitude":77.1900,"paper_capacity":60,"verified_capacity":30,"occupied_beds":21,"reserved_beds":0,"unavailable_beds":2,"available_beds":7,"verified":True,"toilet_working":False,"drinking_water":True,"women_safe":False,"family_accommodation":True,"blankets_available":True,"bathing_facility":True,"last_verified_at":"2026-12-16T17:50:00+00:00","source":"SEEDED_INDICATIVE_DATA"},
    {"shelter_id":"kashmere-gate-night-shelter","name":"Kashmere Gate Night Shelter","category":"Night shelter","address":"Mori Gate, Kashmere Gate, Delhi","latitude":28.6675,"longitude":77.2260,"paper_capacity":52,"verified_capacity":25,"occupied_beds":25,"reserved_beds":0,"unavailable_beds":0,"available_beds":0,"verified":True,"toilet_working":True,"drinking_water":True,"women_safe":True,"family_accommodation":False,"blankets_available":False,"bathing_facility":True,"last_verified_at":"2026-12-16T16:10:00+00:00","source":"SEEDED_INDICATIVE_DATA"},
]


def to_ddb(value):
    if isinstance(value, float): return Decimal(str(value))
    if isinstance(value, dict): return {k: to_ddb(v) for k, v in value.items()}
    if isinstance(value, list): return [to_ddb(v) for v in value]
    return value

for shelter in shelters:
    table.put_item(Item=to_ddb(shelter))
    print(f"Seeded {shelter['shelter_id']}")
print(f"Seeded {len(shelters)} illustrative shelter records into {table_name}")
