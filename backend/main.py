from __future__ import annotations

import json
import os
import re
import uuid
import threading
import math
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Any
from decimal import Decimal

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from boto3.dynamodb.types import TypeSerializer
import io
try:
    from groq import Groq
except ImportError:
    Groq = None




try:
    from strands import Agent, tool as strands_tool
    from strands.models.bedrock import BedrockModel
    from strands.models.openai import OpenAIModel
    STRANDS_AVAILABLE = True
except ImportError:  # Keep the API usable in local demo mode before Strands is installed.
    Agent = None
    BedrockModel = None
    strands_tool = None
    STRANDS_AVAILABLE = False

load_dotenv()

APP_DIR = Path(__file__).resolve().parent
LOCAL_UPLOAD_DIR = Path(os.getenv("LOCAL_UPLOAD_DIR", str(APP_DIR / "uploads")))
LOCAL_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
S3_BUCKET = os.getenv("S3_BUCKET", "").strip()
SHELTERS_TABLE_NAME = os.getenv("DYNAMODB_SHELTERS_TABLE", "AshrayShelters")
INCIDENTS_TABLE_NAME = os.getenv("DYNAMODB_INCIDENTS_TABLE", "AshrayIncidents")
RESERVATIONS_TABLE_NAME = os.getenv("DYNAMODB_RESERVATIONS_TABLE", "AshrayReservations")
DEMO_MODE = os.getenv("DEMO_MODE", "true").lower() in {"1", "true", "yes"}
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_TRANSCRIBE_MODEL = os.getenv("GROQ_TRANSCRIBE_MODEL", "whisper-large-v3-turbo")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
GROQ_LLM_MODEL = os.getenv("GROQ_LLM_MODEL", "openai/gpt-oss-120b").strip()
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()
AGENTIC_ENABLED = os.getenv("AGENTIC_ENABLED", "true").lower() in {"1", "true", "yes"}
REQUIRE_AGENTIC_AI = os.getenv("REQUIRE_AGENTIC_AI", "false").lower() in {"1", "true", "yes"}
# Nova Lite is available in ap-south-1 through the APAC cross-region profile.
_DEFAULT_BEDROCK_MODEL = "apac.amazon.nova-lite-v1:0" if AWS_REGION.startswith("ap-") else "amazon.nova-lite-v1:0"
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", _DEFAULT_BEDROCK_MODEL).strip()
BEDROCK_VISION_MODEL_ID = os.getenv("BEDROCK_VISION_MODEL_ID", BEDROCK_MODEL_ID).strip()
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("ashrayai")
TRANSCRIPTION_JOBS: dict[str, dict] = {}

app = FastAPI(title="AshrayAI API", version="0.3.0", description="Shelter discovery, citizen requests and bed reservations")

allowed_origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.mount("/local-uploads", StaticFiles(directory=str(LOCAL_UPLOAD_DIR)), name="local-uploads")

# Lazy AWS clients. boto3 uses the standard credential chain (environment, shared profile,
# container credentials or an attached IAM role); AWS secrets never belong in the browser.
_session = boto3.Session(region_name=AWS_REGION)
_ddb = _session.resource("dynamodb")
_ddb_client = _session.client("dynamodb")
_s3 = _session.client("s3")
_bedrock_runtime = _session.client("bedrock-runtime")
_serializer = TypeSerializer()

AWS_DDB_ENABLED = bool(os.getenv("DYNAMODB_SHELTERS_TABLE") and os.getenv("DYNAMODB_INCIDENTS_TABLE") and os.getenv("DYNAMODB_RESERVATIONS_TABLE"))
AWS_STORAGE_ENABLED = bool(S3_BUCKET)

