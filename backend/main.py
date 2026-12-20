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
from typing import Optional, Any, Literal
from decimal import Decimal
import base64
import boto3
import jwt
import asyncio
import difflib
import time
from urllib.parse import urlencode
from urllib.request import Request as URLRequest, urlopen
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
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
    from strands.models.openai import OpenAIModel
    STRANDS_AVAILABLE = True
except ImportError:  # Keep the API usable in local demo mode before Strands is installed.
    Agent = None
    OpenAIModel = None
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
USERS_TABLE_NAME = os.getenv("DYNAMODB_USERS_TABLE", "").strip()
AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "false").lower() in {"1", "true", "yes"}
COGNITO_REGION = os.getenv("COGNITO_REGION", AWS_REGION).strip()
COGNITO_USER_POOL_ID = os.getenv("COGNITO_USER_POOL_ID", "").strip()
COGNITO_APP_CLIENT_ID = os.getenv("COGNITO_APP_CLIENT_ID", "").strip()
COGNITO_ISSUER = (f"https://cognito-idp.{COGNITO_REGION}.amazonaws.com/{COGNITO_USER_POOL_ID}" if COGNITO_USER_POOL_ID else "")
DEMO_MODE = os.getenv("DEMO_MODE", "true").lower() in {"1", "true", "yes"}
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_TRANSCRIBE_MODEL = os.getenv("GROQ_TRANSCRIBE_MODEL", "whisper-large-v3-turbo")
# All LLM calls use Groq. Strands uses its OpenAI-compatible provider pointed at Groq.
GROQ_LLM_MODEL = os.getenv("GROQ_LLM_MODEL", "openai/gpt-oss-120b").strip()
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()
AGENTIC_ENABLED = os.getenv("AGENTIC_ENABLED", "true").lower() in {"1", "true", "yes"}
REQUIRE_AGENTIC_AI = os.getenv("REQUIRE_AGENTIC_AI", "false").lower() in {"1", "true", "yes"}

# OpenWeather is called only by the backend; its API key is never exposed to the browser.
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "").strip()
OPENWEATHER_CACHE_SECONDS = int(os.getenv("OPENWEATHER_CACHE_SECONDS", "600"))

# Public Nominatim has strict shared-application rate limits. Configure a clear User-Agent,
# cache responses, and keep this provider switchable through environment variables.
NOMINATIM_ENABLED = os.getenv("NOMINATIM_ENABLED", "true").lower() in {"1", "true", "yes"}
NOMINATIM_BASE_URL = os.getenv("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org").rstrip("/")
NOMINATIM_USER_AGENT = os.getenv("NOMINATIM_USER_AGENT", "AshrayAI/1.0 (contact: configure-NOMINATIM_CONTACT_EMAIL)").strip()
NOMINATIM_CONTACT_EMAIL = os.getenv("NOMINATIM_CONTACT_EMAIL", "").strip()
NOMINATIM_CACHE_SECONDS = int(os.getenv("NOMINATIM_CACHE_SECONDS", "86400"))
NOMINATIM_MIN_INTERVAL_SECONDS = max(1.0, float(os.getenv("NOMINATIM_MIN_INTERVAL_SECONDS", "1.05")))
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("ashrayai")
TRANSCRIPTION_JOBS: dict[str, dict] = {}

app = FastAPI(title="AshrayAI API", version="0.3.0", description="Shelter discovery, citizen requests and bed reservations")

allowed_origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.mount("/local-uploads", StaticFiles(directory=str(LOCAL_UPLOAD_DIR)), name="local-uploads")

# Lazy AWS clients. boto3 uses the standard credential chain (environment, shared profile,
# container credentials or an attached IAM role); AWS secrets never belong in the browser.
_session = boto3.Session(region_name=AWS_REGION)
_ddb = _session.resource("dynamodb")
_ddb_client = _session.client("dynamodb")
_s3 = _session.client("s3")
_serializer = TypeSerializer()

AWS_DDB_ENABLED = bool(os.getenv("DYNAMODB_SHELTERS_TABLE") and os.getenv("DYNAMODB_INCIDENTS_TABLE") and os.getenv("DYNAMODB_RESERVATIONS_TABLE"))
AWS_STORAGE_ENABLED = bool(S3_BUCKET)
AWS_USERS_ENABLED = bool(USERS_TABLE_NAME)

_bearer = HTTPBearer(auto_error=False)
_JWKS_CACHE: dict[str, Any] = {"keys": [], "expires_at": 0.0}
_JWKS_LOCK = threading.Lock()

_local_lock = threading.RLock()
_local_incidents: dict[str, dict] = {}
_local_reservations: dict[str, dict] = {}
_local_users: dict[str, dict] = {}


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


def _users_table():
    if not USERS_TABLE_NAME:
        raise HTTPException(status_code=503, detail="DYNAMODB_USERS_TABLE is not configured")
    return _ddb.Table(USERS_TABLE_NAME)



def _cognito_jwks() -> list[dict]:
    if not COGNITO_ISSUER:
        raise HTTPException(status_code=503, detail="Cognito is not configured on the backend")
    now = time.time()
    with _JWKS_LOCK:
        if _JWKS_CACHE["keys"] and now < _JWKS_CACHE["expires_at"]:
            return _JWKS_CACHE["keys"]
        url = f"{COGNITO_ISSUER}/.well-known/jwks.json"
        try:
            req = URLRequest(url, headers={"User-Agent": "AshrayAI/1.0"}, method="GET")
            with urlopen(req, timeout=8) as response:
                payload = json.loads(response.read().decode("utf-8"))
            keys = payload.get("keys", [])
            if not keys:
                raise ValueError("Cognito JWKS response contained no signing keys")
            _JWKS_CACHE["keys"] = keys
            _JWKS_CACHE["expires_at"] = now + 3600
            return keys
        except Exception as exc:
            logger.exception("Could not retrieve Cognito signing keys")
            raise HTTPException(status_code=503, detail="Could not verify Cognito signing keys") from exc