_local_lock = threading.RLock()
_local_incidents: dict[str, dict] = {}
_local_reservations: dict[str, dict] = {}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ddb_safe(value):
    """Convert Python floats recursively; DynamoDB rejects native float values."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _ddb_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_ddb_safe(v) for v in value]
    return value


def _serialize_item(item: dict) -> dict:
    return {key: _serializer.serialize(_ddb_safe(value)) for key, value in item.items() if value is not None}


def _scan_all(table_name: str) -> list[dict]:
    table = _ddb.Table(table_name)
    result: list[dict] = []
    kwargs: dict = {}
    while True:
        response = table.scan(**kwargs)
        result.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return result


def _shelter_table():
    return _ddb.Table(SHELTERS_TABLE_NAME)


def _incident_table():
    return _ddb.Table(INCIDENTS_TABLE_NAME)


def _reservation_table():
    return _ddb.Table(RESERVATIONS_TABLE_NAME)


def _bed_counts(shelter: dict) -> dict:
    capacity = int(shelter.get("verified_capacity", 0) or 0)
    occupied = int(shelter.get("occupied_beds", 0) or 0)
    reserved = int(shelter.get("reserved_beds", 0) or 0)
    unavailable = int(shelter.get("unavailable_beds", 0) or 0)
    # Return the derived availability. In DynamoDB, available_beds is also maintained
    # transactionally as the conditional booking counter to prevent over-reservation.
    available = max(0, int(shelter.get("available_beds", capacity - occupied - reserved - unavailable) or 0))
    return {
        "verified_capacity": capacity,
        "occupied_beds": occupied,
        "reserved_beds": reserved,
        "unavailable_beds": unavailable,
        "available_beds": available,
    }


def _normalise_shelter(item: dict) -> dict:
    item = dict(item)
    item.setdefault("shelter_id", item.get("id"))
    item.update(_bed_counts(item))
    item.setdefault("verified", False)
    return item


# Clearly marked sample data is used only while DEMO_MODE=true and DynamoDB is not configured.
_DEMO_SHELTERS = [
    {
        "shelter_id": "safdarjung-night-shelter", "name": "Safdarjung Night Shelter",
        "category": "Community night shelter", "address": "Safdarjung Enclave, New Delhi, Delhi",
        "latitude": 28.5674, "longitude": 77.2061, "paper_capacity": 40,
        "verified_capacity": 22, "occupied_beds": 18, "reserved_beds": 0, "unavailable_beds": 0, "available_beds": 4,
        "verified": True, "toilet_working": True, "drinking_water": True, "women_safe": True,
        "family_accommodation": False, "blankets_available": True, "bathing_facility": True,
        "last_verified_at": "2026-12-16T19:30:00+00:00", "source": "SIMULATED_DEMO_DATA"
    },
    {
        "shelter_id": "aiims-community-shelter", "name": "AIIMS Community Shelter",
        "category": "Temporary shelter", "address": "Ansari Nagar, New Delhi, Delhi",
        "latitude": 28.5672, "longitude": 77.2100, "paper_capacity": 35,
        "verified_capacity": 18, "occupied_beds": 11, "reserved_beds": 0, "unavailable_beds": 1, "available_beds": 6,
        "verified": True, "toilet_working": True, "drinking_water": True, "women_safe": True,
        "family_accommodation": True, "blankets_available": True, "bathing_facility": False,
        "last_verified_at": "2026-12-16T18:45:00+00:00", "source": "SIMULATED_DEMO_DATA"
    },
    {
        "shelter_id": "karol-bagh-relief-centre", "name": "Karol Bagh Relief Centre",
        "category": "Relief centre", "address": "Dev Nagar, Karol Bagh, New Delhi, Delhi",
        "latitude": 28.6517, "longitude": 77.1900, "paper_capacity": 60,
        "verified_capacity": 30, "occupied_beds": 21, "reserved_beds": 0, "unavailable_beds": 2, "available_beds": 7,
        "verified": True, "toilet_working": False, "drinking_water": True, "women_safe": False,
        "family_accommodation": True, "blankets_available": True, "bathing_facility": True,
        "last_verified_at": "2026-12-16T17:50:00+00:00", "source": "SIMULATED_DEMO_DATA"
    },
    {
        "shelter_id": "kashmere-gate-night-shelter", "name": "Kashmere Gate Night Shelter",
        "category": "Night shelter", "address": "Mori Gate, Kashmere Gate, Delhi",
        "latitude": 28.6675, "longitude": 77.2260, "paper_capacity": 52,
        "verified_capacity": 25, "occupied_beds": 25, "reserved_beds": 0, "unavailable_beds": 0, "available_beds": 0,
        "verified": True, "toilet_working": True, "drinking_water": True, "women_safe": True,
        "family_accommodation": False, "blankets_available": False, "bathing_facility": True,
        "last_verified_at": "2026-12-16T16:10:00+00:00", "source": "SIMULATED_DEMO_DATA"
    },
]


def _get_shelters() -> list[dict]:
    if AWS_DDB_ENABLED:
        try:
            return [_normalise_shelter(x) for x in _scan_all(SHELTERS_TABLE_NAME)]
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read shelter records from DynamoDB: {exc}")
    if DEMO_MODE:
        with _local_lock:
            return [_normalise_shelter(x) for x in _DEMO_SHELTERS]
    raise HTTPException(status_code=503, detail="DynamoDB is not configured. Set table names or enable DEMO_MODE.")


def _get_shelter(shelter_id: str) -> Optional[dict]:
    if AWS_DDB_ENABLED:
        try:
            response = _shelter_table().get_item(Key={"shelter_id": shelter_id}, ConsistentRead=True)
            item = response.get("Item")
            return _normalise_shelter(item) if item else None
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read shelter: {exc}")
    if DEMO_MODE:
        with _local_lock:
            item = next((x for x in _DEMO_SHELTERS if x["shelter_id"] == shelter_id), None)
            return _normalise_shelter(item) if item else None
    return None


# --------------------------- Strands / Bedrock workflow ---------------------------

# def _bedrock_model():
#     if not STRANDS_AVAILABLE or BedrockModel is None:
#         raise RuntimeError("strands-agents is not installed")
#     return BedrockModel(model_id=BEDROCK_MODEL_ID, region_name=AWS_REGION, temperature=0.1)


# def _bedrock_json(prompt: str, *, image_bytes: bytes | None = None, image_format: str = "jpeg", model_id: str | None = None) -> dict:
#     """Call Bedrock Converse and parse a JSON object from Nova Lite (or configured vision model)."""
#     content: list[dict] = [{"text": prompt}]
#     if image_bytes is not None:
#         if image_format not in {"jpeg", "png", "gif", "webp"}:
#             image_format = "jpeg"
#         content.append({"image": {"format": image_format, "source": {"bytes": image_bytes}}})
#     response = _bedrock_runtime.converse(
#         modelId=model_id or BEDROCK_MODEL_ID,
#         messages=[{"role": "user", "content": content}],
#         inferenceConfig={"maxTokens": 1200, "temperature": 0.1},
#     )
#     text_out = "".join(block.get("text", "") for block in response.get("output", {}).get("message", {}).get("content", []))
#     match = re.search(r"\{[\s\S]*\}", text_out)
#     if not match:
#         raise ValueError("Bedrock did not return a JSON object")
#     return json.loads(match.group(0))


def _bedrock_model():
    if not STRANDS_AVAILABLE:
        raise RuntimeError("strands-agents is not installed")
    if LLM_PROVIDER == "groq":
        if not GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not configured")
        return OpenAIModel(
            client_args={
                "api_key": GROQ_API_KEY,
                "base_url": "https://api.groq.com/openai/v1",
            },
            model_id=GROQ_LLM_MODEL,
            params={"temperature": 0.1},
        )
    return BedrockModel(model_id=BEDROCK_MODEL_ID, region_name=AWS_REGION, temperature=0.1)


def _bedrock_json(
    prompt: str,
    *,
    image_bytes: bytes | None = None,
    image_format: str = "jpeg",
    model_id: str | None = None,
) -> dict:
    """Call Groq (text or vision) or Bedrock Converse and parse a JSON object."""
    if LLM_PROVIDER == "groq":
        if not GROQ_API_KEY or Groq is None:
            raise RuntimeError("Groq is not configured. Install groq and set GROQ_API_KEY.")
        client = Groq(api_key=GROQ_API_KEY)
        if image_bytes is not None:
            if image_format not in {"jpeg", "png", "gif", "webp"}:
                image_format = "jpeg"
            b64_img = base64.b64encode(image_bytes).decode("utf-8")
            content: str | list[dict] = [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/{image_format};base64,{b64_img}"},
                },
            ]
            target_model = GROQ_VISION_MODEL
        else:
            content = prompt
            target_model = GROQ_LLM_MODEL

        resp = client.chat.completions.create(
            model=target_model,
            messages=[{"role": "user", "content": content}],
            temperature=0.1,
            max_tokens=1200,
        )
        text_out = resp.choices[0].message.content or ""
    else:
        content = [{"text": prompt}]
        if image_bytes is not None:
            if image_format not in {"jpeg", "png", "gif", "webp"}:
                image_format = "jpeg"
            content.append({"image": {"format": image_format, "source": {"bytes": image_bytes}}})
        response = _bedrock_runtime.converse(
            modelId=model_id or BEDROCK_MODEL_ID,
            messages=[{"role": "user", "content": content}],
            inferenceConfig={"maxTokens": 1200, "temperature": 0.1},
        )
        text_out = "".join(
            block.get("text", "")
            for block in response.get("output", {}).get("message", {}).get("content", [])
        )

    match = re.search(r"\{[\s\S]*\}", text_out)
    if not match:
        raise ValueError("Model did not return a JSON object")
    return json.loads(match.group(0))


def _load_photo_bytes(photo_key: str) -> tuple[bytes, str]:
    key = (photo_key or "").strip()
    if not key:
        raise ValueError("No photo key was supplied")
    if key.startswith("local-uploads/"):
        local_path = (LOCAL_UPLOAD_DIR / Path(key).name).resolve()
        if local_path.parent != LOCAL_UPLOAD_DIR.resolve() or not local_path.exists():
            raise FileNotFoundError("Local photo evidence was not found")
        data = local_path.read_bytes()
        ext = local_path.suffix.lower().lstrip(".")
    elif AWS_STORAGE_ENABLED:
        obj = _s3.get_object(Bucket=S3_BUCKET, Key=key)
        data = obj["Body"].read(MAX_UPLOAD_BYTES + 1)
        ext = Path(key).suffix.lower().lstrip(".")
    else:
        raise ValueError("Photo evidence is not available in configured storage")
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Photo is empty or exceeds the configured size limit")
    image_format = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "gif": "gif", "webp": "webp"}.get(ext, "jpeg")
    return data, image_format


def _fallback_needs(transcript: str, item: dict) -> dict:
    text = (transcript or "").lower()
    inferred_size = None
    match = re.search(r"\b(\d{1,2})\s*(?:people|persons|members|beds|log|जन|लोगों)\b", text)
    if match:
        inferred_size = int(match.group(1))
    group_type = item.get("group_type") or "individual"
    if group_type == "individual" and any(word in text for word in ["family", "बच्चे", "children", "wife", "husband", "परिवार"]):
        group_type = "family"
    if group_type == "individual" and any(word in text for word in ["women", "महिला", "ladies"]):
        group_type = "women"
    return {
        "group_size": max(1, min(30, int(item.get("group_size") or inferred_size or 1))),
        "group_type": group_type if group_type in {"individual", "family", "women", "elderly"} else "individual",
        "medical_need": bool(item.get("medical_need")) or any(word in text for word in ["medical", "sick", "hospital", "बीमार", "दवा"]),
        "urgent": any(word in text for word in ["urgent", "cold", "freezing", "child", "injury", "emergency", "ठंड", "बच्चा"]),
        "accessibility_need": any(word in text for word in ["wheelchair", "disabled", "दिव्यांग", "चलने में"]),
        "summary": (transcript or item.get("notes") or "Shelter assistance requested")[:500],
        "confidence": "rule_based_fallback",
    }


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _shelter_is_compatible(shelter: dict, needs: dict) -> bool:
    if not shelter.get("verified"):
        return False
    if int(shelter.get("available_beds", 0)) < int(needs.get("group_size", 1)):
        return False
    group_type = needs.get("group_type", "individual")
    if group_type == "family" and not shelter.get("family_accommodation"):
        return False
    if group_type == "women" and not shelter.get("women_safe"):
        return False
    # Sanitation veto: do not route into a shelter explicitly marked unsafe or unverified.
    if shelter.get("toilet_working") is not True:
        return False
    if str(shelter.get("sanitation_status", "")).lower() in {"blocked", "unsafe", "vetoed", "failed"}:
        return False
    return True


def _find_shelters_for_needs(needs: dict, latitude: float | None, longitude: float | None) -> list[dict]:
    candidates = []
    for shelter in _get_shelters():
        if not _shelter_is_compatible(shelter, needs):
            continue
        candidate = dict(shelter)
        if latitude is not None and longitude is not None:
            try:
                candidate["distance_km"] = round(_haversine_km(float(latitude), float(longitude), float(shelter["latitude"]), float(shelter["longitude"])), 2)
            except (KeyError, TypeError, ValueError):
                candidate["distance_km"] = None
        else:
            candidate["distance_km"] = None
        candidates.append(candidate)
    candidates.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] if x["distance_km"] is not None else 999999, -int(x.get("available_beds", 0))))
    return candidates


def _check_sanitation(shelter_id: str) -> dict:
    shelter = _get_shelter(shelter_id)
    if not shelter:
        return {"shelter_id": shelter_id, "ok": False, "status": "NOT_FOUND", "reason": "Shelter record not found"}
    ok = shelter.get("verified") is True and shelter.get("toilet_working") is True
    veto = str(shelter.get("sanitation_status", "")).lower() in {"blocked", "unsafe", "vetoed", "failed"}
    ok = ok and not veto
    return {
        "shelter_id": shelter_id,
        "ok": ok,
        "status": "VERIFIED_OK" if ok else "ROUTING_BLOCKED",
        "toilet_working": shelter.get("toilet_working"),
        "sanitation_status": shelter.get("sanitation_status", "not_recorded"),
        "last_verified_at": shelter.get("last_verified_at"),
        "reason": "Sanitation and verification checks passed" if ok else "Shelter is not currently safe to route to",
    }


def _reserve_beds_atomic(
    *, shelter_id: str, user_id: str, user_name: str, beds_requested: int,
    group_type: str, notes: str = "", incident_id: str | None = None,
) -> dict:
    reservation_id = f"RSV-{uuid.uuid4().hex[:10].upper()}"
    current = _get_shelter(shelter_id)
    if not current:
        raise HTTPException(status_code=404, detail="Shelter not found")
    if not _shelter_is_compatible(current, {"group_size": beds_requested, "group_type": group_type}):
        raise HTTPException(status_code=409, detail="Shelter is no longer compatible or verified for this request")
    created = now_iso()
    item = {
        "reservation_id": reservation_id, "incident_id": incident_id,
        "shelter_id": shelter_id, "shelter_name": current.get("name"),
        "user_id": user_id, "user_name": user_name,
        "beds_requested": beds_requested, "group_type": group_type,
        "notes": notes, "status": "RESERVED", "created_at": created, "updated_at": created,
    }
    try:
        if AWS_DDB_ENABLED:
            values = {
                ":beds": {"N": str(beds_requested)}, ":now": {"S": created},
                ":verified": {"BOOL": True}, ":toilet": {"BOOL": True},
                ":blocked": {"S": "blocked"}, ":unsafe": {"S": "unsafe"},
                ":vetoed": {"S": "vetoed"}, ":failed": {"S": "failed"},
            }
            compatibility_condition = ""
            if group_type == "family":
                compatibility_condition = " AND family_accommodation = :compatible"
                values[":compatible"] = {"BOOL": True}
            elif group_type == "women":
                compatibility_condition = " AND women_safe = :compatible"
                values[":compatible"] = {"BOOL": True}
            transactions = [
                {"Update": {
                    "TableName": SHELTERS_TABLE_NAME,
                    "Key": {"shelter_id": {"S": shelter_id}},
                    "UpdateExpression": "SET available_beds = available_beds - :beds, reserved_beds = if_not_exists(reserved_beds, :zero) + :beds, updated_at = :now",
                    "ConditionExpression": (
                        "attribute_exists(shelter_id) AND available_beds >= :beds AND verified = :verified "
                        "AND toilet_working = :toilet AND (attribute_not_exists(sanitation_status) OR "
                        "(sanitation_status <> :blocked AND sanitation_status <> :unsafe AND "
                        "sanitation_status <> :vetoed AND sanitation_status <> :failed))"
                    ) + compatibility_condition,
                    "ExpressionAttributeValues": {**values, ":zero": {"N": "0"}},
                }},
                {"Put": {
                    "TableName": RESERVATIONS_TABLE_NAME,
                    "Item": _serialize_item(item),
                    "ConditionExpression": "attribute_not_exists(reservation_id)",
                }},
            ]
            if incident_id:
                transactions.append({"Update": {
                    "TableName": INCIDENTS_TABLE_NAME,
                    "Key": {"incident_id": {"S": incident_id}},
                    "UpdateExpression": "SET #status = :reserved, reservation_id = :reservation, matched_shelter_id = :shelter, matched_shelter_name = :shelter_name, updated_at = :now",
                    "ConditionExpression": "attribute_exists(incident_id)",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {
                        ":reserved": {"S": "RESERVED"}, ":reservation": {"S": reservation_id},
                        ":shelter": {"S": shelter_id}, ":shelter_name": {"S": current.get("name", "")}, ":now": {"S": created},
                    },
                }})
            _ddb_client.transact_write_items(TransactItems=transactions)
        elif DEMO_MODE:
            with _local_lock:
                live = next((s for s in _DEMO_SHELTERS if s["shelter_id"] == shelter_id), None)
                if not live or not _shelter_is_compatible(live, {"group_size": beds_requested, "group_type": group_type}):
                    remaining = int(live.get("available_beds", 0)) if live else 0
                    raise HTTPException(status_code=409, detail=f"Shelter is no longer compatible. {remaining} bed(s) remain")
                live["available_beds"] -= beds_requested
                live["reserved_beds"] = int(live.get("reserved_beds", 0)) + beds_requested
                live["updated_at"] = created
                _local_reservations[reservation_id] = item
                if incident_id and incident_id in _local_incidents:
                    incident = _local_incidents[incident_id]
                    incident.update({"status": "RESERVED", "reservation_id": reservation_id, "matched_shelter_id": shelter_id, "matched_shelter_name": current.get("name"), "updated_at": created})
        else:
            raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    except HTTPException:
        raise
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"TransactionCanceledException", "ConditionalCheckFailedException"}:
            latest = _get_shelter(shelter_id)
            remaining = latest.get("available_beds", 0) if latest else 0
            raise HTTPException(status_code=409, detail=f"Beds or shelter status changed during allocation. {remaining} bed(s) remain")
        raise HTTPException(status_code=503, detail=f"Could not reserve beds: {exc}")
    return {
        "reservation_id": reservation_id, "status": "RESERVED", "beds_reserved": beds_requested,
        "shelter_id": shelter_id, "shelter_name": current.get("name"),
        "message": "Beds have been temporarily reserved. Check-in is confirmed by the shelter.",
    }


def _update_incident_workflow(incident_id: str, fields: dict) -> None:
    clean_fields = {k: v for k, v in fields.items() if v is not None}
    if not clean_fields:
        return
    if AWS_DDB_ENABLED:
        names = {f"#k{i}": key for i, key in enumerate(clean_fields)}
        values = {f":v{i}": _ddb_safe(value) for i, value in enumerate(clean_fields.values())}
        update = "SET " + ", ".join(f"#k{i} = :v{i}" for i in range(len(clean_fields)))
        _incident_table().update_item(Key={"incident_id": incident_id}, UpdateExpression=update, ExpressionAttributeNames=names, ExpressionAttributeValues=values)
    elif DEMO_MODE:
        with _local_lock:
            if incident_id in _local_incidents:
                _local_incidents[incident_id].update(clean_fields)


def _run_triage_and_allocation(incident: dict) -> dict:
    """Two focused Strands agents: intake triage, then verified shelter allocation."""
    state: dict[str, Any] = {
        "needs": None, "photo_context": None, "candidates": [],
        "sanitation": {}, "reservation": None, "events": [],
        "agent_mode": "deterministic_fallback",
    }
    transcript = (incident.get("transcript") or "").strip()
    photo_key = incident.get("photo_key") or ""
    user_fields = {
        "group_size": int(incident.get("group_size") or 1),
        "group_type": incident.get("group_type") or "individual",
        "medical_need": bool(incident.get("medical_need")),
        "notes": incident.get("notes") or "",
    }

    def _groq_transcript() -> str:
        job = TRANSCRIPTION_JOBS.get(incident.get("transcription_job_id") or "", {})
        if job.get("provider") == "groq-whisper":
            return str(job.get("transcript") or "")
        return ""

    def _source_text() -> str:
        return (transcript or _groq_transcript() or user_fields["notes"]).strip()

    def _extract_text(transcript_text: str = "") -> dict:
        source_text = (transcript_text or _source_text()).strip()
        if not source_text:
            return _fallback_needs(source_text, {**incident, **user_fields})
        return _bedrock_json(
            "Extract winter shelter assistance needs from this citizen message. Return ONLY JSON with keys: "
            "summary (string), urgent (boolean), accessibility_need (boolean), medical_need (boolean), "
            "group_type (individual|family|women|elderly), group_size (integer 1..30), "
            "requested_facilities (array of strings). Do not infer identity, age, gender or medical diagnosis "
            "from appearance. Explicit form fields are authoritative and will be merged by the application.\n"
            f"Citizen message: {source_text[:8000]}"
        )

    def _extract_photo(key: str) -> dict:
        image_bytes, image_format = _load_photo_bytes(key)
        return _bedrock_json(
            "Review this citizen-submitted photo only for visible environmental or shelter conditions relevant "
            "to emergency accommodation. Return ONLY JSON with keys: summary (string), visible_conditions "
            "(array), possible_resource_needs (array), confidence (low|medium|high). Do not identify people, "
            "infer personal attributes, diagnose illness, or claim facts that are not visibly evident. Treat this "
            "as supplementary evidence; never override the citizen's explicit group or medical fields.",
            image_bytes=image_bytes, image_format=image_format, model_id=BEDROCK_VISION_MODEL_ID,
        )

    def _record_needs(parsed: dict, source: str) -> dict:
        parsed = parsed if isinstance(parsed, dict) else {}
        allowed_types = {"individual", "family", "women", "elderly"}
        needs = {
            "summary": str(parsed.get("summary") or _source_text() or "Shelter assistance requested")[:500],
            "group_size": user_fields["group_size"],
            "group_type": user_fields["group_type"] if user_fields["group_type"] in allowed_types else "individual",
            "medical_need": user_fields["medical_need"] or bool(parsed.get("medical_need")),
            "urgent": bool(parsed.get("urgent", False)),
            "accessibility_need": bool(parsed.get("accessibility_need", False)),
            "requested_facilities": parsed.get("requested_facilities", []) if isinstance(parsed.get("requested_facilities", []), list) else [],
            "extraction_source": source,
        }
        state["needs"] = needs
        state["events"].append({"step": "triage", "status": "completed", "summary": "Structured shelter needs extracted"})
        return needs

    def _do_find(latitude: float | None = None, longitude: float | None = None) -> dict:
        needs = state.get("needs") or _fallback_needs(_source_text(), {**incident, **user_fields})
        resolved_latitude = latitude if latitude is not None else incident.get("latitude")
        resolved_longitude = longitude if longitude is not None else incident.get("longitude")
        candidates = _find_shelters_for_needs(needs, resolved_latitude, resolved_longitude)
        state["candidates"] = candidates
        state["events"].append({"step": "shelter_search", "status": "completed", "candidate_count": len(candidates)})
        return {"candidates": [{"shelter_id": c["shelter_id"], "name": c.get("name"), "distance_km": c.get("distance_km"), "available_beds": c.get("available_beds"), "family_accommodation": c.get("family_accommodation"), "women_safe": c.get("women_safe"), "toilet_working": c.get("toilet_working")} for c in candidates[:6]], "count": len(candidates)}

    def _do_sanitation(shelter_id: str) -> dict:
        result = _check_sanitation(shelter_id)
        state["sanitation"][shelter_id] = result
        state["events"].append({"step": "sanitation_check", "status": "passed" if result["ok"] else "blocked", "shelter_id": shelter_id})
        return result

    def _do_reserve(shelter_id: str) -> dict:
        if state.get("reservation"):
            return {"status": "ALREADY_RESERVED", "reservation": state["reservation"]}
        candidate_ids = {candidate["shelter_id"] for candidate in state.get("candidates", [])}
        if shelter_id not in candidate_ids:
            raise ValueError("Allocation agent may reserve only a shelter returned by find_compatible_shelter")
        sanitation = state["sanitation"].get(shelter_id) or _do_sanitation(shelter_id)
        if not sanitation.get("ok"):
            raise ValueError("Sanitation check did not pass; reservation denied")
        result = _reserve_beds_atomic(
            shelter_id=shelter_id, user_id=incident.get("user_id", "unknown"),
            user_name=incident.get("user_name", ""), beds_requested=int(user_fields["group_size"]),
            group_type=user_fields["group_type"], notes=user_fields["notes"], incident_id=incident.get("incident_id"),
        )
        state["reservation"] = result
        state["events"].append({"step": "reservation", "status": "reserved", "shelter_id": shelter_id})
        return result

    if REQUIRE_AGENTIC_AI and (not AGENTIC_ENABLED or not STRANDS_AVAILABLE):
        raise HTTPException(status_code=503, detail="Strands Agents is required but not enabled or installed")

    if AGENTIC_ENABLED and STRANDS_AVAILABLE:
        try:
            @strands_tool
            def extract_needs_from_text() -> dict:
                """Extract structured needs from the exact citizen transcript or written notes submitted with this incident."""
                return _record_needs(_extract_text(_source_text()), "bedrock_text")

            @strands_tool
            def extract_needs_from_photo() -> dict:
                """Use Bedrock multimodal vision on this incident's attached photo for supplementary visible context."""
                try:
                    parsed = _extract_photo(photo_key)
                    state["photo_context"] = parsed
                    state["events"].append({"step": "photo_extraction", "status": "completed"})
                    return parsed
                except Exception as exc:
                    state["events"].append({"step": "photo_extraction", "status": "unavailable", "message": str(exc)[:200]})
                    return {"status": "UNAVAILABLE", "message": str(exc)[:200]}

            triage_tools = [extract_needs_from_text]
            if incident.get("transcription_job_id"):
                @strands_tool
                def transcribe_voice_note() -> dict:
                    """Retrieve this incident's existing transcript created by the Groq Whisper endpoint."""
                    job = TRANSCRIPTION_JOBS.get(incident.get("transcription_job_id"))
                    if not job or job.get("provider") != "groq-whisper":
                        return {"status": "NOT_FOUND", "provider": "groq-whisper", "transcript": _source_text()}
                    return {"status": job.get("status", "COMPLETED"), "provider": "groq-whisper", "language_code": job.get("language_code"), "transcript": job.get("transcript", "")}
                triage_tools.insert(0, transcribe_voice_note)
            if photo_key:
                triage_tools.append(extract_needs_from_photo)
            triage_agent = Agent(
                model=_bedrock_model(), tools=triage_tools,
                system_prompt=("You are AshrayAI's Intake/Triage Agent. Call extract_needs_from_text to parse the exact "
                               "citizen transcript or notes captured by the server, and extract_needs_from_photo when a photo "
                               "is attached. If a Groq transcription job ID is supplied, call transcribe_voice_note to retrieve "
                               "that incident's existing Groq Whisper transcript. Tool inputs are bound to this incident. "
                               "Do not invent facts. The form's group size, group type and medical flag are authoritative. Return a "
                               "short operational summary after calling the tools."),
                callback_handler=None,
            )
            triage_prompt = f"Citizen transcript: {transcript}\nGroq job ID: {incident.get('transcription_job_id') or 'none'}\nPhoto key: {photo_key or 'none'}\nForm fields: {json.dumps(user_fields)}"
            triage_agent(triage_prompt)
            if not state.get("needs"):
                _record_needs(_extract_text(_source_text()), "bedrock_text_fallback")
            if photo_key and state.get("photo_context") is None:
                try:
                    state["photo_context"] = _extract_photo(photo_key)
                except Exception as exc:
                    logger.warning("Photo context extraction skipped: %s", exc)

            @strands_tool
            def find_compatible_shelter() -> dict:
                """Find nearest verified shelters using the incident's server-recorded location and structured needs."""
                return _do_find(incident.get("latitude"), incident.get("longitude"))

            @strands_tool
            def check_sanitation_status(shelter_id: str) -> dict:
                """Check the latest shelter verification and sanitation status before routing or booking."""
                return _do_sanitation(shelter_id)

            @strands_tool
            def reserve_beds_atomic(shelter_id: str) -> dict:
                """Atomically reserve the requested beds for a matched incident; cannot overbook or use unverified shelters."""
                return _do_reserve(shelter_id)

            allocation_agent = Agent(
                model=_bedrock_model(), tools=[find_compatible_shelter, check_sanitation_status, reserve_beds_atomic],
                system_prompt=("You are AshrayAI's Shelter Matching/Allocation Agent. You MUST call find_compatible_shelter "
                               "first, then check_sanitation_status on the best candidate before calling reserve_beds_atomic. "
                               "Only reserve a candidate returned by the search. Prefer shortest distance; use medical proximity "
                               "only as a ranking signal. Do not claim a reservation unless the reservation tool returns success. "
                               "If no candidate is suitable, explain that no verified match is available."),
                callback_handler=None,
            )
            allocation_agent(
                "Find and reserve a suitable shelter for this incident. "
                f"Needs: {json.dumps(state['needs'], ensure_ascii=False)}. "
                f"User location: latitude={incident.get('latitude')}, longitude={incident.get('longitude')}. "
                f"Requested beds: {user_fields['group_size']}. Group type: {user_fields['group_type']}."
            )
            state["agent_mode"] = "strands_bedrock" if state.get("reservation") else "strands_bedrock_no_match"
        except Exception as exc:
            logger.exception("Strands workflow failed; applying deterministic safe fallback")
            state["events"].append({"step": "agent_fallback", "status": "fallback", "message": str(exc)[:250]})
            state["agent_mode"] = "hybrid_fallback"
            if REQUIRE_AGENTIC_AI:
                raise HTTPException(status_code=503, detail="Required Strands/Bedrock workflow failed; incident is saved for operator review")

    # Predictable safe fallback for local demos or if a model/tool call fails.
    if not state.get("needs"):
        try:
            parsed = _extract_text(transcript) if STRANDS_AVAILABLE and AGENTIC_ENABLED else _fallback_needs(transcript, {**incident, **user_fields})
        except Exception:
            parsed = _fallback_needs(transcript, {**incident, **user_fields})
        _record_needs(parsed, "fallback")
    if not state.get("candidates"):
        _do_find(incident.get("latitude"), incident.get("longitude"))
    if not state.get("reservation"):
        for candidate in state.get("candidates", []):
            if state["agent_mode"] == "strands_bedrock_no_match":
                state["agent_mode"] = "hybrid_fallback"
            sanitation = _do_sanitation(candidate["shelter_id"])
            if not sanitation.get("ok"):
                continue
            try:
                _do_reserve(candidate["shelter_id"])
                break
            except HTTPException as exc:
                if exc.status_code == 409:
                    continue
                raise
    reservation = state.get("reservation")
    if reservation:
        match = next((x for x in state["candidates"] if x["shelter_id"] == reservation["shelter_id"]), {})
        final_status = "RESERVED"
        _update_incident_workflow(incident["incident_id"], {
            "status": final_status, "needs": state["needs"], "photo_context": state.get("photo_context"),
            "matched_shelter_id": reservation["shelter_id"], "matched_shelter_name": reservation.get("shelter_name"),
            "reservation_id": reservation["reservation_id"], "allocation_distance_km": match.get("distance_km"),
            "agent_mode": state["agent_mode"], "agent_workflow": state["events"], "updated_at": now_iso(),
        })
        return {"status": final_status, "needs": state["needs"], "reservation": reservation,
                "matched_shelter": {"shelter_id": reservation["shelter_id"], "name": reservation.get("shelter_name"), "distance_km": match.get("distance_km")},
                "agent_mode": state["agent_mode"], "workflow": state["events"]}

    _update_incident_workflow(incident["incident_id"], {
        "status": "UNDER_REVIEW", "needs": state["needs"], "photo_context": state.get("photo_context"),
        "agent_mode": state["agent_mode"], "agent_workflow": state["events"],
        "allocation_message": "No verified compatible shelter with sufficient available beds was found.", "updated_at": now_iso(),
    })
    return {"status": "UNDER_REVIEW", "needs": state["needs"], "reservation": None,
            "matched_shelter": None, "message": "Your request is saved. The response team needs to review shelter availability.",
            "agent_mode": state["agent_mode"], "workflow": state["events"]}


# Future extension hooks. They intentionally do not report a successful audit/dispatch yet.
def audit_shelter_photos(shelter_id: str, evidence_keys: list[str]) -> dict:
    return {"status": "NOT_IMPLEMENTED", "hook": "audit_shelter_photos", "shelter_id": shelter_id, "evidence_count": len(evidence_keys)}


def apply_volunteer_veto(shelter_id: str, report_id: str, reason: str) -> dict:
    return {"status": "NOT_IMPLEMENTED", "hook": "apply_volunteer_veto", "shelter_id": shelter_id, "report_id": report_id, "reason": reason}


def verify_physical_bounds(shelter_id: str, measured_area_sqm: float) -> dict:
    return {"status": "NOT_IMPLEMENTED", "hook": "verify_physical_bounds", "shelter_id": shelter_id, "measured_area_sqm": measured_area_sqm}


def dispatch_rescue_van(incident_id: str, shelter_id: str) -> dict:
    return {"status": "NOT_IMPLEMENTED", "hook": "dispatch_rescue_van", "incident_id": incident_id, "shelter_id": shelter_id}


def open_micro_pledge_campaign(shelter_id: str, deficit_type: str, quantity: int) -> dict:
    return {"status": "NOT_IMPLEMENTED", "hook": "open_micro_pledge_campaign", "shelter_id": shelter_id, "deficit_type": deficit_type, "quantity": quantity}