def _principal_from_cognito_token(token: str) -> dict:
    if not COGNITO_USER_POOL_ID or not COGNITO_APP_CLIENT_ID or not COGNITO_ISSUER:
        raise HTTPException(status_code=503, detail="Set COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID")
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256":
            raise ValueError("Unexpected JWT signing algorithm")
        jwk = next((key for key in _cognito_jwks() if key.get("kid") == header.get("kid")), None)
        if not jwk:
            # Force one refresh in case Cognito rotated signing keys.
            with _JWKS_LOCK:
                _JWKS_CACHE["expires_at"] = 0
            jwk = next((key for key in _cognito_jwks() if key.get("kid") == header.get("kid")), None)
        if not jwk:
            raise ValueError("Unknown Cognito signing key")
        public_key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(jwk))
        claims = jwt.decode(
            token, public_key, algorithms=["RS256"], issuer=COGNITO_ISSUER,
            options={"verify_aud": False}, leeway=30,
        )
        token_use = claims.get("token_use")
        if token_use == "id":
            if claims.get("aud") != COGNITO_APP_CLIENT_ID:
                raise ValueError("ID token audience does not match this app client")
        elif token_use == "access":
            if claims.get("client_id") != COGNITO_APP_CLIENT_ID:
                raise ValueError("Access token client_id does not match this app client")
        else:
            raise ValueError("Unsupported Cognito token_use")
        subject = claims.get("sub")
        if not subject:
            raise ValueError("Cognito token does not contain a subject")
        groups = claims.get("cognito:groups") or []
        groups_lower = {str(group).lower() for group in groups}
        role = "admin" if groups_lower.intersection({"admin", "admins", "ashray-admins"}) else (
            "volunteer" if groups_lower.intersection({"volunteer", "volunteers", "ashray-volunteers"}) else "citizen"
        )
        return {
            "user_id": str(subject),
            "username": str(claims.get("username") or claims.get("cognito:username") or ""),
            "name": str(claims.get("name") or claims.get("preferred_username") or claims.get("email") or "AshrayAI User"),
            "email": str(claims.get("email") or ""),
            "role": role,
            "groups": [str(group) for group in groups],
            "token_use": token_use,
            "claims": claims,
            "is_demo": False,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.info("Cognito token validation failed: %s", str(exc)[:180])
        raise HTTPException(status_code=401, detail="Your sign-in session is invalid or has expired") from exc


def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    if credentials and credentials.credentials:
        return _principal_from_cognito_token(credentials.credentials)
    if AUTH_REQUIRED:
        raise HTTPException(status_code=401, detail="Sign in is required", headers={"WWW-Authenticate": "Bearer"})
    if DEMO_MODE:
        demo_user_id = (request.headers.get("x-demo-user-id") or "").strip()
        demo_role = (request.headers.get("x-demo-role") or "").strip().lower()
        if demo_user_id and demo_role in {"citizen", "volunteer", "admin"}:
            return {
                "user_id": demo_user_id[:120], "name": request.headers.get("x-demo-user-name", "Demo User")[:120],
                "email": "", "role": demo_role, "groups": [demo_role], "is_demo": True,
            }
    raise HTTPException(status_code=401, detail="Sign in to continue")


def require_admin(principal: dict = Depends(get_current_principal)) -> dict:
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required")
    return principal


def _read_user_profile(principal: dict) -> dict:
    user_id = principal["user_id"]
    if AWS_USERS_ENABLED:
        try:
            existing = _users_table().get_item(Key={"user_id": user_id}, ConsistentRead=True).get("Item") or {}
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read user profile: {exc}")
    elif DEMO_MODE:
        with _local_lock:
            existing = dict(_local_users.get(user_id, {}))
    else:
        raise HTTPException(status_code=503, detail="Configure DYNAMODB_USERS_TABLE to persist user profiles")

    stamp = now_iso()
    profile = {
        **existing,
        "user_id": user_id,
        "username": principal.get("username", ""),
        "email": principal.get("email", "") or existing.get("email", ""),
        "display_name": existing.get("display_name") or principal.get("name") or "AshrayAI User",
        "role": principal.get("role", "citizen"),
        "cognito_groups": principal.get("groups", []),
        "created_at": existing.get("created_at") or stamp,
        "last_login_at": stamp,
        "updated_at": stamp,
    }
    try:
        if AWS_USERS_ENABLED:
            _users_table().put_item(Item=_ddb_safe(profile))
        else:
            with _local_lock:
                _local_users[user_id] = profile
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not save user profile: {exc}")
    return profile


def _save_user_profile(principal: dict, updates: dict) -> dict:
    allowed = {"display_name", "phone", "preferred_language", "emergency_contact"}
    clean = {key: value for key, value in updates.items() if key in allowed}
    if "display_name" in clean and not str(clean["display_name"]).strip():
        raise HTTPException(status_code=422, detail="Display name cannot be empty")
    profile = _read_user_profile(principal)
    profile.update(clean)
    profile["updated_at"] = now_iso()
    try:
        if AWS_USERS_ENABLED:
            _users_table().put_item(Item=_ddb_safe(profile))
        else:
            with _local_lock:
                _local_users[principal["user_id"]] = profile
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not update user profile: {exc}")
    return profile


def _get_reservation_record(reservation_id: str) -> dict | None:
    if AWS_DDB_ENABLED:
        try:
            return _reservation_table().get_item(Key={"reservation_id": reservation_id}, ConsistentRead=True).get("Item")
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read reservation: {exc}")
    if DEMO_MODE:
        with _local_lock:
            item = _local_reservations.get(reservation_id)
            return dict(item) if item else None
    return None


def _get_incident_record(incident_id: str) -> dict | None:
    if AWS_DDB_ENABLED:
        try:
            return _incident_table().get_item(Key={"incident_id": incident_id}, ConsistentRead=True).get("Item")
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read incident: {exc}")
    if DEMO_MODE:
        with _local_lock:
            item = _local_incidents.get(incident_id)
            return dict(item) if item else None
    return None


def _all_user_profiles() -> dict[str, dict]:
    if AWS_USERS_ENABLED:
        try:
            return {str(item.get("user_id")): item for item in _scan_all(USERS_TABLE_NAME)}
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read user profiles: {exc}")
    with _local_lock:
        return {key: dict(value) for key, value in _local_users.items()}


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


# ----------------------------- Strands / Groq workflow -----------------------------

def _agent_model():
    """Strands model adapter that sends tool calls and reasoning to Groq."""
    if not STRANDS_AVAILABLE or OpenAIModel is None:
        raise RuntimeError("strands-agents[openai] is not installed")
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not configured")
    return OpenAIModel(
        client_args={"api_key": GROQ_API_KEY, "base_url": "https://api.groq.com/openai/v1"},
        model_id=GROQ_LLM_MODEL,
        params={"temperature": 0.1, "max_tokens": 1400},
    )

def debug_callback_handler(**kwargs):
    if "current_tool_use" in kwargs and kwargs["current_tool_use"].get("name"):
        print(f"[STRANDS TOOL] {kwargs['current_tool_use']['name']}")
    if "data" in kwargs:
        print(kwargs["data"], end="", flush=True)

def _groq_json(
    prompt: str,
    *,
    image_bytes: bytes | None = None,
    image_format: str = "jpeg",
    model_id: str | None = None,
) -> dict:
    """Call Groq chat completions (text or vision) and parse one JSON object."""
    if not GROQ_API_KEY or Groq is None:
        raise RuntimeError("Groq is not configured. Install groq and set GROQ_API_KEY.")
    client = Groq(api_key=GROQ_API_KEY)
    if image_bytes is not None:
        if image_format not in {"jpeg", "png", "gif", "webp"}:
            image_format = "jpeg"
        b64_img = base64.b64encode(image_bytes).decode("utf-8")
        content: str | list[dict] = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/{image_format};base64,{b64_img}"}},
        ]
        target_model = model_id or GROQ_VISION_MODEL
    else:
        content = prompt
        target_model = model_id or GROQ_LLM_MODEL

    response = client.chat.completions.create(
        model=target_model,
        messages=[{"role": "user", "content": content}],
        temperature=0.1,
        max_tokens=1400,
        # Both configured Groq models support JSON Object Mode. This reduces malformed
        # extraction output and keeps the location_query contract predictable.
        response_format={"type": "json_object"},
    )
    output = response.choices[0].message.content or ""
    match = re.search(r"\{[\s\S]*\}", output)
    if not match:
        raise ValueError("Groq model did not return a JSON object")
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


_NOMINATIM_LOCK = threading.Lock()
_NOMINATIM_CACHE: dict[str, tuple[float, Any]] = {}
_NOMINATIM_LAST_REQUEST = 0.0
_OPENWEATHER_LOCK = threading.Lock()
_OPENWEATHER_CACHE: dict[str, tuple[float, dict]] = {}


def _nominatim_json(endpoint: str, params: dict, cache_key: str):
    """Small cached Nominatim client respecting the public endpoint's 1 req/sec limit."""
    global _NOMINATIM_LAST_REQUEST
    if not NOMINATIM_ENABLED:
        return None
    now = time.time()
    cached = _NOMINATIM_CACHE.get(cache_key)
    if cached and now - cached[0] < NOMINATIM_CACHE_SECONDS:
        return cached[1]
    headers = {"User-Agent": NOMINATIM_USER_AGENT}
    if NOMINATIM_CONTACT_EMAIL:
        params = {**params, "email": NOMINATIM_CONTACT_EMAIL}
    url = f"{NOMINATIM_BASE_URL}/{endpoint}?{urlencode(params)}"
    try:
        with _NOMINATIM_LOCK:
            cached = _NOMINATIM_CACHE.get(cache_key)
            now = time.time()
            if cached and now - cached[0] < NOMINATIM_CACHE_SECONDS:
                return cached[1]
            wait_for = NOMINATIM_MIN_INTERVAL_SECONDS - (now - _NOMINATIM_LAST_REQUEST)
            if wait_for > 0:
                time.sleep(wait_for)
            request = URLRequest(url, headers=headers, method="GET")
            with urlopen(request, timeout=6) as response:
                data = json.loads(response.read().decode("utf-8"))
            _NOMINATIM_LAST_REQUEST = time.time()
            _NOMINATIM_CACHE[cache_key] = (_NOMINATIM_LAST_REQUEST, data)
            # Bound memory in long-running API workers.
            if len(_NOMINATIM_CACHE) > 500:
                oldest = sorted(_NOMINATIM_CACHE, key=lambda key: _NOMINATIM_CACHE[key][0])[:100]
                for key in oldest:
                    _NOMINATIM_CACHE.pop(key, None)
            return data
    except Exception as exc:
        logger.warning("Nominatim %s lookup failed: %s", endpoint, str(exc)[:180])
        return None


def _location_area_from_address(address: dict | None) -> dict:
    address = address or {}
    locality = (
        address.get("neighbourhood") or address.get("suburb") or address.get("city_district")
        or address.get("quarter") or address.get("town") or address.get("village")
        or address.get("city") or address.get("municipality")
    )
    city = address.get("city") or address.get("town") or address.get("village") or address.get("municipality")
    state = address.get("state") or address.get("state_district")
    country = address.get("country")
    # Do not include house number or street-level coordinates in the Whisper prompt.
    names = []
    for value in (address.get("neighbourhood"), address.get("suburb"), address.get("city_district"),
                  address.get("quarter"), locality, city, address.get("county"), state, country):
        if value and value not in names:
            names.append(str(value))
    return {"locality": locality, "city": city, "state": state, "country": country,
            "context": ", ".join(names[:8])}