# ------------------------- End Strands / Bedrock workflow -------------------------


class IncidentCreate(BaseModel):
    user_id: str = Field(min_length=1, max_length=120)
    user_name: str = Field(default="", max_length=120)
    transcript: str = Field(default="", max_length=10000)
    language_code: str = Field(default="hi-IN", max_length=20)
    group_size: int = Field(default=1, ge=1, le=30)
    group_type: str = Field(default="individual", max_length=40)
    medical_need: bool = False
    notes: str = Field(default="", max_length=3000)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_label: str = Field(default="", max_length=300)
    photo_key: Optional[str] = None
    transcription_job_id: Optional[str] = None


class ReservationCreate(BaseModel):
    shelter_id: str = Field(min_length=1, max_length=150)
    user_id: str = Field(min_length=1, max_length=120)
    user_name: str = Field(default="", max_length=120)
    beds_requested: int = Field(ge=1, le=30)
    group_type: str = Field(default="individual", max_length=40)
    notes: str = Field(default="", max_length=2000)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "ashrayai-backend",
        "region": AWS_REGION,
        "storage": "aws-s3" if AWS_STORAGE_ENABLED else "local-demo",
        "database": "dynamodb" if AWS_DDB_ENABLED else ("in-memory-demo" if DEMO_MODE else "not-configured"),
        "transcription": "groq-whisper" if GROQ_API_KEY else "not-configured",
        "agentic_ai": "strands-bedrock" if AGENTIC_ENABLED and STRANDS_AVAILABLE else "deterministic-fallback",
        "bedrock_model_id": BEDROCK_MODEL_ID if AGENTIC_ENABLED and STRANDS_AVAILABLE else None,
    }


@app.get("/api/shelters")
def list_shelters():
    shelters = _get_shelters()
    return {"items": shelters, "count": len(shelters), "source": "DYNAMODB" if AWS_DDB_ENABLED else "SIMULATED_DEMO_DATA"}


@app.get("/api/shelters/{shelter_id}")
def shelter_detail(shelter_id: str):
    item = _get_shelter(shelter_id)
    if not item:
        raise HTTPException(status_code=404, detail="Shelter not found")
    return item


@app.post("/api/incidents", status_code=201)
def create_incident(req: IncidentCreate):
    """Persist the citizen request, then run triage and atomic shelter allocation."""
    if not (req.transcript.strip() or req.photo_key or req.notes.strip()):
        raise HTTPException(status_code=422, detail="Add a voice transcript, photo, or written description before submitting")

    incident_id = f"INC-{uuid.uuid4().hex[:10].upper()}"
    stamp = now_iso()
    item = {
        "incident_id": incident_id, **req.model_dump(), "status": "UNDER_REVIEW",
        "created_at": stamp, "updated_at": stamp,
    }
    try:
        if AWS_DDB_ENABLED:
            _incident_table().put_item(Item=_ddb_safe(item), ConditionExpression="attribute_not_exists(incident_id)")
        elif DEMO_MODE:
            with _local_lock:
                _local_incidents[incident_id] = item
        else:
            raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    except ClientError as exc:
        raise HTTPException(status_code=503, detail=f"Could not save the incident: {exc}")

    try:
        allocation = _run_triage_and_allocation(item)
    except HTTPException as exc:
        logger.exception("Incident allocation failed for %s", incident_id)
        _update_incident_workflow(incident_id, {"status": "UNDER_REVIEW", "allocation_message": exc.detail, "updated_at": now_iso()})
        if REQUIRE_AGENTIC_AI:
            raise
        allocation = {"status": "UNDER_REVIEW", "reservation": None, "matched_shelter": None,
                      "message": "Your request was saved and needs operator review.", "agent_mode": "workflow_error", "workflow": []}
    except Exception as exc:
        logger.exception("Unexpected incident allocation error for %s", incident_id)
        _update_incident_workflow(incident_id, {"status": "UNDER_REVIEW", "allocation_message": str(exc)[:400], "updated_at": now_iso()})
        allocation = {"status": "UNDER_REVIEW", "reservation": None, "matched_shelter": None,
                      "message": "Your request was saved and needs operator review.", "agent_mode": "workflow_error", "workflow": []}

    return {
        "incident_id": incident_id,
        "status": allocation.get("status", "UNDER_REVIEW"),
        "message": allocation.get("message") or (allocation.get("reservation") or {}).get("message", "Your request has been recorded."),
        "needs": allocation.get("needs"),
        "reservation": allocation.get("reservation"),
        "matched_shelter": allocation.get("matched_shelter"),
        "agent_mode": allocation.get("agent_mode"),
        "workflow": allocation.get("workflow", []),
    }