def _reverse_geocode_area(latitude: float | None, longitude: float | None) -> dict:
    if latitude is None or longitude is None:
        return {}
    try:
        lat, lon = float(latitude), float(longitude)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return {}
    except (TypeError, ValueError):
        return {}
    # 3 decimals intentionally cache at neighbourhood-scale; exact GPS stays out of prompt text.
    key = f"reverse:{lat:.3f}:{lon:.3f}"
    result = _nominatim_json("reverse", {"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 14, "addressdetails": 1}, key)
    if not isinstance(result, dict):
        return {}
    area = _location_area_from_address(result.get("address"))
    area["display_name"] = result.get("display_name", "")
    return area


def _normalise_location_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


_LOCATION_STOPWORDS = {"the", "near", "at", "in", "to", "from", "around", "india", "delhi", "new", "nct", "shelter", "night", "community", "relief", "centre", "center", "hospital", "road", "area"}


def _match_shelter_location(location_query: str, shelters: list[dict]) -> dict | None:
    """Resolve a spoken place against existing shelter names/addresses before network geocoding."""
    raw_tokens = re.findall(r"[a-z0-9]+", (location_query or "").lower())
    query_tokens = [token for token in raw_tokens if token not in _LOCATION_STOPWORDS and len(token) > 2]
    if not query_tokens:
        return None
    # Broad institution names (e.g. "AIIMS") can refer to different places. A
    # one-token institution query must geocode instead of snapping to a shelter
    # whose name happens to contain that word.
    ambiguous_single_tokens = {"aiims", "hospital", "medical", "shelter", "centre", "center"}
    if len(query_tokens) == 1 and query_tokens[0] in ambiguous_single_tokens:
        return None
    best = None
    best_score = 0.0
    for shelter in shelters:
        searchable = f"{shelter.get('name', '')} {shelter.get('address', '')}".lower()
        shelter_tokens = [token for token in re.findall(r"[a-z0-9]+", searchable) if token not in _LOCATION_STOPWORDS and len(token) > 2]
        if not shelter_tokens:
            continue
        matched = 0
        for query_token in query_tokens:
            if query_token in shelter_tokens:
                matched += 1
                continue
            # Tolerate small Whisper spelling errors but require most meaningful query words to match.
            close = difflib.get_close_matches(query_token, shelter_tokens, n=1, cutoff=0.82)
            if close:
                matched += 1
        score = matched / len(query_tokens)
        phrase_score = difflib.SequenceMatcher(None, " ".join(query_tokens), " ".join(shelter_tokens)).ratio()
        score = max(score, phrase_score)
        if score > best_score:
            best, best_score = shelter, score
    # High threshold avoids treating e.g. "AIIMS Najafgarh" as the unrelated AIIMS shelter in Ansari Nagar.
    return dict(best) if best and best_score >= 0.80 else None


def _geocode_location_query(location_query: str, user_area: dict | None = None) -> dict | None:
    query = (location_query or "").strip()
    if not query:
        return None

    # Search exactly what the LLM normalized first, so the user's current city does not
    # accidentally override an explicitly spoken location in another city.
    variants = [query]
    context = (user_area or {}).get("context", "")
    if context:
        context_parts = [part.strip() for part in context.split(",") if part.strip()]
        broad_context = ", ".join(context_parts[-3:])
        if broad_context and broad_context.lower() not in query.lower():
            variants.append(f"{query}, {broad_context}")

    for full_query in variants:
        key = "search:" + re.sub(r"\s+", " ", full_query.lower())
        result = _nominatim_json("search", {"q": full_query, "format": "jsonv2", "limit": 1, "addressdetails": 1}, key)
        if not isinstance(result, list) or not result:
            continue
        try:
            item = result[0]
            return {"latitude": float(item["lat"]), "longitude": float(item["lon"]),
                    "label": item.get("display_name", query), "source": "nominatim"}
        except (KeyError, TypeError, ValueError):
            continue
    return None


def _resolve_search_origin(location_query: str, user_lat: float | None, user_lon: float | None) -> dict:
    query = (location_query or "").strip()
    if query:
        shelters = _get_shelters()
        matched = _match_shelter_location(query, shelters)
        if matched and matched.get("latitude") is not None and matched.get("longitude") is not None:
            return {"latitude": float(matched["latitude"]), "longitude": float(matched["longitude"]),
                    "label": matched.get("name") or matched.get("address") or query,
                    "source": "shelter_database_match", "matched_shelter_id": matched.get("shelter_id")}
        user_area = _reverse_geocode_area(user_lat, user_lon)
        geocoded = _geocode_location_query(query, user_area)
        if geocoded:
            geocoded["source"] = "nominatim"
            return geocoded
    return {"latitude": user_lat, "longitude": user_lon,
            "label": "device_location" if user_lat is not None and user_lon is not None else "location_unavailable",
            "source": "device_gps" if user_lat is not None and user_lon is not None else "none"}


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
        "sanitation": {}, "reservation": None, "events": [], "location_resolution": None,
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
    # For text-only submissions, derive coarse locality context from the user's device GPS too.
    state["gps_area_context"] = incident.get("location_context") or _reverse_geocode_area(
        incident.get("latitude"), incident.get("longitude")
    ).get("context", "")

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
        return _groq_json(
            "Extract winter shelter assistance needs from this citizen message. Return ONLY one JSON object with keys: "
            "summary (string), urgent (boolean), accessibility_need (boolean), medical_need (boolean), "
            "group_type (individual|family|women|elderly), group_size (integer 1..30), "
            "requested_facilities (array of strings), location_query (string). "
            "LOCATION NORMALIZATION IS IMPORTANT: extract the place, landmark, neighbourhood or locality the speaker "
            "mentions as the place they are currently at or referring to. Correct likely phonetic/spelling errors in "
            "place names using the user's GPS area context provided below. For example, a noisy transcription like "
            "'AIIMS Najavgad' may mean 'AIIMS, Najafgarh, Delhi' only when that reading is contextually supported. "
            "Return a normalized, geocodable query including locality/city/state when known. Preserve specific locality "
            "names after institution/landmark names; do not collapse 'AIIMS Najafgarh' into generic 'AIIMS, New Delhi' "
            "because that can point to a different part of the city. If the locality is ambiguous, retain the best "
            "supported phonetic form or return an empty string rather than guessing. If no location is spoken, return "
            "an empty string. Never invent a location or silently replace an ambiguous place. "
            "Do not infer identity, age, gender or medical diagnosis from appearance. Form values for group size/type "
            "and medical need are authoritative.\n"
            f"User GPS area context: {state.get('gps_area_context') or incident.get('location_label') or 'not available'}\n"
            f"Citizen message: {source_text[:8000]}"
        )

    def _extract_photo(key: str) -> dict:
        image_bytes, image_format = _load_photo_bytes(key)
        return _groq_json(
            "Review this citizen-submitted photo only for visible environmental or shelter conditions relevant "
            "to emergency accommodation. Return ONLY JSON with keys: summary (string), visible_conditions "
            "(array), possible_resource_needs (array), confidence (low|medium|high). Do not identify people, "
            "infer personal attributes, diagnose illness, or claim facts that are not visibly evident. Treat this "
            "as supplementary evidence; never override the citizen's explicit group or medical fields.",
            image_bytes=image_bytes, image_format=image_format, model_id=GROQ_VISION_MODEL,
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
            "location_query": str(parsed.get("location_query") or "").strip()[:300],
            "extraction_source": source,
        }
        state["needs"] = needs
        state["events"].append({"step": "triage", "status": "completed", "summary": "Structured shelter needs extracted"})
        return needs

    def _do_find(latitude: float | None = None, longitude: float | None = None) -> dict:
        needs = state.get("needs") or _fallback_needs(_source_text(), {**incident, **user_fields})
        resolved_latitude = latitude if latitude is not None else incident.get("latitude")
        resolved_longitude = longitude if longitude is not None else incident.get("longitude")
        if state.get("location_resolution") is None:
            state["location_resolution"] = _resolve_search_origin(
                needs.get("location_query", ""), resolved_latitude, resolved_longitude
            )
            state["events"].append({
                "step": "location_resolution", "status": "completed",
                "source": state["location_resolution"].get("source"),
                "location_query": needs.get("location_query", ""),
            })
        origin = state["location_resolution"]
        search_lat = origin.get("latitude")
        search_lon = origin.get("longitude")
        candidates = _find_shelters_for_needs(needs, search_lat, search_lon)
        state["candidates"] = candidates
        state["events"].append({"step": "shelter_search", "status": "completed", "candidate_count": len(candidates)})
        return {"location_resolution": origin, "candidates": [{"shelter_id": c["shelter_id"], "name": c.get("name"), "distance_km": c.get("distance_km"), "available_beds": c.get("available_beds"), "family_accommodation": c.get("family_accommodation"), "women_safe": c.get("women_safe"), "toilet_working": c.get("toilet_working")} for c in candidates[:6]], "count": len(candidates)}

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

    if REQUIRE_AGENTIC_AI and (not AGENTIC_ENABLED or not STRANDS_AVAILABLE or not GROQ_API_KEY):
        raise HTTPException(status_code=503, detail="REQUIRE_AGENTIC_AI=true but Strands is unavailable or GROQ_API_KEY is missing")

    if AGENTIC_ENABLED and STRANDS_AVAILABLE:
        try:
            @strands_tool
            def extract_needs_from_text() -> dict:
                """Extract structured needs from the exact citizen transcript or written notes submitted with this incident."""
                return _record_needs(_extract_text(_source_text()), "groq_text")

            @strands_tool
            def extract_needs_from_photo() -> dict:
                """Use Groq multimodal vision on this incident's attached photo for supplementary visible context."""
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
                model=_agent_model(), tools=triage_tools,
                system_prompt=("You are AshrayAI's Intake/Triage Agent. Call extract_needs_from_text to parse the exact "
                               "citizen transcript or notes captured by the server, and extract_needs_from_photo when a photo "
                               "is attached. If a Groq transcription job ID is supplied, call transcribe_voice_note to retrieve "
                               "that incident's existing Groq Whisper transcript. Tool inputs are bound to this incident. "
                               "Do not invent facts. The form's group size, group type and medical flag are authoritative. Return a "
                               "short operational summary after calling the tools."),
                callback_handler=debug_callback_handler,
            )
            triage_prompt = f"Citizen transcript: {transcript}\nGroq job ID: {incident.get('transcription_job_id') or 'none'}\nPhoto key: {photo_key or 'none'}\nForm fields: {json.dumps(user_fields)}"
            triage_agent(triage_prompt)
            if not state.get("needs"):
                _record_needs(_extract_text(_source_text()), "groq_text_fallback")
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
                model=_agent_model(), tools=[find_compatible_shelter, check_sanitation_status, reserve_beds_atomic],
                system_prompt=("You are AshrayAI's Shelter Matching/Allocation Agent. You MUST call find_compatible_shelter "
                               "first, then check_sanitation_status on the best candidate before calling reserve_beds_atomic. "
                               "Only reserve a candidate returned by the search. Prefer shortest distance; use medical proximity "
                               "only as a ranking signal. Do not claim a reservation unless the reservation tool returns success. "
                               "If no candidate is suitable, explain that no verified match is available."),
                callback_handler=debug_callback_handler,
            )
            allocation_agent(
                "Find and reserve a suitable shelter for this incident. "
                f"Needs: {json.dumps(state['needs'], ensure_ascii=False)}. "
                f"User location: latitude={incident.get('latitude')}, longitude={incident.get('longitude')}. "
                f"Requested beds: {user_fields['group_size']}. Group type: {user_fields['group_type']}."
            )
            state["agent_mode"] = "strands_groq" if state.get("reservation") else "strands_groq_no_match"
        except Exception as exc:
            logger.exception("Strands workflow failed; applying deterministic safe fallback")
            state["events"].append({"step": "agent_fallback", "status": "fallback", "message": str(exc)[:250]})
            state["agent_mode"] = "hybrid_fallback"
            if REQUIRE_AGENTIC_AI:
                raise HTTPException(status_code=503, detail="Required Strands/Groq workflow failed; incident is saved for operator review")

    # Predictable safe fallback for local demos or if a model/tool call fails.
    if not state.get("needs"):
        try:
            parsed = _extract_text(transcript) if AGENTIC_ENABLED and GROQ_API_KEY else _fallback_needs(transcript, {**incident, **user_fields})
        except Exception:
            parsed = _fallback_needs(transcript, {**incident, **user_fields})
        _record_needs(parsed, "fallback")
    if not state.get("candidates"):
        _do_find(incident.get("latitude"), incident.get("longitude"))
    if not state.get("reservation"):
        for candidate in state.get("candidates", []):
            if state["agent_mode"] == "strands_groq_no_match":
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
            "resolved_location": state.get("location_resolution"),
            "agent_mode": state["agent_mode"], "agent_workflow": state["events"], "updated_at": now_iso(),
        })
        return {"status": final_status, "needs": state["needs"], "reservation": reservation,
                "matched_shelter": {"shelter_id": reservation["shelter_id"], "name": reservation.get("shelter_name"), "distance_km": match.get("distance_km")},
                "location_resolution": state.get("location_resolution"),
                "agent_mode": state["agent_mode"], "workflow": state["events"]}

    _update_incident_workflow(incident["incident_id"], {
        "status": "UNDER_REVIEW", "needs": state["needs"], "photo_context": state.get("photo_context"),
        "resolved_location": state.get("location_resolution"),
        "agent_mode": state["agent_mode"], "agent_workflow": state["events"],
        "allocation_message": "No verified compatible shelter with sufficient available beds was found.", "updated_at": now_iso(),
    })
    return {"status": "UNDER_REVIEW", "needs": state["needs"], "reservation": None,
            "matched_shelter": None, "message": "Your request is saved. The response team needs to review shelter availability.",
            "location_resolution": state.get("location_resolution"),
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

# --------------------------- End Strands / Groq workflow ---------------------------


class IncidentCreate(BaseModel):
    user_id: str = Field(default="", max_length=120)  # overwritten by the authenticated principal
    user_name: str = Field(default="", max_length=120)  # overwritten by the authenticated principal
    transcript: str = Field(default="", max_length=10000)
    language_code: str = Field(default="auto", max_length=20)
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
    user_id: str = Field(default="", max_length=120)  # overwritten by principal
    user_name: str = Field(default="", max_length=120)
    beds_requested: int = Field(ge=1, le=30)
    group_type: str = Field(default="individual", max_length=40)
    notes: str = Field(default="", max_length=2000)


class ProfileUpdate(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    preferred_language: Optional[str] = Field(default=None, max_length=12)
    emergency_contact: Optional[str] = Field(default=None, max_length=120)


class ArrivalReport(BaseModel):
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)


class AdminIncidentStatusUpdate(BaseModel):
    status: Literal["UNDER_REVIEW", "RESCUE_ASSIGNED", "ARRIVED", "COMPLETED"]


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "ashrayai-backend",
        "region": AWS_REGION,
        "storage": "aws-s3" if AWS_STORAGE_ENABLED else "local-demo",
        "database": "dynamodb" if AWS_DDB_ENABLED else ("in-memory-demo" if DEMO_MODE else "not-configured"),
        "transcription": "groq-whisper" if GROQ_API_KEY else "not-configured",
        "agentic_ai": "strands-groq" if AGENTIC_ENABLED and STRANDS_AVAILABLE and GROQ_API_KEY else "deterministic-fallback",
        "groq_llm_model": GROQ_LLM_MODEL if AGENTIC_ENABLED and STRANDS_AVAILABLE else None,
        "weather": "openweather" if OPENWEATHER_API_KEY else "not-configured",
        "geocoding": "nominatim" if NOMINATIM_ENABLED else "disabled",
        "authentication": "cognito" if COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID else ("demo" if DEMO_MODE and not AUTH_REQUIRED else "not-configured"),
        "user_profiles": "dynamodb" if AWS_USERS_ENABLED else ("in-memory-demo" if DEMO_MODE else "not-configured"),
    }