@app.get("/api/requests")
def list_requests(user_id: str = Query(..., min_length=1)):
    if AWS_DDB_ENABLED:
        try:
            incidents = _scan_all(INCIDENTS_TABLE_NAME)
            reservations = _scan_all(RESERVATIONS_TABLE_NAME)
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not load requests: {exc}")
    elif DEMO_MODE:
        with _local_lock:
            incidents = list(_local_incidents.values())
            reservations = list(_local_reservations.values())
    else:
        raise HTTPException(status_code=503, detail="DynamoDB is not configured")

    if user_id != "all":
        incidents = [x for x in incidents if x.get("user_id") == user_id]
        reservations = [x for x in reservations if x.get("user_id") == user_id]
    shelter_names = {s["shelter_id"]: s["name"] for s in _get_shelters()}
    linked_reservation_ids = {x.get("reservation_id") for x in incidents if x.get("reservation_id")}
    results = []
    for item in incidents:
        results.append({
            "id": item.get("incident_id"), "type": "incident",
            "status": item.get("status", "SUBMITTED"), "created_at": item.get("created_at"),
            "transcript": item.get("transcript"), "group_size": item.get("group_size"),
            "location_label": item.get("location_label"), "shelter_id": item.get("matched_shelter_id"),
            "shelter_name": item.get("matched_shelter_name"), "reservation_id": item.get("reservation_id"),
            "beds_requested": item.get("group_size"), "agent_mode": item.get("agent_mode"),
            "allocation_message": item.get("allocation_message"),
        })
    # Avoid showing a second, duplicate row for reservations already attached to an incident.
    for item in reservations:
        if item.get("reservation_id") in linked_reservation_ids:
            continue
        results.append({
            "id": item.get("reservation_id"), "type": "reservation",
            "status": item.get("status", "RESERVED"), "created_at": item.get("created_at"),
            "shelter_id": item.get("shelter_id"),
            "shelter_name": item.get("shelter_name") or shelter_names.get(item.get("shelter_id")),
            "beds_requested": item.get("beds_requested"), "group_type": item.get("group_type"),
        })
    results.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    return {"items": results, "count": len(results)}


@app.post("/api/reservations", status_code=201)
def create_reservation(req: ReservationCreate):
    result = _reserve_beds_atomic(
        shelter_id=req.shelter_id, user_id=req.user_id, user_name=req.user_name,
        beds_requested=req.beds_requested, group_type=req.group_type, notes=req.notes,
    )
    return result


@app.delete("/api/reservations/{reservation_id}")
def cancel_reservation(reservation_id: str):
    if AWS_DDB_ENABLED:
        try:
            reservation = _reservation_table().get_item(Key={"reservation_id": reservation_id}, ConsistentRead=True).get("Item")
            if not reservation:
                raise HTTPException(status_code=404, detail="Reservation not found")
            if reservation.get("status") != "RESERVED":
                raise HTTPException(status_code=409, detail="Only active reservations can be cancelled")
            beds = int(reservation["beds_requested"]); shelter_id = reservation["shelter_id"]; stamp = now_iso()
            cancel_ops = [
                {"Update": {"TableName": SHELTERS_TABLE_NAME, "Key": {"shelter_id": {"S": shelter_id}}, "UpdateExpression": "SET reserved_beds = reserved_beds - :beds, available_beds = available_beds + :beds, updated_at = :now", "ConditionExpression": "reserved_beds >= :beds", "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":now": {"S": stamp}}}},
                {"Update": {"TableName": RESERVATIONS_TABLE_NAME, "Key": {"reservation_id": {"S": reservation_id}}, "UpdateExpression": "SET #status = :cancelled, updated_at = :now", "ConditionExpression": "#status = :reserved", "ExpressionAttributeNames": {"#status": "status"}, "ExpressionAttributeValues": {":cancelled": {"S": "CANCELLED"}, ":reserved": {"S": "RESERVED"}, ":now": {"S": stamp}}}},
            ]
            if reservation.get("incident_id"):
                cancel_ops.append({"Update": {"TableName": INCIDENTS_TABLE_NAME, "Key": {"incident_id": {"S": reservation["incident_id"]}}, "UpdateExpression": "SET #status = :cancelled, updated_at = :now", "ExpressionAttributeNames": {"#status": "status"}, "ExpressionAttributeValues": {":cancelled": {"S": "CANCELLED"}, ":now": {"S": stamp}}}})
            _ddb_client.transact_write_items(TransactItems=cancel_ops)
        except HTTPException:
            raise
        except ClientError as exc:
            raise HTTPException(status_code=409, detail=f"Could not cancel reservation: {exc}")
    elif DEMO_MODE:
        with _local_lock:
            reservation = _local_reservations.get(reservation_id)
            if not reservation:
                raise HTTPException(status_code=404, detail="Reservation not found")
            if reservation["status"] != "RESERVED":
                raise HTTPException(status_code=409, detail="Only active reservations can be cancelled")
            shelter = next(s for s in _DEMO_SHELTERS if s["shelter_id"] == reservation["shelter_id"])
            beds = int(reservation["beds_requested"])
            shelter["reserved_beds"] -= beds; shelter["available_beds"] += beds
            reservation["status"] = "CANCELLED"; reservation["updated_at"] = now_iso()
            if reservation.get("incident_id") in _local_incidents:
                _local_incidents[reservation["incident_id"]].update({"status": "CANCELLED", "updated_at": now_iso()})
    else:
        raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    return {"reservation_id": reservation_id, "status": "CANCELLED"}


@app.post("/api/reservations/{reservation_id}/check-in")
def check_in_reservation(reservation_id: str):
    """Caretaker/admin action: reserved beds become occupied only after physical arrival."""
    stamp = now_iso()
    if AWS_DDB_ENABLED:
        try:
            reservation = _reservation_table().get_item(Key={"reservation_id": reservation_id}, ConsistentRead=True).get("Item")
            if not reservation:
                raise HTTPException(status_code=404, detail="Reservation not found")
            if reservation.get("status") != "RESERVED":
                raise HTTPException(status_code=409, detail="Reservation is not awaiting check-in")
            beds = int(reservation["beds_requested"]); shelter_id = reservation["shelter_id"]
            checkin_ops = [
                {"Update": {"TableName": SHELTERS_TABLE_NAME, "Key": {"shelter_id": {"S": shelter_id}}, "UpdateExpression": "SET reserved_beds = reserved_beds - :beds, occupied_beds = occupied_beds + :beds, updated_at = :now", "ConditionExpression": "reserved_beds >= :beds", "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":now": {"S": stamp}}}},
                {"Update": {"TableName": RESERVATIONS_TABLE_NAME, "Key": {"reservation_id": {"S": reservation_id}}, "UpdateExpression": "SET #status = :checked, updated_at = :now", "ConditionExpression": "#status = :reserved", "ExpressionAttributeNames": {"#status": "status"}, "ExpressionAttributeValues": {":checked": {"S": "CHECKED_IN"}, ":reserved": {"S": "RESERVED"}, ":now": {"S": stamp}}}},
            ]
            if reservation.get("incident_id"):
                checkin_ops.append({"Update": {"TableName": INCIDENTS_TABLE_NAME, "Key": {"incident_id": {"S": reservation["incident_id"]}}, "UpdateExpression": "SET #status = :checked, updated_at = :now", "ExpressionAttributeNames": {"#status": "status"}, "ExpressionAttributeValues": {":checked": {"S": "CHECKED_IN"}, ":now": {"S": stamp}}}})
            _ddb_client.transact_write_items(TransactItems=checkin_ops)
        except HTTPException:
            raise
        except ClientError as exc:
            raise HTTPException(status_code=409, detail=f"Could not check in reservation: {exc}")
    elif DEMO_MODE:
        with _local_lock:
            reservation = _local_reservations.get(reservation_id)
            if not reservation:
                raise HTTPException(status_code=404, detail="Reservation not found")
            if reservation["status"] != "RESERVED":
                raise HTTPException(status_code=409, detail="Reservation is not awaiting check-in")
            shelter = next(s for s in _DEMO_SHELTERS if s["shelter_id"] == reservation["shelter_id"])
            beds = int(reservation["beds_requested"])
            shelter["reserved_beds"] -= beds; shelter["occupied_beds"] += beds
            reservation["status"] = "CHECKED_IN"; reservation["updated_at"] = stamp
            if reservation.get("incident_id") in _local_incidents:
                _local_incidents[reservation["incident_id"]].update({"status": "CHECKED_IN", "updated_at": stamp})
    else:
        raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    return {"reservation_id": reservation_id, "status": "CHECKED_IN"}


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="Empty upload")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    return data


def _safe_extension(filename: str, fallback: str) -> str:
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    return suffix if re.fullmatch(r"[a-z0-9]{1,8}", suffix or "") else fallback


@app.post("/api/uploads/photo")
async def upload_photo(file: UploadFile = File(...)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Please upload an image")
    data = await _read_upload(file)
    ext = _safe_extension(file.filename or "", "jpg")
    key = f"evidence/{datetime.now(timezone.utc).strftime('%Y/%m/%d')}/{uuid.uuid4().hex}.{ext}"
    if AWS_STORAGE_ENABLED:
        try:
            _s3.put_object(Bucket=S3_BUCKET, Key=key, Body=data, ContentType=file.content_type or "image/jpeg", ServerSideEncryption="AES256")
            return {"key": key, "storage": "s3", "message": "Photo uploaded to private S3 storage"}
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not upload photo to S3: {exc}")
    if DEMO_MODE:
        local_name = f"{uuid.uuid4().hex}.{ext}"
        (LOCAL_UPLOAD_DIR / local_name).write_bytes(data)
        return {"key": f"local-uploads/{local_name}", "storage": "local-demo", "message": "Photo saved locally for this demo"}
    raise HTTPException(status_code=503, detail="S3 bucket is not configured")


@app.post("/api/transcriptions")
async def create_transcription(
    file: UploadFile = File(...),
    language_code: str = Form("auto"),  # default to auto-detect
):
    if not GROQ_API_KEY or Groq is None:
        raise HTTPException(status_code=503, detail="Groq Whisper is not configured. Install groq and set GROQ_API_KEY.")

    audio_bytes = await file.read()
    max_bytes = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024
    if len(audio_bytes) > max_bytes:
        raise HTTPException(status_code=400, detail="Audio file exceeds upload size limit.")

    filename = file.filename or "audio.webm"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed_formats = {"mp3", "mp4", "mpeg", "mpga", "m4a", "wav", "webm", "ogg", "flac"}
    if ext not in allowed_formats:
        raise HTTPException(status_code=400, detail=f"Unsupported audio format: .{ext}")

    # Only pass `language` when the caller explicitly specifies one (not "auto" or blank)
    clean_lang = (language_code or "").strip().lower()
    kwargs = {}
    if clean_lang and clean_lang != "auto":
        kwargs["language"] = clean_lang.split("-")[0]  # "hi-IN" -> "hi"

    try:
        client = Groq(api_key=GROQ_API_KEY)
        buffer = io.BytesIO(audio_bytes)
        buffer.name = filename

        transcription = client.audio.transcriptions.create(
            file=buffer,
            model=GROQ_TRANSCRIBE_MODEL,
            response_format="verbose_json",
            **kwargs,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Groq transcription failed: {exc}")

    detected_language = getattr(transcription, "language", None) or clean_lang or "unknown"
    job_id = f"groq-{uuid.uuid4().hex[:16]}"
    result = {
        "job_id": job_id,
        "status": "COMPLETED",
        "language_code": detected_language,
        "transcript": transcription.text,
        "duration_seconds": getattr(transcription, "duration", None),
        "provider": "groq-whisper",
    }
    TRANSCRIPTION_JOBS[job_id] = result
    return result

@app.get("/api/transcriptions/{job_id}")
def get_transcription(job_id: str):
    job = TRANSCRIPTION_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Transcription job not found.")
    return job


@app.get("/api/uploads/presign")
def presign_upload(key: str = Query(..., min_length=1)):
    # S3 objects remain private. Return a short-lived URL only to the calling application.
    if AWS_STORAGE_ENABLED:
        try:
            url = _s3.generate_presigned_url("get_object", Params={"Bucket": S3_BUCKET, "Key": key}, ExpiresIn=300)
            return {"url": url, "expires_in": 300}
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not create private image URL: {exc}")
    if DEMO_MODE and key.startswith("local-uploads/"):
        return {"url": f"/{key}", "expires_in": None}
    raise HTTPException(status_code=404, detail="Upload not found")