@app.get("/api/profile/me")
def get_my_profile(principal: dict = Depends(get_current_principal)):
    profile = _read_user_profile(principal)
    return {key: value for key, value in profile.items() if key not in {"cognito_groups"}} | {"cognito_groups": profile.get("cognito_groups", [])}


@app.patch("/api/profile/me")
def update_my_profile(req: ProfileUpdate, principal: dict = Depends(get_current_principal)):
    profile = _save_user_profile(principal, req.model_dump(exclude_none=True))
    return profile


@app.get("/api/weather")
def current_weather(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)):
    """Return current local conditions from OpenWeather; key remains server-side."""
    if not OPENWEATHER_API_KEY:
        raise HTTPException(status_code=503, detail="OPENWEATHER_API_KEY is not configured")
    cache_key = f"{lat:.2f}:{lon:.2f}"
    with _OPENWEATHER_LOCK:
        cached = _OPENWEATHER_CACHE.get(cache_key)
    now = time.time()
    if cached and now - cached[0] < OPENWEATHER_CACHE_SECONDS:
        return cached[1]
    url = "https://api.openweathermap.org/data/2.5/weather?" + urlencode({
        "lat": lat, "lon": lon, "appid": OPENWEATHER_API_KEY, "units": "metric", "lang": "en",
    })
    try:
        request = URLRequest(url, headers={"User-Agent": "AshrayAI/1.0"}, method="GET")
        with urlopen(request, timeout=8) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        logger.warning("OpenWeather request failed: %s", str(exc)[:180])
        raise HTTPException(status_code=502, detail="Could not retrieve current weather from OpenWeather")
    weather = (raw.get("weather") or [{}])[0]
    main = raw.get("main") or {}
    wind = raw.get("wind") or {}
    payload = {
        "provider": "openweathermap",
        "location": raw.get("name") or "Current location",
        "country": (raw.get("sys") or {}).get("country"),
        "temperature_c": main.get("temp"),
        "feels_like_c": main.get("feels_like"),
        "humidity_percent": main.get("humidity"),
        "wind_speed_mps": wind.get("speed"),
        "description": weather.get("description"),
        "condition": weather.get("main"),
        "icon": weather.get("icon"),
        "observed_at": datetime.fromtimestamp(int(raw.get("dt", time.time())), tz=timezone.utc).isoformat(),
    }
    with _OPENWEATHER_LOCK:
        _OPENWEATHER_CACHE[cache_key] = (now, payload)
    return payload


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
def create_incident(req: IncidentCreate, principal: dict = Depends(get_current_principal)):
    """Persist the citizen request, then run triage and atomic shelter allocation."""
    transcription_job = TRANSCRIPTION_JOBS.get(req.transcription_job_id or "", {})
    submitted_transcript = req.transcript.strip() or str(transcription_job.get("transcript") or "").strip()
    if not (submitted_transcript or req.photo_key or req.notes.strip()):
        raise HTTPException(status_code=422, detail="Add a voice transcript, photo, or written description before submitting")

    incident_id = f"INC-{uuid.uuid4().hex[:10].upper()}"
    stamp = now_iso()
    profile = _read_user_profile(principal)
    request_fields = req.model_dump(exclude={"user_id", "user_name"})
    item = {
        "incident_id": incident_id, **request_fields,
        "user_id": principal["user_id"],
        "user_name": profile.get("display_name") or principal.get("name") or "AshrayAI User",
        "user_email": principal.get("email", ""),
        "transcript": submitted_transcript,
        "language_code": str(transcription_job.get("language_code") or req.language_code or "auto"),
        "detected_language_name": str(transcription_job.get("language_name") or "")[:40],
        "location_context": str(transcription_job.get("location_context") or "")[:300],
        "status": "UNDER_REVIEW",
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
        "location_resolution": allocation.get("location_resolution"),
        "agent_mode": allocation.get("agent_mode"),
        "workflow": allocation.get("workflow", []),
    }


def _assemble_request_items(user_id: str | None = None) -> list[dict]:
    if AWS_DDB_ENABLED:
        try:
            incidents = _scan_all(INCIDENTS_TABLE_NAME)
            reservations = _scan_all(RESERVATIONS_TABLE_NAME)
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not load requests: {exc}")
    elif DEMO_MODE:
        with _local_lock:
            incidents = [dict(value) for value in _local_incidents.values()]
            reservations = [dict(value) for value in _local_reservations.values()]
    else:
        raise HTTPException(status_code=503, detail="DynamoDB is not configured")

    if user_id is not None:
        incidents = [item for item in incidents if item.get("user_id") == user_id]
        reservations = [item for item in reservations if item.get("user_id") == user_id]
    profiles = _all_user_profiles() if AWS_USERS_ENABLED or DEMO_MODE else {}
    shelter_names = {s["shelter_id"]: s["name"] for s in _get_shelters()}
    linked_reservation_ids = {x.get("reservation_id") for x in incidents if x.get("reservation_id")}
    results: list[dict] = []
    for item in incidents:
        profile = profiles.get(str(item.get("user_id") or ""), {})
        results.append({
            "id": item.get("incident_id"), "incident_id": item.get("incident_id"), "type": "incident",
            "status": item.get("status", "SUBMITTED"), "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"), "transcript": item.get("transcript"),
            "group_size": item.get("group_size"), "group_type": item.get("group_type"),
            "medical_need": item.get("medical_need"), "location_label": item.get("location_label"),
            "location_query": (item.get("needs") or {}).get("location_query"),
            "shelter_id": item.get("matched_shelter_id"), "shelter_name": item.get("matched_shelter_name"),
            "reservation_id": item.get("reservation_id"), "beds_requested": item.get("group_size"),
            "agent_mode": item.get("agent_mode"), "allocation_message": item.get("allocation_message"),
            "user_id": item.get("user_id"), "user_name": item.get("user_name") or profile.get("display_name"),
            "user_email": item.get("user_email") or profile.get("email"),
            "notes": item.get("notes", ""),
        })
    for item in reservations:
        if item.get("reservation_id") in linked_reservation_ids:
            continue
        profile = profiles.get(str(item.get("user_id") or ""), {})
        results.append({
            "id": item.get("reservation_id"), "type": "reservation", "status": item.get("status", "RESERVED"),
            "created_at": item.get("created_at"), "updated_at": item.get("updated_at"),
            "shelter_id": item.get("shelter_id"),
            "shelter_name": item.get("shelter_name") or shelter_names.get(item.get("shelter_id")),
            "beds_requested": item.get("beds_requested"), "group_type": item.get("group_type"),
            "reservation_id": item.get("reservation_id"), "user_id": item.get("user_id"),
            "user_name": item.get("user_name") or profile.get("display_name"),
            "user_email": profile.get("email"),
        })
    results.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return results


@app.get("/api/requests")
def list_my_requests(principal: dict = Depends(get_current_principal)):
    # Ignore any user_id query parameter: ownership comes only from the verified token.
    items = _assemble_request_items(principal["user_id"])
    return {"items": items, "count": len(items)}


@app.get("/api/admin/requests")
def list_all_requests(principal: dict = Depends(require_admin)):
    items = _assemble_request_items(None)
    return {"items": items, "count": len(items)}


@app.patch("/api/admin/incidents/{incident_id}/status")
def admin_update_incident_status(incident_id: str, req: AdminIncidentStatusUpdate, principal: dict = Depends(require_admin)):
    incident = _get_incident_record(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Request not found")
    stamp = now_iso()
    _update_incident_workflow(incident_id, {"status": req.status, "updated_at": stamp, "last_updated_by": principal["user_id"]})
    return {"incident_id": incident_id, "status": req.status, "updated_at": stamp}


@app.post("/api/reservations", status_code=201)
def create_reservation(req: ReservationCreate, principal: dict = Depends(get_current_principal)):
    profile = _read_user_profile(principal)
    result = _reserve_beds_atomic(
        shelter_id=req.shelter_id, user_id=principal["user_id"], user_name=profile.get("display_name") or principal.get("name") or "AshrayAI User",
        beds_requested=req.beds_requested, group_type=req.group_type, notes=req.notes,
    )
    return result


@app.delete("/api/reservations/{reservation_id}")
def cancel_reservation(reservation_id: str, principal: dict = Depends(get_current_principal)):
    existing = _get_reservation_record(reservation_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if existing.get("user_id") != principal["user_id"] and principal.get("role") != "admin":
        raise HTTPException(status_code=404, detail="Reservation not found")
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


@app.post("/api/reservations/{reservation_id}/arrive")
def citizen_report_arrival(
    reservation_id: str,
    req: ArrivalReport,
    principal: dict = Depends(get_current_principal),
):
    """Citizen arrival action. Staff confirms physical check-in before beds become occupied."""
    reservation = _get_reservation_record(reservation_id)
    if not reservation or reservation.get("user_id") != principal["user_id"]:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if reservation.get("status") == "ARRIVAL_REPORTED":
        return {"reservation_id": reservation_id, "status": "ARRIVAL_REPORTED", "message": "Your arrival has already been reported. Please ask shelter staff to confirm check-in."}
    if reservation.get("status") != "RESERVED":
        raise HTTPException(status_code=409, detail="This reservation is not awaiting arrival")

    location_verified = False
    shelter = _get_shelter(str(reservation.get("shelter_id") or ""))
    if req.latitude is not None and req.longitude is not None and shelter:
        if shelter.get("latitude") is not None and shelter.get("longitude") is not None:
            distance = _haversine_km(req.latitude, req.longitude, float(shelter["latitude"]), float(shelter["longitude"]))
            if distance > 1.5:
                raise HTTPException(status_code=409, detail=f"You appear to be {distance:.1f} km from the shelter. Check in when you arrive there.")
            location_verified = True
    stamp = now_iso()
    try:
        if AWS_DDB_ENABLED:
            ops = [{"Update": {
                "TableName": RESERVATIONS_TABLE_NAME,
                "Key": {"reservation_id": {"S": reservation_id}},
                "UpdateExpression": "SET #status = :arrived, arrival_reported_at = :now, arrival_location_verified = :verified, updated_at = :now",
                "ConditionExpression": "#status = :reserved",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {":arrived": {"S": "ARRIVAL_REPORTED"}, ":reserved": {"S": "RESERVED"}, ":now": {"S": stamp}, ":verified": {"BOOL": location_verified}},
            }}]
            if reservation.get("incident_id"):
                ops.append({"Update": {
                    "TableName": INCIDENTS_TABLE_NAME,
                    "Key": {"incident_id": {"S": str(reservation["incident_id"])}},
                    "UpdateExpression": "SET #status = :arrived, updated_at = :now",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":arrived": {"S": "ARRIVAL_REPORTED"}, ":now": {"S": stamp}},
                }})
            _ddb_client.transact_write_items(TransactItems=ops)
        elif DEMO_MODE:
            with _local_lock:
                live = _local_reservations.get(reservation_id)
                if not live or live.get("status") != "RESERVED":
                    raise HTTPException(status_code=409, detail="Reservation status changed. Refresh and try again.")
                live.update({"status": "ARRIVAL_REPORTED", "arrival_reported_at": stamp, "arrival_location_verified": location_verified, "updated_at": stamp})
                if live.get("incident_id") in _local_incidents:
                    _local_incidents[live["incident_id"]].update({"status": "ARRIVAL_REPORTED", "updated_at": stamp})
        else:
            raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    except HTTPException:
        raise
    except ClientError as exc:
        raise HTTPException(status_code=409, detail="Could not report arrival. The reservation may have changed.") from exc
    return {
        "reservation_id": reservation_id,
        "status": "ARRIVAL_REPORTED",
        "location_verified": location_verified,
        "message": "Arrival reported. Shelter staff will confirm your physical check-in.",
    }


def _complete_reservation_checkin(reservation_id: str) -> dict:
    stamp = now_iso()
    reservation = _get_reservation_record(reservation_id)
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if reservation.get("status") not in {"RESERVED", "ARRIVAL_REPORTED"}:
        if reservation.get("status") == "CHECKED_IN":
            return {"reservation_id": reservation_id, "status": "CHECKED_IN", "message": "Already checked in"}
        raise HTTPException(status_code=409, detail="Reservation is not awaiting check-in")
    beds = int(reservation["beds_requested"])
    shelter_id = str(reservation["shelter_id"])
    try:
        if AWS_DDB_ENABLED:
            ops = [
                {"Update": {
                    "TableName": SHELTERS_TABLE_NAME,
                    "Key": {"shelter_id": {"S": shelter_id}},
                    "UpdateExpression": "SET reserved_beds = reserved_beds - :beds, occupied_beds = occupied_beds + :beds, updated_at = :now",
                    "ConditionExpression": "reserved_beds >= :beds",
                    "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":now": {"S": stamp}},
                }},
                {"Update": {
                    "TableName": RESERVATIONS_TABLE_NAME,
                    "Key": {"reservation_id": {"S": reservation_id}},
                    "UpdateExpression": "SET #status = :checked, updated_at = :now, checked_in_at = :now",
                    "ConditionExpression": "#status IN (:reserved, :arrived)",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":checked": {"S": "CHECKED_IN"}, ":reserved": {"S": "RESERVED"}, ":arrived": {"S": "ARRIVAL_REPORTED"}, ":now": {"S": stamp}},
                }},
            ]
            if reservation.get("incident_id"):
                ops.append({"Update": {
                    "TableName": INCIDENTS_TABLE_NAME,
                    "Key": {"incident_id": {"S": str(reservation["incident_id"])}},
                    "UpdateExpression": "SET #status = :checked, updated_at = :now",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":checked": {"S": "CHECKED_IN"}, ":now": {"S": stamp}},
                }})
            _ddb_client.transact_write_items(TransactItems=ops)
        elif DEMO_MODE:
            with _local_lock:
                live = _local_reservations.get(reservation_id)
                if not live or live.get("status") not in {"RESERVED", "ARRIVAL_REPORTED"}:
                    raise HTTPException(status_code=409, detail="Reservation status changed. Refresh and try again.")
                shelter = next((item for item in _DEMO_SHELTERS if item["shelter_id"] == shelter_id), None)
                if not shelter or int(shelter.get("reserved_beds", 0)) < beds:
                    raise HTTPException(status_code=409, detail="Reserved bed inventory no longer matches this reservation")
                shelter["reserved_beds"] = int(shelter.get("reserved_beds", 0)) - beds
                shelter["occupied_beds"] = int(shelter.get("occupied_beds", 0)) + beds
                shelter["updated_at"] = stamp
                live.update({"status": "CHECKED_IN", "checked_in_at": stamp, "updated_at": stamp})
                if live.get("incident_id") in _local_incidents:
                    _local_incidents[live["incident_id"]].update({"status": "CHECKED_IN", "updated_at": stamp})
        else:
            raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    except HTTPException:
        raise
    except ClientError as exc:
        raise HTTPException(status_code=409, detail="Could not complete check-in. Refresh the reservation status.") from exc
    return {"reservation_id": reservation_id, "status": "CHECKED_IN", "message": "Shelter check-in confirmed"}


@app.post("/api/admin/reservations/{reservation_id}/check-in")
def admin_confirm_checkin(reservation_id: str, principal: dict = Depends(require_admin)):
    return _complete_reservation_checkin(reservation_id)


# Backwards-compatible route; check-in completion is now restricted to admins/caretakers.
@app.post("/api/reservations/{reservation_id}/check-in")
def check_in_reservation(reservation_id: str, principal: dict = Depends(require_admin)):
    return _complete_reservation_checkin(reservation_id)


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
async def upload_photo(file: UploadFile = File(...), principal: dict = Depends(get_current_principal)):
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
    language_code: str = Form("auto"),
    latitude: Optional[float] = Form(None),
    longitude: Optional[float] = Form(None),
    location_label: str = Form(""),
    principal: dict = Depends(get_current_principal),
):
    """Transcribe in the spoken language; never force Hindi unless the user selects it."""
    if not GROQ_API_KEY or Groq is None:
        raise HTTPException(status_code=503, detail="Groq Whisper is not configured. Install groq and set GROQ_API_KEY.")

    audio_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio recording is empty.")
    if len(audio_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"Audio file exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload limit.")

    filename = file.filename or "audio.webm"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed_formats = {"mp3", "mp4", "mpeg", "mpga", "m4a", "wav", "webm", "ogg", "flac"}
    if ext not in allowed_formats:
        raise HTTPException(status_code=400, detail=f"Unsupported audio format: .{ext}")

    clean_lang = (language_code or "auto").strip().lower()
    kwargs = {}
    if clean_lang and clean_lang != "auto":
        kwargs["language"] = clean_lang.split("-")[0]  # Groq expects ISO-639-1, e.g. en / hi.

    # Build a short, location-aware Whisper prompt from the current device's approximate area.
    # It deliberately contains no hard-coded city names and no street/house-number information.
    area = await asyncio.to_thread(_reverse_geocode_area, latitude, longitude)
    area_context = area.get("context") or ""
    # Accept a textual area label only if a client explicitly supplies one; reject the
    # status strings currently shown by the UI when geolocation is pending or denied.
    label_candidate = (location_label or "").strip()
    generic_location_labels = (
        "getting your location", "location permission denied", "location not supported",
        "location unavailable", "you can still submit", "enter your area in the notes",
    )
    if (not area_context and label_candidate
            and not any(label_candidate.lower().startswith(prefix) for prefix in generic_location_labels)
            and not re.fullmatch(r"-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?", label_candidate)):
        area_context = label_candidate[:300]
    # Supply only dynamically resolved proper names. This avoids an English instruction
    # biasing a user who is speaking Hindi or another supported language.
    whisper_prompt = area_context[:900] if area_context else ""

    try:
        client = Groq(api_key=GROQ_API_KEY)
        call_kwargs = {
            "file": (filename, audio_bytes),
            "model": GROQ_TRANSCRIBE_MODEL,
            "response_format": "verbose_json",
            **kwargs,
        }
        # Groq recommends that prompts match the speech language. With automatic language
        # detection, we pass only local proper names, not a language-specific instruction.
        if whisper_prompt:
            call_kwargs["prompt"] = whisper_prompt[:900]
        transcription = client.audio.transcriptions.create(**call_kwargs)
    except Exception as exc:
        logger.exception("Groq transcription failed")
        raise HTTPException(status_code=502, detail=f"Groq transcription failed: {exc}")

    raw_language = str(getattr(transcription, "language", None) or "").lower().strip()
    language_map = {
        "english": "en", "hindi": "hi", "bengali": "bn", "tamil": "ta", "telugu": "te",
        "marathi": "mr", "gujarati": "gu", "kannada": "kn", "malayalam": "ml", "punjabi": "pa",
        "urdu": "ur", "spanish": "es", "french": "fr", "arabic": "ar",
    }
    detected_language = language_map.get(raw_language, raw_language or (kwargs.get("language") or "unknown"))
    job_id = f"groq-{uuid.uuid4().hex[:16]}"
    result = {
        "job_id": job_id,
        "status": "COMPLETED",
        "language_code": detected_language,
        "language_name": raw_language or detected_language,
        "transcript": transcription.text,
        "duration_seconds": getattr(transcription, "duration", None),
        "provider": "groq-whisper",
        "location_context": area_context[:300],
        "location_context_used": bool(area_context),
        "user_id": principal["user_id"],
    }
    TRANSCRIPTION_JOBS[job_id] = result
    return result

@app.get("/api/transcriptions/{job_id}")
def get_transcription(job_id: str, principal: dict = Depends(get_current_principal)):
    job = TRANSCRIPTION_JOBS.get(job_id)
    if not job or job.get("user_id") != principal["user_id"]:
        raise HTTPException(status_code=404, detail="Transcription job not found.")
    return {key: value for key, value in job.items() if key != "user_id"}


@app.get("/api/uploads/presign")
def presign_upload(key: str = Query(..., min_length=1), principal: dict = Depends(get_current_principal)):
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
