from __future__ import annotations

import json
import os
import re
import csv
import hashlib
import uuid
import threading
import math
import logging
from datetime import datetime, timezone, timedelta, date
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
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile, Depends, Request, BackgroundTasks
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response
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
except ImportError:  # Keep the API usable in local preview mode before Strands is installed.
    Agent = None
    OpenAIModel = None
    strands_tool = None
    STRANDS_AVAILABLE = False

load_dotenv()

APP_DIR = Path(__file__).resolve().parent
DEMO_WEATHER_OVERRIDE_PATH = Path(os.getenv("DEMO_WEATHER_OVERRIDE_PATH", str(APP_DIR / "demo_weather_override.json")))

def _read_demo_weather_override() -> dict | None:
    """Read a local demo override; no DynamoDB writes and no external provider calls."""
    try:
        if not DEMO_WEATHER_OVERRIDE_PATH.is_file():
            return None
        with DEMO_WEATHER_OVERRIDE_PATH.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) and payload.get("enabled") else None
    except (OSError, json.JSONDecodeError, TypeError):
        logger.warning("Ignoring invalid demo weather override file")
        return None

LOCAL_UPLOAD_DIR = Path(os.getenv("LOCAL_UPLOAD_DIR", str(APP_DIR / "uploads")))
LOCAL_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
S3_BUCKET = os.getenv("S3_BUCKET", "").strip()
SHELTERS_TABLE_NAME = os.getenv("DYNAMODB_SHELTERS_TABLE", "AshrayShelters")
INCIDENTS_TABLE_NAME = os.getenv("DYNAMODB_INCIDENTS_TABLE", "AshrayIncidents")
RESERVATIONS_TABLE_NAME = os.getenv("DYNAMODB_RESERVATIONS_TABLE", "AshrayReservations")
STAYS_TABLE_NAME = os.getenv("DYNAMODB_STAYS_TABLE", "AshrayStays").strip() or "AshrayStays"
AMENITY_ISSUES_TABLE_NAME = os.getenv("DYNAMODB_AMENITY_ISSUES_TABLE", "AshrayAmenityIssues").strip() or "AshrayAmenityIssues"
AUDIT_TABLE_NAME = os.getenv("DYNAMODB_AUDIT_TABLE", "AshrayAuditLogs").strip() or "AshrayAuditLogs"
MARKETPLACE_TABLE_NAME = os.getenv("DYNAMODB_MARKETPLACE_TABLE", "AshrayMarketplaceRequests").strip() or "AshrayMarketplaceRequests"
AMENITY_STALE_HOURS = max(1, int(os.getenv("AMENITY_STALE_HOURS", "18")))
RESERVATION_HOLD_TTL_MINUTES = max(5, int(os.getenv("RESERVATION_HOLD_TTL_MINUTES", "20")))
HOLD_SWEEP_INTERVAL_SECONDS = max(15, int(os.getenv("HOLD_SWEEP_INTERVAL_SECONDS", "60")))
OVERFLOW_SOS_COOLDOWN_MINUTES = max(1, int(os.getenv("OVERFLOW_SOS_COOLDOWN_MINUTES", "15")))
USERS_TABLE_NAME = os.getenv("DYNAMODB_USERS_TABLE", "").strip()
AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "false").lower() in {"1", "true", "yes"}
COGNITO_REGION = os.getenv("COGNITO_REGION", AWS_REGION).strip()
COGNITO_USER_POOL_ID = os.getenv("COGNITO_USER_POOL_ID", "").strip()
COGNITO_APP_CLIENT_ID = os.getenv("COGNITO_APP_CLIENT_ID", "").strip()
COGNITO_CITIZEN_GROUP_NAME = os.getenv("COGNITO_CITIZEN_GROUP_NAME", "Citizens").strip() or "Citizens"
COGNITO_AUTO_ASSIGN_CITIZEN_GROUP = os.getenv("COGNITO_AUTO_ASSIGN_CITIZEN_GROUP", "true").lower() in {"1", "true", "yes"}
COGNITO_ISSUER = (f"https://cognito-idp.{COGNITO_REGION}.amazonaws.com/{COGNITO_USER_POOL_ID}" if COGNITO_USER_POOL_ID else "")
LOCAL_PREVIEW_MODE = os.getenv("LOCAL_PREVIEW_MODE", "false").lower() in {"1", "true", "yes"}
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_TRANSCRIBE_MODEL = os.getenv("GROQ_TRANSCRIBE_MODEL", "whisper-large-v3-turbo")
# All LLM calls use Groq. Strands uses its OpenAI-compatible provider pointed at Groq.
GROQ_LLM_MODEL = os.getenv("GROQ_LLM_MODEL", "openai/gpt-oss-120b").strip()
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()
AGENTIC_ENABLED = os.getenv("AGENTIC_ENABLED", "true").lower() in {"1", "true", "yes"}
REQUIRE_AGENTIC_AI = os.getenv("REQUIRE_AGENTIC_AI", "false").lower() in {"1", "true", "yes"}
GROQ_MAX_CANDIDATES_TO_AGENT = max(1, min(8, int(os.getenv("GROQ_MAX_CANDIDATES_TO_AGENT", "4"))))
GROQ_AGENT_MAX_OUTPUT_TOKENS = max(256, min(1200, int(os.getenv("GROQ_AGENT_MAX_OUTPUT_TOKENS", "700"))))

# OpenWeather is called only by the backend; its API key is never exposed to the browser.
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "").strip()
OPENWEATHER_CACHE_SECONDS = int(os.getenv("OPENWEATHER_CACHE_SECONDS", "600"))

# One explicit demo-only coordinate is shared by intake, volunteer actions,
# arrival verification and weather lookups. Disable the flag for real operations.
DEMO_FIXED_GPS_ENABLED = os.getenv("DEMO_FIXED_GPS_ENABLED", "false").lower() in {"1", "true", "yes"}
DEMO_FIXED_GPS_LABEL = os.getenv("DEMO_FIXED_GPS_LABEL", "AIIMS Aurobindo Marg, New Delhi (demo location)").strip()
DEMO_FIXED_GPS_LAT = float(os.getenv("DEMO_FIXED_GPS_LAT", "28.5725"))
DEMO_FIXED_GPS_LON = float(os.getenv("DEMO_FIXED_GPS_LON", "77.2165"))
DEMO_FIXED_GPS_ARRIVAL_RADIUS_KM = max(1.0, float(os.getenv("DEMO_FIXED_GPS_ARRIVAL_RADIUS_KM", "5")))

# Open-Meteo daily minimum-temperature forecast uses the same demo service anchor
# unless explicit weather coordinates are configured.
WEATHER_ALERT_LAT = DEMO_FIXED_GPS_LAT if DEMO_FIXED_GPS_ENABLED else float(os.getenv("WEATHER_ALERT_LAT", str(DEMO_FIXED_GPS_LAT)))
WEATHER_ALERT_LON = DEMO_FIXED_GPS_LON if DEMO_FIXED_GPS_ENABLED else float(os.getenv("WEATHER_ALERT_LON", str(DEMO_FIXED_GPS_LON)))
WEATHER_ALERT_CACHE_SECONDS = max(3600, int(os.getenv("WEATHER_ALERT_CACHE_SECONDS", "21600")))

# Public Nominatim has strict shared-application rate limits. Configure a clear User-Agent,
# cache responses, and keep this provider switchable through environment variables.
NOMINATIM_ENABLED = os.getenv("NOMINATIM_ENABLED", "true").lower() in {"1", "true", "yes"}
NOMINATIM_BASE_URL = os.getenv("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org").rstrip("/")
NOMINATIM_USER_AGENT = os.getenv("NOMINATIM_USER_AGENT", "AshrayAI/1.0 (contact: configure-NOMINATIM_CONTACT_EMAIL)").strip()
NOMINATIM_CONTACT_EMAIL = os.getenv("NOMINATIM_CONTACT_EMAIL", "").strip()
NOMINATIM_CACHE_SECONDS = int(os.getenv("NOMINATIM_CACHE_SECONDS", "86400"))
NOMINATIM_MIN_INTERVAL_SECONDS = max(1.0, float(os.getenv("NOMINATIM_MIN_INTERVAL_SECONDS", "1.05")))
MAX_SHELTER_MATCH_DISTANCE_KM = max(1.0, float(os.getenv("MAX_SHELTER_MATCH_DISTANCE_KM", "50")))
VOLUNTEER_REQUEST_RADIUS_KM = max(1.0, float(os.getenv("VOLUNTEER_REQUEST_RADIUS_KM", "50")))
# Demo/service-area fallback is used only when no spoken place and no explicit static snapshot exist.
DEMO_DEFAULT_CITY = DEMO_FIXED_GPS_LABEL if DEMO_FIXED_GPS_ENABLED else os.getenv("DEMO_DEFAULT_CITY", "").strip()
DEMO_DEFAULT_LAT = DEMO_FIXED_GPS_LAT if DEMO_FIXED_GPS_ENABLED else float(os.getenv("DEMO_DEFAULT_LAT", str(DEMO_FIXED_GPS_LAT)))
DEMO_DEFAULT_LON = DEMO_FIXED_GPS_LON if DEMO_FIXED_GPS_ENABLED else float(os.getenv("DEMO_DEFAULT_LON", str(DEMO_FIXED_GPS_LON)))
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("ashrayai")
TRANSCRIPTION_JOBS: dict[str, dict] = {}

app = FastAPI(title="AshrayAI API", version="0.4.0", description="Shelter discovery, citizen requests and bed reservations")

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
_cognito_idp = _session.client("cognito-idp")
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
_local_stays: dict[str, dict] = {}
_local_amenity_issues: dict[str, dict] = {}
_local_audit_logs: dict[str, dict] = {}
_local_marketplace_requests: dict[str, dict] = {}
_USER_PROFILE_CACHE: dict[str, Any] = {"items": {}, "expires_at": 0.0}
_USER_PROFILE_CACHE_LOCK = threading.Lock()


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


def _scan_all(table_name: str, consistent_read: bool = False) -> list[dict]:
    table = _ddb.Table(table_name)
    result: list[dict] = []
    kwargs: dict = {"ConsistentRead": True} if consistent_read else {}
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


def _stays_table():
    return _ddb.Table(STAYS_TABLE_NAME)


def _amenity_issues_table():
    return _ddb.Table(AMENITY_ISSUES_TABLE_NAME)


def _audit_table():
    return _ddb.Table(AUDIT_TABLE_NAME)


def _marketplace_table():
    return _ddb.Table(MARKETPLACE_TABLE_NAME)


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
            "username": str(claims.get("cognito:username") or claims.get("username") or ""),
            "name": str(claims.get("name") or claims.get("preferred_username") or ""),
            "email": str(claims.get("email") or ""),
            "role": role,
            "groups": [str(group) for group in groups],
            "token_use": token_use,
            "claims": claims,
            "is_preview": False,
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
    if LOCAL_PREVIEW_MODE:
        preview_user_id = (request.headers.get("x-preview-user-id") or "").strip()
        preview_role = (request.headers.get("x-preview-role") or "").strip().lower()
        if preview_user_id and preview_role in {"citizen", "volunteer", "admin"}:
            return {
                "user_id": preview_user_id[:120], "name": request.headers.get("x-preview-user-name", "Local preview account")[:120],
                "email": "", "role": preview_role, "groups": [preview_role], "is_preview": True,
            }
    raise HTTPException(status_code=401, detail="Sign in to continue")


def require_admin(principal: dict = Depends(get_current_principal)) -> dict:
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required")
    return principal


def require_volunteer(principal: dict = Depends(get_current_principal)) -> dict:
    if principal.get("role") != "volunteer":
        raise HTTPException(status_code=403, detail="Volunteer access is required")
    return principal


def _role_from_cognito_groups(groups: list[str]) -> str:
    normalized = {str(group).strip().lower() for group in groups}
    if normalized.intersection({"admin", "admins", "ashray-admins"}):
        return "admin"
    if normalized.intersection({"volunteer", "volunteers", "ashray-volunteers"}):
        return "volunteer"
    return "citizen"


def _cognito_admin_user_attributes(principal: dict) -> dict:
    """Read authoritative profile attributes; access tokens need not contain email/name."""
    if not COGNITO_USER_POOL_ID or not principal.get("username"):
        return {}
    try:
        response = _cognito_idp.admin_get_user(
            UserPoolId=COGNITO_USER_POOL_ID,
            Username=principal["username"],
        )
        attributes = {item.get("Name"): item.get("Value", "") for item in response.get("UserAttributes", [])}
        if response.get("Username"):
            principal["username"] = response["Username"]
        return attributes
    except (BotoCoreError, ClientError) as exc:
        logger.warning("Could not read Cognito user attributes: %s", str(exc)[:180])
        return {}


def _list_cognito_groups(principal: dict) -> list[str]:
    username = principal.get("username")
    if not COGNITO_USER_POOL_ID or not username:
        return [str(group) for group in principal.get("groups", [])]
    groups: list[str] = []
    next_token = None
    try:
        while True:
            kwargs = {"UserPoolId": COGNITO_USER_POOL_ID, "Username": username}
            if next_token:
                kwargs["NextToken"] = next_token
            response = _cognito_idp.admin_list_groups_for_user(**kwargs)
            groups.extend(str(item.get("GroupName")) for item in response.get("Groups", []) if item.get("GroupName"))
            next_token = response.get("NextToken")
            if not next_token:
                break
        return groups
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"AccessDeniedException", "NotAuthorizedException"}:
            raise HTTPException(status_code=503, detail="The backend role needs cognito-idp:AdminListGroupsForUser to provision account roles") from exc
        logger.warning("Could not list Cognito groups; using signed token claims: %s", str(exc)[:180])
        return [str(group) for group in principal.get("groups", [])]
    except BotoCoreError as exc:
        logger.warning("Could not list Cognito groups; using signed token claims: %s", str(exc)[:180])
        return [str(group) for group in principal.get("groups", [])]


def _ensure_cognito_group_exists(group_name: str) -> None:
    try:
        _cognito_idp.get_group(UserPoolId=COGNITO_USER_POOL_ID, GroupName=group_name)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code not in {"ResourceNotFoundException", "ResourceNotFound"}:
            raise
        try:
            _cognito_idp.create_group(
                UserPoolId=COGNITO_USER_POOL_ID,
                GroupName=group_name,
                Description="Default citizen role for newly registered AshrayAI users",
            )
        except ClientError as create_exc:
            if create_exc.response.get("Error", {}).get("Code") not in {"GroupExistsException", "ResourceInUseException"}:
                raise


def _sync_cognito_groups(principal: dict) -> list[str]:
    """Give first-time users the Citizens group without allowing browser role selection."""
    if principal.get("is_preview") or not COGNITO_USER_POOL_ID:
        groups = [str(group) for group in principal.get("groups", [])]
        principal["groups"] = groups
        principal["role"] = _role_from_cognito_groups(groups) if groups else principal.get("role", "citizen")
        return groups

    groups = _list_cognito_groups(principal)
    recognized = {"admin", "admins", "ashray-admins", "volunteer", "volunteers", "ashray-volunteers", "citizen", "citizens", "ashray-citizens"}
    has_role_group = any(str(group).strip().lower() in recognized for group in groups)

    if COGNITO_AUTO_ASSIGN_CITIZEN_GROUP and not has_role_group:
        username = principal.get("username")
        if not username:
            raise HTTPException(status_code=503, detail="Cognito username is missing; cannot assign the default Citizens group")
        try:
            _ensure_cognito_group_exists(COGNITO_CITIZEN_GROUP_NAME)
            _cognito_idp.admin_add_user_to_group(
                UserPoolId=COGNITO_USER_POOL_ID,
                Username=username,
                GroupName=COGNITO_CITIZEN_GROUP_NAME,
            )
            groups = _list_cognito_groups({**principal, "groups": [*groups, COGNITO_CITIZEN_GROUP_NAME]})
            if COGNITO_CITIZEN_GROUP_NAME not in groups:
                groups.append(COGNITO_CITIZEN_GROUP_NAME)
            logger.info("Assigned first-time Cognito user to group %s", COGNITO_CITIZEN_GROUP_NAME)
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Could not assign Cognito user to default group")
            raise HTTPException(status_code=503, detail="Could not assign your account to the default Citizens group. Check the backend Cognito IAM permissions.") from exc

    principal["groups"] = groups
    principal["role"] = _role_from_cognito_groups(groups)
    return groups


def _is_generic_display_name(value: Any) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())
    return compact in {"ashrayaiuser", "ashrayai"}


def _principal_display_name(principal: dict, attributes: dict | None = None) -> str:
    attributes = attributes or {}
    claims = principal.get("claims") or {}
    full_name = " ".join(part for part in [attributes.get("given_name") or claims.get("given_name"), attributes.get("family_name") or claims.get("family_name")] if part)
    name = (
        attributes.get("name")
        or attributes.get("preferred_username")
        or claims.get("name")
        or claims.get("preferred_username")
        or full_name
    )
    if name and str(name).strip() and not _is_generic_display_name(name):
        return str(name).strip()
    email = attributes.get("email") or principal.get("email") or claims.get("email") or ""
    if "@" in str(email):
        return str(email).split("@", 1)[0].replace(".", " ").replace("_", " ").strip().title()
    username = principal.get("username") or ""
    return str(username).replace(".", " ").replace("_", " ").strip().title()


def _read_user_profile(principal: dict) -> dict:
    groups = _sync_cognito_groups(principal)
    attributes = _cognito_admin_user_attributes(principal) if not principal.get("is_preview") else {}
    user_id = principal["user_id"]
    if AWS_USERS_ENABLED:
        try:
            existing = _users_table().get_item(Key={"user_id": user_id}, ConsistentRead=True).get("Item") or {}
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read user profile: {exc}")
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            existing = dict(_local_users.get(user_id, {}))
    else:
        raise HTTPException(status_code=503, detail="Configure DYNAMODB_USERS_TABLE to persist user profiles")

    stamp = now_iso()
    email = attributes.get("email") or principal.get("email") or (principal.get("claims") or {}).get("email") or existing.get("email", "")
    if email:
        principal["email"] = email
    principal["name"] = _principal_display_name(principal, attributes)
    display_name = existing.get("display_name")
    if not display_name or _is_generic_display_name(display_name):
        display_name = _principal_display_name(principal, attributes) or (str(email).split("@", 1)[0] if email else "")
    role_group_names = {
        "admin": {"admin", "admins", "ashray-admins"},
        "volunteer": {"volunteer", "volunteers", "ashray-volunteers"},
        "citizen": {"citizen", "citizens", "ashray-citizens", COGNITO_CITIZEN_GROUP_NAME.lower()},
    }
    accepted_primary_groups = role_group_names.get(principal.get("role", "citizen"), set())
    role_group = next((group for group in groups if str(group).strip().lower() in accepted_primary_groups), "")
    email_verified_value = attributes.get("email_verified")
    if email_verified_value is None:
        email_verified_value = (principal.get("claims") or {}).get("email_verified")
    if email_verified_value is None:
        email_verified_value = existing.get("email_verified", False)
    profile = {
        **existing,
        "user_id": user_id,
        "username": principal.get("username", ""),
        "email": email,
        "email_verified": str(email_verified_value).lower() == "true",
        "display_name": display_name,
        "role": principal.get("role", "citizen"),
        "cognito_group": role_group,
        "cognito_groups": groups,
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
    if LOCAL_PREVIEW_MODE:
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
    if LOCAL_PREVIEW_MODE:
        with _local_lock:
            item = _local_incidents.get(incident_id)
            return dict(item) if item else None
    return None


def _all_user_profiles() -> dict[str, dict]:
    now = time.time()
    with _USER_PROFILE_CACHE_LOCK:
        if _USER_PROFILE_CACHE["items"] and now < _USER_PROFILE_CACHE["expires_at"]:
            return _USER_PROFILE_CACHE["items"]
    if AWS_USERS_ENABLED:
        try:
            profiles = {str(item.get("user_id")): item for item in _scan_all(USERS_TABLE_NAME)}
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read user profiles: {exc}")
    else:
        with _local_lock:
            profiles = {key: dict(value) for key, value in _local_users.items()}
    with _USER_PROFILE_CACHE_LOCK:
        _USER_PROFILE_CACHE.update({"items": profiles, "expires_at": now + 60})
    return profiles


def _sweep_expired_holds() -> int:
    """Release expired RESERVED holds transactionally; never expires assigned/picked-up cases."""
    now_epoch = int(time.time())
    released = 0
    if AWS_DDB_ENABLED:
        try:
            candidates = [x for x in _scan_all(RESERVATIONS_TABLE_NAME)
                          if x.get("status") == "RESERVED" and int(x.get("hold_expires_at_epoch") or 0) > 0
                          and int(x.get("hold_expires_at_epoch") or 0) <= now_epoch]
            for reservation in candidates:
                beds = int(reservation.get("beds_requested", 1))
                shelter_id = str(reservation.get("shelter_id", ""))
                reservation_id = str(reservation.get("reservation_id", ""))
                incident_id = reservation.get("incident_id")
                stamp = now_iso()
                ops = [
                    {"Update": {
                        "TableName": SHELTERS_TABLE_NAME, "Key": {"shelter_id": {"S": shelter_id}},
                        "UpdateExpression": "SET reserved_beds = reserved_beds - :beds, available_beds = available_beds + :beds, updated_at = :now",
                        "ConditionExpression": "reserved_beds >= :beds",
                        "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":now": {"S": stamp}},
                    }},
                    {"Update": {
                        "TableName": RESERVATIONS_TABLE_NAME, "Key": {"reservation_id": {"S": reservation_id}},
                        "UpdateExpression": "SET #status = :expired, updated_at = :now, released_at = :now",
                        "ConditionExpression": "#status = :reserved AND hold_expires_at_epoch <= :now_epoch",
                        "ExpressionAttributeNames": {"#status": "status"},
                        "ExpressionAttributeValues": {":expired": {"S": "EXPIRED"}, ":reserved": {"S": "RESERVED"}, ":now": {"S": stamp}, ":now_epoch": {"N": str(now_epoch)}},
                    }},
                ]
                if incident_id:
                    ops.append({"Update": {
                        "TableName": INCIDENTS_TABLE_NAME, "Key": {"incident_id": {"S": str(incident_id)}},
                        "UpdateExpression": "SET #status = :expired, updated_at = :now",
                        "ConditionExpression": "#status = :reserved AND reservation_id = :reservation",
                        "ExpressionAttributeNames": {"#status": "status"},
                        "ExpressionAttributeValues": {":expired": {"S": "EXPIRED"}, ":reserved": {"S": "RESERVED"}, ":now": {"S": stamp}, ":reservation": {"S": reservation_id}},
                    }})
                try:
                    _ddb_client.transact_write_items(TransactItems=ops)
                    released += 1
                except ClientError as exc:
                    if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                        logger.warning("Could not expire hold %s: %s", reservation_id, str(exc)[:160])
        except (BotoCoreError, ClientError) as exc:
            logger.warning("Hold sweep failed: %s", str(exc)[:160])
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            for reservation in list(_local_reservations.values()):
                if reservation.get("status") != "RESERVED" or int(reservation.get("hold_expires_at_epoch") or 0) > now_epoch:
                    continue
                beds = int(reservation.get("beds_requested", 1))
                shelter = next((x for x in _SEEDED_SHELTERS if x.get("shelter_id") == reservation.get("shelter_id")), None)
                if not shelter or int(shelter.get("reserved_beds", 0)) < beds:
                    continue
                stamp = now_iso()
                shelter["reserved_beds"] = int(shelter.get("reserved_beds", 0)) - beds
                shelter["available_beds"] = int(shelter.get("available_beds", 0)) + beds
                reservation.update({"status": "EXPIRED", "updated_at": stamp, "released_at": stamp})
                incident = _local_incidents.get(str(reservation.get("incident_id") or ""))
                if incident and incident.get("status") == "RESERVED" and incident.get("reservation_id") == reservation.get("reservation_id"):
                    incident.update({"status": "EXPIRED", "updated_at": stamp})
                released += 1
    return released


_HOLD_SWEEPER_STOP = threading.Event()
_HOLD_SWEEPER_THREAD: threading.Thread | None = None


def _hold_sweeper_loop() -> None:
    while not _HOLD_SWEEPER_STOP.wait(HOLD_SWEEP_INTERVAL_SECONDS):
        try:
            _sweep_expired_holds()
        except Exception:
            logger.exception("Reservation hold sweeper iteration failed")


@app.on_event("startup")
def start_reservation_hold_sweeper() -> None:
    """Expire stale reservation holds periodically; DDB conditions make parallel workers safe."""
    global _HOLD_SWEEPER_THREAD
    if not (AWS_DDB_ENABLED or LOCAL_PREVIEW_MODE):
        return
    if _HOLD_SWEEPER_THREAD and _HOLD_SWEEPER_THREAD.is_alive():
        return
    _HOLD_SWEEPER_STOP.clear()
    _HOLD_SWEEPER_THREAD = threading.Thread(target=_hold_sweeper_loop, name="ashray-hold-sweeper", daemon=True)
    _HOLD_SWEEPER_THREAD.start()


@app.on_event("shutdown")
def stop_reservation_hold_sweeper() -> None:
    _HOLD_SWEEPER_STOP.set()


def _bed_counts(shelter: dict) -> dict:
    capacity = int(shelter.get("total_capacity") or shelter.get("verified_capacity") or 0)
    occupied = int(shelter.get("occupied_beds", 0) or 0)
    reserved = int(shelter.get("reserved_beds", 0) or 0)
    unavailable = int(shelter.get("unavailable_beds", 0) or 0)
    available = max(0, int(shelter.get("available_beds", capacity - occupied - reserved - unavailable) or 0))
    return {
        "total_capacity": capacity,
        "verified_capacity": int(shelter.get("verified_capacity") or capacity),
        "occupied_beds": occupied,
        "reserved_beds": reserved,
        "unavailable_beds": unavailable,
        "available_beds": available,
    }


def _normalise_shelter(item: dict) -> dict:
    item = dict(item)
    item.setdefault("shelter_id", item.get("id"))
    if not item.get("verified_capacity") and item.get("total_capacity") is not None:
        item["verified_capacity"] = int(item.get("total_capacity") or 0)
    if item.get("verification_status") == "VERIFIED_OK":
        item.setdefault("verified", True)
    if item.get("sanitation_status") == "WORKING":
        item.setdefault("toilet_working", True)
    item.setdefault("amenity_status", "WORKING")
    for field in ("toilet_working", "drinking_water", "blankets_available", "bathing_facility", "accessibility_friendly"):
        item.setdefault(field, None)
    item.setdefault("food_status", None)
    item.setdefault("food_note", "")
    item.setdefault("health_hygiene_status", None)
    source_value = str(item.get("source", ""))
    if source_value.startswith("SIMULATED_"):
        item["source"] = "SEEDED_INDICATIVE_DATA"
    item.update(_bed_counts(item))
    item.setdefault("verified", False)

    # Crowding is derived on read. A zero-free-bed shelter is operationally FULL,
    # even when occupied_beds is stale or reserved_beds accounts for the difference.
    capacity = max(int(item.get("total_capacity", 0) or 0), 1)
    available_beds = max(0, int(item.get("available_beds", 0) or 0))
    is_full = available_beds == 0
    occupancy_ratio = 1.0 if is_full else int(item.get("occupied_beds", 0) or 0) / capacity
    item["crowding_ratio"] = round(occupancy_ratio, 4)
    item["crowding_percent"] = round(occupancy_ratio * 100, 1)
    item["occupancy_pct"] = 100.0 if is_full else round(occupancy_ratio * 100, 1)
    item["is_full"] = is_full
    item["is_overcrowded"] = is_full or occupancy_ratio >= 0.85
    if is_full:
        item["crowding_level"] = "FULL"
    elif occupancy_ratio >= 0.85:
        item["crowding_level"] = "CROWDED"
    elif occupancy_ratio < 0.60:
        item["crowding_level"] = "COMFORTABLE"
    else:
        item["crowding_level"] = "MODERATE"

    updated_at = item.get("amenity_updated_at")
    stale = True
    if updated_at:
        try:
            parsed = datetime.fromisoformat(str(updated_at).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            stale = parsed < datetime.now(timezone.utc) - timedelta(hours=AMENITY_STALE_HOURS)
        except (TypeError, ValueError):
            stale = True
    item["amenity_ttl_stale"] = stale
    item["amenity_stale_after_hours"] = AMENITY_STALE_HOURS
    field_verification_is_current = (
        str(item.get("verification_status", "")).upper() == "VERIFIED_OK"
        and bool(item.get("verified"))
        and bool(item.get("field_verified_at"))
    )
    item["trust_label"] = "Field Verified" if field_verification_is_current else "Indicative"
    return item


# Clearly marked sample data is used only while LOCAL_PREVIEW_MODE=true and DynamoDB is not configured.
_SEEDED_SHELTERS = [
    {
        "shelter_id": "safdarjung-night-shelter", "name": "Safdarjung Night Shelter",
        "category": "Community night shelter", "address": "Safdarjung Enclave, New Delhi, Delhi",
        "latitude": 28.5674, "longitude": 77.2061, "paper_capacity": 40,
        "verified_capacity": 22, "occupied_beds": 18, "reserved_beds": 0, "unavailable_beds": 0, "available_beds": 4,
        "verified": True, "toilet_working": True, "drinking_water": True, "women_safe": True,
        "family_accommodation": False, "blankets_available": True, "bathing_facility": True,
        "last_verified_at": "2026-12-16T19:30:00+00:00", "source": "SEEDED_INDICATIVE_DATA"
    },
    {
        "shelter_id": "aiims-community-shelter", "name": "AIIMS Community Shelter",
        "category": "Temporary shelter", "address": "Ansari Nagar, New Delhi, Delhi",
        "latitude": 28.5672, "longitude": 77.2100, "paper_capacity": 35,
        "verified_capacity": 18, "occupied_beds": 11, "reserved_beds": 0, "unavailable_beds": 1, "available_beds": 6,
        "verified": True, "toilet_working": True, "drinking_water": True, "women_safe": True,
        "family_accommodation": True, "blankets_available": True, "bathing_facility": False,
        "last_verified_at": "2026-12-16T18:45:00+00:00", "source": "SEEDED_INDICATIVE_DATA"
    },
    {
        "shelter_id": "karol-bagh-relief-centre", "name": "Karol Bagh Relief Centre",
        "category": "Relief centre", "address": "Dev Nagar, Karol Bagh, New Delhi, Delhi",
        "latitude": 28.6517, "longitude": 77.1900, "paper_capacity": 60,
        "verified_capacity": 30, "occupied_beds": 21, "reserved_beds": 0, "unavailable_beds": 2, "available_beds": 7,
        "verified": True, "toilet_working": False, "drinking_water": True, "women_safe": False,
        "family_accommodation": True, "blankets_available": True, "bathing_facility": True,
        "last_verified_at": "2026-12-16T17:50:00+00:00", "source": "SEEDED_INDICATIVE_DATA"
    },
    {
        "shelter_id": "kashmere-gate-night-shelter", "name": "Kashmere Gate Night Shelter",
        "category": "Night shelter", "address": "Mori Gate, Kashmere Gate, Delhi",
        "latitude": 28.6675, "longitude": 77.2260, "paper_capacity": 52,
        "verified_capacity": 25, "occupied_beds": 25, "reserved_beds": 0, "unavailable_beds": 0, "available_beds": 0,
        "verified": True, "toilet_working": True, "drinking_water": True, "women_safe": True,
        "family_accommodation": False, "blankets_available": False, "bathing_facility": True,
        "last_verified_at": "2026-12-16T16:10:00+00:00", "source": "SEEDED_INDICATIVE_DATA"
    },
]


def _get_shelters() -> list[dict]:
    if AWS_DDB_ENABLED:
        try:
            return [{**_normalise_shelter(x), **_shelter_contact(_normalise_shelter(x))} for x in _scan_all(SHELTERS_TABLE_NAME)]
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read shelter records from DynamoDB: {exc}")
    if LOCAL_PREVIEW_MODE:
        with _local_lock:
            return [{**_normalise_shelter(x), **_shelter_contact(_normalise_shelter(x))} for x in _SEEDED_SHELTERS]
    raise HTTPException(status_code=503, detail="DynamoDB is not configured. Set table names or enable LOCAL_PREVIEW_MODE.")


def _get_shelter(shelter_id: str) -> Optional[dict]:
    if AWS_DDB_ENABLED:
        try:
            response = _shelter_table().get_item(Key={"shelter_id": shelter_id}, ConsistentRead=True)
            item = response.get("Item")
            return {**_normalise_shelter(item), **_shelter_contact(_normalise_shelter(item))} if item else None
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read shelter: {exc}")
    if LOCAL_PREVIEW_MODE:
        with _local_lock:
            item = next((x for x in _SEEDED_SHELTERS if x["shelter_id"] == shelter_id), None)
            return {**_normalise_shelter(item), **_shelter_contact(_normalise_shelter(item))} if item else None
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
        params={"temperature": 0.1, "max_tokens": GROQ_AGENT_MAX_OUTPUT_TOKENS},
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
        max_tokens=GROQ_AGENT_MAX_OUTPUT_TOKENS,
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
        "location_query": str(item.get("location_hint") or "").strip()[:300],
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
    if shelter.get("drinking_water") is False:
        return False
    if str(shelter.get("amenity_status", "WORKING")).upper() == "OUT_OF_SERVICE":
        return False
    if str(shelter.get("sanitation_status", "")).strip().lower() in {"blocked", "unsafe", "vetoed", "failed"}:
        return False
    return True


_NOMINATIM_LOCK = threading.Lock()
_NOMINATIM_CACHE: dict[str, tuple[float, Any]] = {}
_NOMINATIM_LAST_REQUEST = 0.0
_OPENWEATHER_LOCK = threading.Lock()
_OPENWEATHER_CACHE: dict[str, tuple[float, dict]] = {}
_OPEN_METEO_LOCK = threading.Lock()
_OPEN_METEO_CACHE: dict[str, Any] = {"cached_at": 0.0, "payload": None}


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


def _shelter_service_area_context(shelters: list[dict] | None = None) -> str:
    """Infer the dominant city/state from shelter records; never hardcode a city."""
    from collections import Counter

    shelters = shelters if shelters is not None else _get_shelters()
    suffixes = []
    for shelter in shelters:
        parts = [part.strip() for part in str(shelter.get("address") or "").split(",") if part.strip()]
        if len(parts) >= 2:
            # Last two address components are usually city/state (e.g. New Delhi, Delhi).
            suffixes.append(", ".join(parts[-2:]))
        elif parts:
            suffixes.append(parts[-1])
    if not suffixes:
        return ""
    return Counter(suffixes).most_common(1)[0][0]


def _nearest_shelter_distance(latitude: float, longitude: float, shelters: list[dict]) -> float | None:
    distances = []
    for shelter in shelters:
        try:
            distances.append(_haversine_km(latitude, longitude, float(shelter["latitude"]), float(shelter["longitude"])))
        except (KeyError, TypeError, ValueError):
            continue
    return min(distances) if distances else None


def _geocode_location_query(location_query: str, user_area: dict | None = None) -> dict | None:
    query = (location_query or "").strip()
    if not query:
        return None

    shelters = _get_shelters()
    service_context = DEMO_DEFAULT_CITY or _shelter_service_area_context(shelters)
    if service_context and service_context.lower() in {"new delhi", "delhi"}:
        service_context = "New Delhi, Delhi"
    user_context = (user_area or {}).get("context", "")
    user_parts = [part.strip() for part in user_context.split(",") if part.strip()]
    broad_user_context = ", ".join(user_parts[-3:]) if user_parts else ""

    # Try the shelter network's actual coverage area before a globally ambiguous result.
    # If the speaker explicitly names a city/state/country, preserve their full query first.
    has_explicit_region = bool(re.search(r"\b(delhi|mumbai|pune|hyderabad|chennai|kolkata|bengaluru|bangalore|india)\b", query, re.I))
    variants = [query]
    if not has_explicit_region and service_context and service_context.lower() not in query.lower():
        variants.insert(0, f"{query}, {service_context}, India")
    if not has_explicit_region and broad_user_context and broad_user_context.lower() not in query.lower():
        contextual = f"{query}, {broad_user_context}"
        if contextual not in variants:
            variants.append(contextual)

    best_far_result = None
    for full_query in variants:
        key = "search:" + re.sub(r"\s+", " ", full_query.lower())
        result = _nominatim_json("search", {"q": full_query, "format": "jsonv2", "limit": 1, "addressdetails": 1}, key)
        if not isinstance(result, list) or not result:
            continue
        try:
            item = result[0]
            latitude, longitude = float(item["lat"]), float(item["lon"])
            distance = _nearest_shelter_distance(latitude, longitude, shelters)
            candidate = {
                "latitude": latitude, "longitude": longitude,
                "label": item.get("display_name", full_query), "source": "nominatim",
                "geocoded_query": full_query, "nearest_shelter_distance_km": round(distance, 2) if distance is not None else None,
            }
            if distance is None or distance <= MAX_SHELTER_MATCH_DISTANCE_KM:
                return candidate
            # Keep the first result only as diagnostic context. A far-away match must not
            # be used to reserve a bed at a shelter over 1,000 km away.
            if best_far_result is None:
                best_far_result = candidate
        except (KeyError, TypeError, ValueError):
            continue
    return best_far_result


def _resolve_search_origin(
    location_query: str,
    incident_lat: float | None,
    incident_lon: float | None,
    reporter_at_incident: bool = False,
) -> dict:
    """Resolve incident location consistently and keep the source auditable.

    In explicit video-demo mode the one fixed AIIMS anchor takes precedence over
    browser GPS and text geocoding. Outside demo mode, explicit typed/spoken places
    take priority, then an explicitly confirmed one-time on-site snapshot, then the
    configured service-area fallback.
    """
    query = (location_query or "").strip()
    shelters = _get_shelters()

    if DEMO_FIXED_GPS_ENABLED:
        nearest = _nearest_shelter_distance(DEMO_FIXED_GPS_LAT, DEMO_FIXED_GPS_LON, shelters)
        return {
            "latitude": DEMO_FIXED_GPS_LAT, "longitude": DEMO_FIXED_GPS_LON,
            "label": DEMO_FIXED_GPS_LABEL,
            "source": "fixed_demo_gps", "precision": "fixed_demo_anchor",
            "spoken_location_query": query or None,
            "nearest_shelter_distance_km": round(nearest, 2) if nearest is not None else None,
            "demo_location": True,
        }

    if query:
        matched = _match_shelter_location(query, shelters)
        if matched and matched.get("latitude") is not None and matched.get("longitude") is not None:
            lat, lon = float(matched["latitude"]), float(matched["longitude"])
            nearest = _nearest_shelter_distance(lat, lon, shelters)
            return {
                "latitude": lat, "longitude": lon,
                "label": matched.get("name") or matched.get("address") or query,
                "source": "spoken_place_shelter_match", "precision": "shelter_record",
                "matched_shelter_id": matched.get("shelter_id"),
                "spoken_location_query": query,
                "nearest_shelter_distance_km": round(nearest, 2) if nearest is not None else None,
            }
        # Do not pass reporter GPS as a Nominatim bias: the person may be elsewhere.
        geocoded = _geocode_location_query(query, None)
        if geocoded:
            distance = geocoded.get("nearest_shelter_distance_km")
            geocoded.update({"source": "spoken_place_geocoded", "precision": "geocoded_place", "spoken_location_query": query})
            if distance is not None and distance > MAX_SHELTER_MATCH_DISTANCE_KM:
                geocoded["location_warning"] = (
                    f"'{query}' resolved outside the current shelter service radius. "
                    "No bed will be reserved automatically at a distant shelter."
                )
            return geocoded
        return {
            "latitude": None, "longitude": None, "label": query,
            "source": "spoken_place_unresolved", "precision": "unresolved",
            "spoken_location_query": query,
            "location_warning": "The spoken or written place could not be reliably located. Please review the landmark before dispatch.",
        }

    if reporter_at_incident and incident_lat is not None and incident_lon is not None:
        try:
            lat, lon = float(incident_lat), float(incident_lon)
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                nearest = _nearest_shelter_distance(lat, lon, shelters)
                area_label = _reverse_geocode_area(lat, lon).get("context") or "Reporter-confirmed incident location"
                return {
                    "latitude": lat, "longitude": lon,
                    "label": area_label,
                    "source": "static_device_snapshot", "precision": "gps_snapshot",
                    "nearest_shelter_distance_km": round(nearest, 2) if nearest is not None else None,
                }
        except (TypeError, ValueError):
            pass
        return {
            "latitude": None, "longitude": None, "label": "Incident location snapshot unavailable",
            "source": "snapshot_invalid", "precision": "unresolved",
            "location_warning": "The reporter selected the on-site location option, but a valid one-time GPS snapshot was not received.",
        }

    if DEMO_DEFAULT_CITY:
        lat, lon = DEMO_DEFAULT_LAT, DEMO_DEFAULT_LON
        nearest = _nearest_shelter_distance(lat, lon, shelters)
        return {
            "latitude": lat, "longitude": lon,
            "label": DEMO_DEFAULT_CITY,
            "source": "demo_service_area_default", "precision": "city_area",
            "nearest_shelter_distance_km": round(nearest, 2) if nearest is not None else None,
            "location_warning": "No exact incident landmark was provided. This is the configured service-area anchor, not the person's precise location.",
        }

    return {
        "latitude": None, "longitude": None, "label": "Location not provided",
        "source": "none", "precision": "unresolved",
        "location_warning": "Provide a landmark or enable the on-site location snapshot.",
    }


def _find_shelters_for_needs(needs: dict, latitude: float | None, longitude: float | None) -> list[dict]:
    safe_candidates: list[dict] = []
    review_candidates: list[dict] = []
    for shelter in _get_shelters():
        # Keep hard eligibility separate from amenity quality: if no safe option exists,
        # show a risky candidate to operators for judgement, but never auto-reserve it.
        base_fit = bool(shelter.get("verified")) and int(shelter.get("available_beds", 0)) >= int(needs.get("group_size", 1))
        group_type = needs.get("group_type", "individual")
        if group_type == "family" and not shelter.get("family_accommodation"):
            base_fit = False
        if group_type == "women" and not shelter.get("women_safe"):
            base_fit = False
        if not base_fit:
            continue
        candidate = dict(shelter)
        if latitude is not None and longitude is not None:
            try:
                candidate["distance_km"] = round(_haversine_km(float(latitude), float(longitude), float(shelter["latitude"]), float(shelter["longitude"])), 2)
            except (KeyError, TypeError, ValueError):
                candidate["distance_km"] = None
        else:
            candidate["distance_km"] = None
        if candidate["distance_km"] is None or candidate["distance_km"] > MAX_SHELTER_MATCH_DISTANCE_KM:
            continue
        sanitation = str(candidate.get("sanitation_status", "")).lower()
        blocked_sanitation = sanitation in {"blocked", "unsafe", "vetoed", "failed"}
        out_of_service = str(candidate.get("amenity_status", "WORKING")).upper() == "OUT_OF_SERVICE"
        toilet_failed = candidate.get("toilet_working") is False
        water_failed = candidate.get("drinking_water") is False
        illness_risk = str(candidate.get("health_hygiene_status") or "").upper() == "ILLNESS_RISK"
        candidate["amenity_risk"] = bool(blocked_sanitation or out_of_service or toilet_failed or water_failed or illness_risk)
        candidate["requires_operator_review"] = candidate["amenity_risk"]
        stale_penalty = 20 if candidate.get("amenity_ttl_stale", True) else 0
        degraded_penalty = 15 if str(candidate.get("amenity_status", "WORKING")).upper() == "DEGRADED" else 0
        crowding = str(candidate.get("crowding_level") or "MODERATE").upper()
        crowding_penalty = {"COMFORTABLE": 0, "MODERATE": 8, "CROWDED": 24, "FULL": 32}.get(crowding, 6)
        food_status = str(candidate.get("food_status") or "").upper()
        food_penalty = {"HOT_MEAL_TODAY": 0, "DRY_RATION": 3, "NONE": 12}.get(food_status, 5)
        hygiene_status = str(candidate.get("health_hygiene_status") or "").upper()
        hygiene_penalty = {"CLEAN_BEDDING": 0, "NEEDS_CLEANING": 12, "ILLNESS_RISK": 100}.get(hygiene_status, 5)
        candidate["amenity_penalty"] = 100 if candidate["amenity_risk"] else (stale_penalty + degraded_penalty)
        candidate["quality_penalty"] = crowding_penalty + food_penalty + hygiene_penalty
        if candidate["amenity_risk"]:
            review_candidates.append(candidate)
        else:
            safe_candidates.append(candidate)
    # Amenity/safety quality ranks before distance, so a slightly farther but
    # comfortable, fed and clean shelter can beat a closer overcrowded site.
    rank = lambda x: (x["amenity_penalty"], x["quality_penalty"], x["distance_km"], -int(x.get("available_beds", 0)))
    safe_candidates.sort(key=rank)
    review_candidates.sort(key=rank)
    # Only surface risky alternatives when no safe candidate exists. The allocation tool
    # rejects them at the sanitation gate; an operator can review them manually.
    return safe_candidates if safe_candidates else review_candidates


def _check_sanitation(shelter_id: str) -> dict:
    shelter = _get_shelter(shelter_id)
    if not shelter:
        return {"shelter_id": shelter_id, "ok": False, "status": "NOT_FOUND", "reason": "Shelter record not found"}
    amenity_status = str(shelter.get("amenity_status", "WORKING")).upper()
    ok = shelter.get("verified") is True and shelter.get("toilet_working") is True
    veto = (str(shelter.get("sanitation_status", "")).lower() in {"blocked", "unsafe", "vetoed", "failed"}
            or amenity_status == "OUT_OF_SERVICE" or shelter.get("drinking_water") is False
            or str(shelter.get("health_hygiene_status") or "").upper() == "ILLNESS_RISK")
    ok = ok and not veto
    return {
        "shelter_id": shelter_id, "ok": ok,
        "status": "VERIFIED_OK" if ok else "ROUTING_BLOCKED",
        "toilet_working": shelter.get("toilet_working"),
        "drinking_water": shelter.get("drinking_water"),
        "amenity_status": amenity_status,
        "food_status": shelter.get("food_status"),
        "health_hygiene_status": shelter.get("health_hygiene_status"),
        "crowding_level": shelter.get("crowding_level"),
        "crowding_percent": shelter.get("crowding_percent"),
        "amenity_ttl_stale": shelter.get("amenity_ttl_stale", True),
        "sanitation_status": shelter.get("sanitation_status", "not_recorded"),
        "last_verified_at": shelter.get("last_verified_at"),
        "reason": "Sanitation and amenity gate passed" if ok else "Shelter has a critical amenity issue or is currently not safe to route to",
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
    created_dt = datetime.now(timezone.utc)
    created = created_dt.isoformat()
    hold_expires_dt = created_dt + timedelta(minutes=RESERVATION_HOLD_TTL_MINUTES)
    item = {
        "reservation_id": reservation_id, "incident_id": incident_id,
        "shelter_id": shelter_id, "shelter_name": current.get("name"),
        "user_id": user_id, "user_name": user_name,
        "beds_requested": beds_requested, "group_type": group_type,
        "notes": notes, "status": "RESERVED", "created_at": created, "updated_at": created,
        "hold_expires_at": hold_expires_dt.isoformat(), "hold_expires_at_epoch": int(hold_expires_dt.timestamp()),
    }
    try:
        if AWS_DDB_ENABLED:
            values = {
                ":beds": {"N": str(beds_requested)}, ":now": {"S": created},
                ":verified": {"BOOL": True}, ":toilet": {"BOOL": True}, ":water": {"BOOL": True},
                ":out_of_service": {"S": "OUT_OF_SERVICE"},
                ":blocked": {"S": "blocked"}, ":unsafe": {"S": "unsafe"},
                ":vetoed": {"S": "vetoed"}, ":failed": {"S": "failed"},
                ":illness_risk": {"S": "ILLNESS_RISK"},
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
                        "AND toilet_working = :toilet AND (attribute_not_exists(drinking_water) OR drinking_water = :water) "
                        "AND (attribute_not_exists(amenity_status) OR amenity_status <> :out_of_service) "
                        "AND (attribute_not_exists(health_hygiene_status) OR health_hygiene_status <> :illness_risk) "
                        "AND (attribute_not_exists(sanitation_status) OR "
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
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live = next((s for s in _SEEDED_SHELTERS if s["shelter_id"] == shelter_id), None)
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
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            if incident_id in _local_incidents:
                _local_incidents[incident_id].update(clean_fields)


def _run_triage_and_allocation(incident: dict) -> dict:
    """Two focused Strands agents: intake triage, then verified shelter allocation."""
    state: dict[str, Any] = {
        "needs": None, "photo_context": None, "candidates": [],
        "sanitation": {}, "reservation": None,
        "events": list(incident.get("agent_workflow") or []),
        "location_resolution": None,
        "agent_mode": "deterministic_fallback",
    }

    def _emit(step: str, status: str, message: str, details: dict | None = None) -> None:
        """Persist concise, user-safe agent activity; never expose model chain-of-thought."""
        event = {
            "event_id": uuid.uuid4().hex[:12],
            "step": step,
            "status": status,
            "message": message,
            "timestamp": now_iso(),
        }
        if details:
            event["details"] = details
        if status in {"completed", "blocked", "fallback", "failed"}:
            for existing in reversed(state["events"]):
                if existing.get("step") == step and existing.get("status") == "in_progress":
                    existing.update(event)
                    break
            else:
                state["events"].append(event)
        else:
            state["events"].append(event)
        state["events"] = state["events"][-30:]
        try:
            _update_incident_workflow(incident["incident_id"], {
                "workflow_status": "PROCESSING",
                "workflow_current_message": message,
                "workflow_updated_at": event["timestamp"],
                "agent_mode": state.get("agent_mode"),
                "agent_workflow": state["events"],
            })
        except Exception as exc:
            # Progress display must never break safety-critical matching or booking.
            logger.warning("Could not persist workflow progress for %s: %s", incident.get("incident_id"), str(exc)[:160])

    _emit("intake", "completed", "Request received. Starting the shelter assessment")
    transcript = (incident.get("transcript") or "").strip()
    photo_key = incident.get("photo_key") or ""
    user_fields = {
        "group_size": int(incident.get("group_size") or 1),
        "group_type": incident.get("group_type") or "individual",
        "medical_need": bool(incident.get("medical_need")),
        "notes": incident.get("notes") or "",
        "location_hint": incident.get("location_hint") or "",
    }
    # Only reverse-geocode the reporter's device snapshot when the on-site checkbox was selected.
    # The transcription job's location_context is a service-city hint, not reporter GPS.
    snapshot_enabled = bool(incident.get("reporter_at_incident"))
    state["gps_area_context"] = (
        _reverse_geocode_area(incident.get("incident_lat"), incident.get("incident_lng")).get("context", "")
        if snapshot_enabled else ""
    )
    state["service_area_context"] = incident.get("location_context") or _shelter_service_area_context()

    def _groq_transcript() -> str:
        job = TRANSCRIPTION_JOBS.get(incident.get("transcription_job_id") or "", {})
        if job.get("provider") == "groq-whisper":
            return str(job.get("transcript") or "")
        return ""

    def _source_text() -> str:
        parts = []
        voice_text = (transcript or _groq_transcript()).strip()
        if voice_text:
            parts.append(f"Voice transcript: {voice_text}")
        if user_fields.get("location_hint"):
            parts.append(f"Explicit location typed by reporter: {user_fields['location_hint']}")
        if user_fields.get("notes"):
            parts.append(f"Additional reporter notes: {user_fields['notes']}")
        return "\n".join(parts).strip()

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
            "mentions as the place they are currently at or referring to. If an explicit typed location is supplied, "
            "that typed location is authoritative and must be returned ahead of a conflicting transcript guess. "
            "Correct likely phonetic/spelling errors using the active shelter service-area context (normally New Delhi) "
            "and reporter GPS area only when the on-site checkbox was explicitly selected. For example, a noisy transcription like "
            "'AIIMS Najavgad' may mean 'AIIMS, Najafgarh, Delhi' only when that reading is contextually supported. "
            "Return a normalized, geocodable query including locality/city/state when known. Preserve specific locality "
            "names after institution/landmark names; do not collapse 'AIIMS Najafgarh' into generic 'AIIMS, New Delhi' "
            "because that can point to a different part of the city. If the locality is ambiguous, retain the best "
            "supported phonetic form or return an empty string rather than guessing. If no location is spoken, return "
            "an empty string. Never invent a location or silently replace an ambiguous place. "
            "Do not infer identity, age, gender or medical diagnosis from appearance. Form values for group size/type "
            "and medical need are authoritative.\n"
            f"Explicit typed location hint: {user_fields.get('location_hint') or 'not provided'}\n"
            f"Reporter-confirmed GPS area context (available only when on-site checkbox was selected): {state.get('gps_area_context') or 'not available'}\n"
            f"Active shelter network service area: {state.get('service_area_context') or _shelter_service_area_context()}\n"
            "IMPORTANT: the person recording may be describing someone else's location. Treat an explicitly spoken "
            "or typed landmark/locality as the incident location; do not replace it with the recorder's GPS city. "
            "Typed location hint has priority over inferred transcript normalization. "
            "Use the GPS area only if the reporter explicitly checked the on-site snapshot option; otherwise use the "
            "shelter service-area context only to scope ambiguous place-name corrections. If the phrase could refer to "
            "multiple places, return an empty location_query instead of inventing a city.\n"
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
            # A manually typed landmark is explicit user input and takes precedence over
            # a model-normalized guess. If absent, use the location extracted from speech.
            "location_query": str(user_fields.get("location_hint") or parsed.get("location_query") or "").strip()[:300],
            "extraction_source": source,
        }
        state["needs"] = needs
        _emit(
            "triage", "completed", "Your needs are understood. Preparing compatible shelter options.",
            {"people": needs["group_size"], "group_type": needs["group_type"],
             "medical_support": needs["medical_need"], "location_mentioned": bool(needs.get("location_query"))},
        )
        return needs

    def _do_find(latitude: float | None = None, longitude: float | None = None) -> dict:
        needs = state.get("needs") or _fallback_needs(_source_text(), {**incident, **user_fields})
        resolved_latitude = incident.get("incident_lat") if incident.get("reporter_at_incident") else None
        resolved_longitude = incident.get("incident_lng") if incident.get("reporter_at_incident") else None
        if state.get("location_resolution") is None:
            _emit("location_resolution", "in_progress", "Resolving the spoken landmark, or using the explicitly captured on-site location")
            state["location_resolution"] = _resolve_search_origin(
                needs.get("location_query", ""), resolved_latitude, resolved_longitude,
                reporter_at_incident=bool(incident.get("reporter_at_incident")),
            )
            origin = state["location_resolution"]
            _emit(
                "location_resolution", "completed",
                f"Search area set to {origin.get('label') or 'your nearby area'}",
                {"source": origin.get("source"), "location_query": needs.get("location_query", "")[:120]},
            )
        origin = state["location_resolution"]
        search_lat = origin.get("latitude")
        search_lon = origin.get("longitude")
        _emit("shelter_search", "in_progress", "Searching verified shelters with enough suitable beds")
        candidates = _find_shelters_for_needs(needs, search_lat, search_lon)
        state["candidates"] = candidates
        shortlist = [{
            "shelter_id": c.get("shelter_id"),
            "name": c.get("name"),
            "distance_km": c.get("distance_km"),
            "available_beds": c.get("available_beds"),
            "occupancy_pct": c.get("occupancy_pct", c.get("crowding_percent")),
            "crowding_level": c.get("crowding_level"),
            "health_hygiene_status": c.get("health_hygiene_status"),
            "food_status": c.get("food_status"),
            "amenity_status": c.get("amenity_status"),
            "requires_operator_review": bool(c.get("requires_operator_review")),
        } for c in candidates[:GROQ_MAX_CANDIDATES_TO_AGENT]]
        if candidates:
            _emit(
                "shelter_search", "completed", f"Found {len(candidates)} compatible shelter option(s) nearby",
                {"candidate_count": len(candidates), "shortlist": shortlist},
            )
        else:
            _emit("shelter_search", "blocked", "No verified shelter currently meets all your requirements", {"candidate_count": 0})
        return {"location_resolution": origin, "candidates": [{"shelter_id": c["shelter_id"], "name": c.get("name"), "distance_km": c.get("distance_km"), "available_beds": c.get("available_beds"), "family_accommodation": c.get("family_accommodation"), "women_safe": c.get("women_safe"), "toilet_working": c.get("toilet_working"), "drinking_water": c.get("drinking_water"), "amenity_status": c.get("amenity_status"), "amenity_ttl_stale": c.get("amenity_ttl_stale"), "requires_operator_review": c.get("requires_operator_review")} for c in candidates[:GROQ_MAX_CANDIDATES_TO_AGENT]], "count": len(candidates)}

    def _do_sanitation(shelter_id: str) -> dict:
        shelter = _get_shelter(shelter_id) or {}
        shelter_name = shelter.get("name") or "selected shelter"
        _emit("sanitation_check", "in_progress", f"Checking safety and sanitation at {shelter_name}")
        result = _check_sanitation(shelter_id)
        state["sanitation"][shelter_id] = result
        _emit(
            "sanitation_check", "completed" if result["ok"] else "blocked",
            f"Safety and sanitation checks {'passed' if result['ok'] else 'did not pass'} at {shelter_name}",
            {"shelter_name": shelter_name, "safe_to_route": bool(result["ok"]),
             "toilet_working": result.get("toilet_working"), "verification": result.get("status")},
        )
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
        selected = next((candidate for candidate in state["candidates"] if candidate["shelter_id"] == shelter_id), {})
        if selected.get("distance_km") is None or float(selected.get("distance_km")) > MAX_SHELTER_MATCH_DISTANCE_KM:
            raise ValueError("Cannot reserve a shelter without a trustworthy nearby incident location")
        shelter_name = selected.get("name") or "the selected shelter"
        _emit("reservation", "in_progress", f"Almost there — securing {user_fields['group_size']} bed(s) at {shelter_name}")
        result = _reserve_beds_atomic(
            shelter_id=shelter_id, user_id=incident.get("user_id", "unknown"),
            user_name=incident.get("user_name", ""), beds_requested=int(user_fields["group_size"]),
            group_type=user_fields["group_type"], notes=user_fields["notes"], incident_id=incident.get("incident_id"),
        )
        state["reservation"] = result
        available_before = int(selected.get("available_beds", 0) or 0)
        occupancy_pct = float(selected.get("crowding_percent") or 0)
        selection_basis = ["Shelter verification is active", "Sanitation check passed",
                           f"{available_before} free bed(s) before reservation",
                           f"Occupancy is {occupancy_pct:.0f}% ({selected.get('crowding_level', 'status unreported').lower()})",
                           f"Hygiene: {selected.get('health_hygiene_status') or 'not reported'}; food: {selected.get('food_status') or 'not reported'}",
                           f"Safety: women-safe={selected.get('women_safe')}, family accommodation={selected.get('family_accommodation')}",
                           f"Safety flags considered: {', '.join(user_fields.get('safety_flags') or []) or 'no additional flags reported'}",
                           "Group and facility requirements are compatible",
                           "Fallback: amenity-first ranking favors safer, cleaner shelters over the shortest distance; raise Overflow SOS if capacity is no longer sufficient"]
        if available_before < int(user_fields["group_size"]):
            selection_basis.append("Overflow fallback: requested group exceeds currently free beds; operator coordination required")
        if selected.get("distance_km") is not None:
            selection_basis.append(f"Located approximately {selected['distance_km']} km from the search point")
        _emit(
            "reservation", "completed", f"{user_fields['group_size']} bed(s) secured at {shelter_name}",
            {"shelter_id": shelter_id, "shelter_name": shelter_name, "beds_reserved": user_fields["group_size"],
             "distance_km": selected.get("distance_km"), "available_beds_before": available_before,
             "selection_basis": selection_basis, "reservation_id": result.get("reservation_id")},
        )
        return result

    if REQUIRE_AGENTIC_AI and (not AGENTIC_ENABLED or not STRANDS_AVAILABLE or not GROQ_API_KEY):
        raise HTTPException(status_code=503, detail="REQUIRE_AGENTIC_AI=true but Strands is unavailable or GROQ_API_KEY is missing")

    if AGENTIC_ENABLED and STRANDS_AVAILABLE and GROQ_API_KEY:
        try:
            state["agent_mode"] = "strands_groq_pending"
            _emit("triage_agent", "in_progress", "Intake agent is checking the request details")
            @strands_tool
            def extract_needs_from_text() -> dict:
                """Extract structured needs from the exact citizen transcript or written notes submitted with this incident."""
                _emit("triage", "in_progress", "Understanding the request and extracting group and safety requirements")
                return _record_needs(_extract_text(_source_text()), "groq_text")

            @strands_tool
            def extract_needs_from_photo() -> dict:
                """Use Groq multimodal vision on this incident's attached photo for supplementary visible context."""
                _emit("photo_extraction", "in_progress", "Reviewing the attached photo for useful shelter context")
                try:
                    parsed = _extract_photo(photo_key)
                    state["photo_context"] = parsed
                    _emit("photo_extraction", "completed", "Photo context added to the shelter assessment")
                    return parsed
                except Exception as exc:
                    logger.warning("Photo extraction unavailable: %s", str(exc)[:180])
                    _emit("photo_extraction", "fallback", "Photo analysis was unavailable; continuing with your written details")
                    return {"status": "UNAVAILABLE"}

            triage_tools = [extract_needs_from_text]
            if incident.get("transcription_job_id"):
                @strands_tool
                def transcribe_voice_note() -> dict:
                    """Retrieve this incident's existing transcript created by the Groq Whisper endpoint."""
                    _emit("transcription", "in_progress", "Loading the completed voice transcription")
                    job = TRANSCRIPTION_JOBS.get(incident.get("transcription_job_id"))
                    if not job or job.get("provider") != "groq-whisper":
                        _emit("transcription", "fallback", "Using the transcript supplied with your request")
                        return {"status": "NOT_FOUND", "provider": "groq-whisper", "transcript": _source_text()}
                    _emit("transcription", "completed", "Voice transcription is ready for triage", {"language": job.get("language_code")})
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
            _emit("triage_agent", "completed", "Intake agent finished structuring the request")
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
            _emit("allocation_agent", "in_progress", "Allocation agent is comparing the available shelter options")
            allocation_agent(
                "Find and reserve a suitable shelter for this incident. "
                f"Needs: {json.dumps(state['needs'], ensure_ascii=False)}. "
                f"Resolved incident location: {json.dumps(state.get('location_resolution') or {}, ensure_ascii=False)}. "
                f"Requested beds: {user_fields['group_size']}. Group type: {user_fields['group_type']}."
            )
            state["agent_mode"] = "strands_groq" if state.get("reservation") else "strands_groq_no_match"
            _emit("allocation_agent", "completed", "Allocation agent finished evaluating the shortlist")
        except Exception as exc:
            logger.exception("Strands workflow failed; applying deterministic safe fallback")
            _emit("agent_fallback", "fallback", "The assisted matching path was unavailable; applying verified shelter rules")
            state["agent_mode"] = "hybrid_fallback"
            if REQUIRE_AGENTIC_AI:
                raise HTTPException(status_code=503, detail="Required Strands/Groq workflow failed; incident is saved for operator review")

    # Predictable safe fallback for local previews or if a model/tool call fails.
    if not state.get("needs"):
        _emit("triage", "in_progress", "Applying structured checks to the request details")
        try:
            parsed = _extract_text(transcript) if AGENTIC_ENABLED and GROQ_API_KEY else _fallback_needs(transcript, {**incident, **user_fields})
        except Exception:
            parsed = _fallback_needs(transcript, {**incident, **user_fields})
        _record_needs(parsed, "fallback")
    if not state.get("candidates") and not any(e.get("step") == "shelter_search" and e.get("status") == "blocked" for e in state["events"]):
        _do_find()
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
            "resolved_latitude": (state.get("location_resolution") or {}).get("latitude"),
            "resolved_longitude": (state.get("location_resolution") or {}).get("longitude"),
            "agent_mode": state["agent_mode"], "agent_workflow": state["events"],
            "workflow_status": "COMPLETED", "workflow_current_message": "Shelter matched and beds secured.",
            "workflow_updated_at": now_iso(), "updated_at": now_iso(),
        })
        _emit("complete", "completed", f"Shelter matched: {reservation.get('shelter_name') or 'reservation confirmed'}")
        return {"status": final_status, "needs": state["needs"], "reservation": reservation,
                "matched_shelter": {"shelter_id": reservation["shelter_id"], "name": reservation.get("shelter_name"), "distance_km": match.get("distance_km")},
                "location_resolution": state.get("location_resolution"),
                "agent_mode": state["agent_mode"], "workflow": state["events"]}

    _update_incident_workflow(incident["incident_id"], {
        "status": "UNDER_REVIEW", "needs": state["needs"], "photo_context": state.get("photo_context"),
        "resolved_location": state.get("location_resolution"),
        "resolved_latitude": (state.get("location_resolution") or {}).get("latitude"),
        "resolved_longitude": (state.get("location_resolution") or {}).get("longitude"),
        "agent_mode": state["agent_mode"], "agent_workflow": state["events"],
        "workflow_status": "COMPLETED", "workflow_current_message": "Request saved for response-team review.",
        "workflow_updated_at": now_iso(),
        "allocation_message": (
            str((state.get("location_resolution") or {}).get("location_warning") or "No verified compatible shelter with sufficient available beds was found.")[:500]
        ), "updated_at": now_iso(),
    })
    _emit("complete", "completed", "No immediate match. Your request is saved for response-team review.")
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
    user_id: str = Field(default="", max_length=120)  # overwritten by authenticated principal
    user_name: str = Field(default="", max_length=120)  # overwritten by authenticated principal
    transcript: str = Field(default="", max_length=10000)
    language_code: str = Field(default="auto", max_length=20)
    group_size: int = Field(default=1, ge=1, le=30)
    group_type: str = Field(default="individual", max_length=40)
    medical_need: bool = False
    notes: str = Field(default="", max_length=3000)
    location_hint: str = Field(default="", max_length=300, description="Explicit spoken/transcribed or typed landmark for the person needing help")
    # A one-time GPS snapshot is stored only after an explicit user confirmation.
    reporter_at_incident: bool = False
    incident_lat: Optional[float] = Field(default=None, ge=-90, le=90)
    incident_lng: Optional[float] = Field(default=None, ge=-180, le=180)
    location_accuracy_m: Optional[float] = Field(default=None, ge=0, le=100000)
    location_label: str = Field(default="", max_length=300)
    photo_key: Optional[str] = None
    transcription_job_id: Optional[str] = None
    auto_claim: bool = False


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
    status: Literal["UNDER_REVIEW"]


class VolunteerIncidentAction(BaseModel):
    status: Literal["PICKED_UP", "ARRIVAL_REPORTED"]
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)


class AmenityPulseRequest(BaseModel):
    toilet_working: Optional[bool] = None
    drinking_water: Optional[bool] = None
    blankets_available: Optional[bool] = None
    bathing_facility: Optional[bool] = None
    accessibility_friendly: Optional[bool] = None
    food_status: Optional[Literal["HOT_MEAL_TODAY", "DRY_RATION", "NONE"]] = None
    food_note: Optional[str] = Field(default=None, max_length=240)
    health_hygiene_status: Optional[Literal["CLEAN_BEDDING", "NEEDS_CLEANING", "ILLNESS_RISK"]] = None
    note: str = Field(default="", max_length=1000)


class AmenityIssuePatch(BaseModel):
    status: Literal["IN_PROGRESS", "RESOLVED"]
    resolution_note: str = Field(default="", max_length=1000)
    toilet_working: Optional[bool] = None
    drinking_water: Optional[bool] = None
    blankets_available: Optional[bool] = None
    bathing_facility: Optional[bool] = None
    accessibility_friendly: Optional[bool] = None
    food_status: Optional[Literal["HOT_MEAL_TODAY", "DRY_RATION", "NONE"]] = None
    food_note: Optional[str] = Field(default=None, max_length=240)
    health_hygiene_status: Optional[Literal["CLEAN_BEDDING", "NEEDS_CLEANING", "ILLNESS_RISK"]] = None


class ShelterVerificationPatch(BaseModel):
    verification_status: Literal["VERIFIED_OK", "NEEDS_AUDIT"]
    note: str = Field(default="", max_length=1000)


class WalkInEntryRequest(BaseModel):
    beds: int = Field(default=1, ge=1, le=10)
    display_name: str = Field(default="", max_length=60)
    approx_age: Optional[int] = Field(default=None, ge=0, le=120)
    gender: str = Field(default="", max_length=40)
    home_state: str = Field(default="", max_length=80)
    reason: str = Field(default="", max_length=500)
    safety_flags: list[str] = Field(default_factory=list, max_length=15)
    photo_url: Optional[str] = Field(default=None, max_length=1000)


class WalkInCheckoutRequest(BaseModel):
    note: str = Field(default="", max_length=500)


class HoldReleaseRequest(BaseModel):
    reason: Literal["Moved on", "Already with NGO", "Wrong landmark"]


class MarketplaceCreateRequest(BaseModel):
    shelter_id: Optional[str] = Field(default=None, max_length=150)
    shelter_name: str = Field(min_length=2, max_length=180)
    title: str = Field(min_length=3, max_length=160)
    item_category: Literal["BLANKETS", "FOOD", "MEDICINE", "HYGIENE_KITS", "CLOTHING", "OTHER"]
    quantity: int = Field(ge=1, le=100000)
    description: str = Field(default="", max_length=2000)
    urgency: Literal["LOW", "MEDIUM", "HIGH"] = "MEDIUM"
    requester_phone: str = Field(min_length=7, max_length=30)



def require_operator(principal: dict = Depends(get_current_principal)) -> dict:
    if principal.get("role") not in {"admin", "volunteer"}:
        raise HTTPException(status_code=403, detail="Volunteer or administrator access is required")
    return principal


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "ashrayai-backend",
        "region": AWS_REGION,
        "storage": "aws-s3" if AWS_STORAGE_ENABLED else "local",
        "database": "dynamodb" if AWS_DDB_ENABLED else ("in-memory" if LOCAL_PREVIEW_MODE else "not-configured"),
        "transcription": "groq-whisper" if GROQ_API_KEY else "not-configured",
        "agentic_ai": "strands-groq" if AGENTIC_ENABLED and STRANDS_AVAILABLE and GROQ_API_KEY else "deterministic-fallback",
        "groq_llm_model": GROQ_LLM_MODEL if AGENTIC_ENABLED and STRANDS_AVAILABLE else None,
        "current_weather": "openweather" if OPENWEATHER_API_KEY else "not-configured",
        "cold_wave_alerts": "open-meteo-cached",
        "geocoding": "nominatim" if NOMINATIM_ENABLED else "disabled",
        "authentication": "cognito" if COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID else ("local-preview" if LOCAL_PREVIEW_MODE and not AUTH_REQUIRED else "not-configured"),
        "user_profiles": "dynamodb" if AWS_USERS_ENABLED else ("in-memory" if LOCAL_PREVIEW_MODE else "not-configured"),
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
    """Return demo conditions when explicitly enabled, otherwise live OpenWeather."""
    demo_weather = _read_demo_weather_override()
    if demo_weather and isinstance(demo_weather.get("current_weather"), dict):
        return {**demo_weather["current_weather"], "demo_override": True}
    if DEMO_FIXED_GPS_ENABLED:
        lat, lon = DEMO_FIXED_GPS_LAT, DEMO_FIXED_GPS_LON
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


def _cold_wave_level(minimum_temp: float) -> str:
    if minimum_temp <= 5:
        return "COLD_WAVE_ALERT"
    if minimum_temp <= 8:
        return "COLD_WATCH"
    return "NORMAL"


def _open_meteo_weather_alert() -> dict:
    """Return explicit demo forecast first, otherwise cached real Open-Meteo data."""
    demo_weather = _read_demo_weather_override()
    if demo_weather and isinstance(demo_weather.get("cold_wave_alert"), dict):
        return {**demo_weather["cold_wave_alert"], "demo_override": True, "cache_hit": False, "stale": False}
    now = time.time()
    with _OPEN_METEO_LOCK:
        cached_payload = _OPEN_METEO_CACHE.get("payload")
        cached_at = float(_OPEN_METEO_CACHE.get("cached_at") or 0.0)
        if cached_payload and now - cached_at < WEATHER_ALERT_CACHE_SECONDS:
            return {**cached_payload, "cache_hit": True, "stale": False}

    url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": WEATHER_ALERT_LAT,
        "longitude": WEATHER_ALERT_LON,
        "daily": "temperature_2m_min",
        "forecast_days": 5,
        "timezone": "Asia/Kolkata",
    })
    try:
        request = URLRequest(url, headers={"User-Agent": "AshrayAI/1.0", "Accept": "application/json"}, method="GET")
        with urlopen(request, timeout=8) as response:
            raw = json.loads(response.read().decode("utf-8"))
        daily = raw.get("daily") or {}
        dates = daily.get("time") or []
        values = daily.get("temperature_2m_min") or []
        points = []
        for day, temp in zip(dates, values):
            if temp is None:
                continue
            points.append({"date": str(day), "minimum_temperature_c": float(temp)})
        if not points:
            raise ValueError("Open-Meteo returned no daily minimum temperatures")
        minimum = min(point["minimum_temperature_c"] for point in points)
        level = _cold_wave_level(minimum)
        headline = {
            "COLD_WAVE_ALERT": "Cold-wave conditions expected",
            "COLD_WATCH": "Cold conditions worth monitoring",
            "NORMAL": "No cold-wave alert for the forecast period",
        }[level]
        payload = {
            "provider": "Open-Meteo",
            "location": "New Delhi service area",
            "latitude": WEATHER_ALERT_LAT,
            "longitude": WEATHER_ALERT_LON,
            "forecast_days": points,
            "minimum_temperature_c": minimum,
            "alert_level": level,
            "headline": headline,
            "message": (
                "Prepare overnight bedding, blankets and intake readiness for a possible night-arrival surge."
                if level != "NORMAL" else "Continue routine monitoring of overnight shelter conditions."
            ),
            "fetched_at": now_iso(),
            "cache_ttl_seconds": WEATHER_ALERT_CACHE_SECONDS,
            "cache_hit": False,
            "stale": False,
        }
        with _OPEN_METEO_LOCK:
            _OPEN_METEO_CACHE["cached_at"] = now
            _OPEN_METEO_CACHE["payload"] = payload
        return payload
    except Exception as exc:
        logger.warning("Open-Meteo alert fetch failed: %s", str(exc)[:180])
        # Prefer a previous successful forecast even if it is older than its TTL.
        with _OPEN_METEO_LOCK:
            cached_payload = _OPEN_METEO_CACHE.get("payload")
            cached_at = float(_OPEN_METEO_CACHE.get("cached_at") or 0.0)
        if cached_payload:
            return {**cached_payload, "cache_hit": True, "stale": True, "warning": "Weather provider is unavailable; showing last successful forecast."}
        return {
            "provider": "Open-Meteo", "location": "New Delhi service area",
            "latitude": WEATHER_ALERT_LAT, "longitude": WEATHER_ALERT_LON,
            "forecast_days": [], "minimum_temperature_c": None,
            "alert_level": "UNKNOWN", "headline": "Weather alert temporarily unavailable",
            "message": "Open-Meteo could not be reached. Continue normal field checks and use the latest available local conditions.",
            "fetched_at": None, "cache_ttl_seconds": WEATHER_ALERT_CACHE_SECONDS,
            "cache_hit": False, "stale": True, "warning": "No cached forecast is available."
        }


@app.get("/api/alerts/weather")
def get_cold_wave_weather_alert(principal: dict = Depends(require_operator)):
    return _open_meteo_weather_alert()


@app.get("/api/shelters")
def list_shelters():
    _sweep_expired_holds()
    shelters = _get_shelters()
    return {"items": shelters, "count": len(shelters), "source": "DYNAMODB" if AWS_DDB_ENABLED else "SEEDED_INDICATIVE_DATA"}


@app.get("/api/shelters/{shelter_id}")
def shelter_detail(shelter_id: str):
    _sweep_expired_holds()
    item = _get_shelter(shelter_id)
    if not item:
        raise HTTPException(status_code=404, detail="Shelter not found")
    return item


def _get_stay_record(stay_id: str) -> dict | None:
    if not AWS_DDB_ENABLED:
        raise HTTPException(status_code=503, detail="Persistent AshrayStays DynamoDB storage is required")
    try:
        return _stays_table().get_item(Key={"stay_id": stay_id}, ConsistentRead=True).get("Item")
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not read shelter stay: {exc}")


def _list_amenity_issues() -> list[dict]:
    if AWS_DDB_ENABLED:
        try:
            return _scan_all(AMENITY_ISSUES_TABLE_NAME)
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read amenity issues: {exc}")
    if LOCAL_PREVIEW_MODE:
        with _local_lock:
            return [dict(x) for x in _local_amenity_issues.values()]
    raise HTTPException(status_code=503, detail="Amenity issue storage is not configured")


def _list_audit_logs(limit: int = 100) -> list[dict]:
    if AWS_DDB_ENABLED:
        try:
            rows = _scan_all(AUDIT_TABLE_NAME)
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not read audit logs: {exc}")
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            rows = [dict(x) for x in _local_audit_logs.values()]
    else:
        raise HTTPException(status_code=503, detail="Audit storage is not configured")
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return rows[:max(1, min(limit, 500))]


def _write_audit_event(event_type: str, entity_type: str, entity_id: str, principal: dict, details: dict | None = None) -> dict:
    event = {
        "audit_id": f"AUD-{uuid.uuid4().hex[:12].upper()}",
        "event_type": event_type,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "actor_sub": str(principal.get("user_id", "system")),
        "actor_role": str(principal.get("role", "system")),
        "created_at": now_iso(),
        "details": details or {},
    }
    if AWS_DDB_ENABLED:
        try:
            _audit_table().put_item(Item=_ddb_safe(event), ConditionExpression="attribute_not_exists(audit_id)")
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Could not append audit event")
            raise HTTPException(status_code=503, detail="Audit log write failed; the operation was not recorded") from exc
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            _local_audit_logs[event["audit_id"]] = event
    return event


def _update_table_fields(table, key_name: str, key_value: str, fields: dict) -> None:
    clean = {key: value for key, value in fields.items() if value is not None}
    if not clean:
        return
    names = {f"#f{i}": field for i, field in enumerate(clean)}
    values = {f":v{i}": _ddb_safe(value) for i, value in enumerate(clean.values())}
    expression = "SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(clean)))
    table.update_item(
        Key={key_name: key_value},
        UpdateExpression=expression,
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )


@app.post("/api/shelters/{shelter_id}/amenities")
def update_shelter_amenities(
    shelter_id: str,
    req: AmenityPulseRequest,
    principal: dict = Depends(require_operator),
):
    current = _get_shelter(shelter_id)
    if not current:
        raise HTTPException(status_code=404, detail="Shelter not found")
    updates = req.model_dump(exclude_none=True, exclude={"note"})
    if "food_note" in updates:
        updates["food_note"] = updates["food_note"].strip() or None
        if updates["food_note"] is None:
            updates.pop("food_note")
    if not updates:
        raise HTTPException(status_code=422, detail="Select at least one amenity or food/hygiene status to update")

    merged = {**current, **updates}
    failed_critical = []
    for key in ("toilet_working", "drinking_water", "blankets_available"):
        if merged.get(key) is False:
            failed_critical.append(key)
    if str(merged.get("food_status") or "").upper() == "NONE":
        failed_critical.append("food_status")
    if str(merged.get("health_hygiene_status") or "").upper() == "ILLNESS_RISK":
        failed_critical.append("health_hygiene_status")

    if merged.get("toilet_working") is False and merged.get("drinking_water") is False:
        amenity_status = "OUT_OF_SERVICE"
    elif failed_critical:
        amenity_status = "DEGRADED"
    else:
        amenity_status = "WORKING"

    stamp = now_iso()
    update_fields = {
        **updates,
        "amenity_status": amenity_status,
        "amenity_updated_at": stamp,
        "amenity_updated_by_sub": principal["user_id"],
    }
    try:
        if AWS_DDB_ENABLED:
            _update_table_fields(_shelter_table(), "shelter_id", shelter_id, update_fields)
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live = next((x for x in _SEEDED_SHELTERS if x.get("shelter_id") == shelter_id), None)
                if live is None:
                    raise HTTPException(status_code=404, detail="Shelter not found")
                live.update(update_fields)
        else:
            raise HTTPException(status_code=503, detail="Shelter storage is unavailable")

        issue = None
        if failed_critical:
            now_open = [x for x in _list_amenity_issues() if x.get("shelter_id") == shelter_id and x.get("status") in {"OPEN", "IN_PROGRESS"}]
            issue = next((x for x in now_open if set(x.get("failed_flags", [])) & set(failed_critical)), None)
            if issue:
                issue.update({"failed_flags": sorted(set(issue.get("failed_flags", [])) | set(failed_critical)), "last_reported_at": stamp, "updated_at": stamp, "latest_note": req.note})
                if AWS_DDB_ENABLED:
                    _update_table_fields(_amenity_issues_table(), "issue_id", issue["issue_id"], {k: v for k, v in issue.items() if k not in {"issue_id", "created_at", "shelter_id"}})
                else:
                    with _local_lock:
                        _local_amenity_issues[issue["issue_id"]] = issue
            else:
                issue = {
                    "issue_id": f"AMI-{uuid.uuid4().hex[:10].upper()}",
                    "issue_type": "AMENITY_ISSUE", "shelter_id": shelter_id,
                    "shelter_name": current.get("name"), "failed_flags": failed_critical,
                    "amenity_status": amenity_status, "status": "OPEN",
                    "reported_by_sub": principal["user_id"], "reported_by_role": principal["role"],
                    "note": req.note, "created_at": stamp, "updated_at": stamp,
                }
                if AWS_DDB_ENABLED:
                    _amenity_issues_table().put_item(Item=_ddb_safe(issue), ConditionExpression="attribute_not_exists(issue_id)")
                else:
                    with _local_lock:
                        _local_amenity_issues[issue["issue_id"]] = issue
        _write_audit_event("AMENITY_PULSE_UPDATED", "SHELTER", shelter_id, principal, {"changes": updates, "amenity_status": amenity_status, "issue_id": (issue or {}).get("issue_id"), "failed_flags": failed_critical, "note": req.note})
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        logger.exception("Amenity pulse failed for %s", shelter_id)
        raise HTTPException(status_code=503, detail=f"Could not save amenity pulse: {exc}") from exc
    return {"shelter_id": shelter_id, "amenity_status": amenity_status, "amenity_updated_at": stamp, "failed_critical_flags": failed_critical, "crowding": _normalise_shelter({**merged, **update_fields})["crowding_level"], "issue": issue}


@app.get("/api/admin/amenity-issues")
def get_admin_amenity_issues(status: str = Query(default="OPEN"), principal: dict = Depends(require_admin)):
    rows = _list_amenity_issues()
    if status.upper() != "ALL":
        rows = [x for x in rows if x.get("status") == status.upper()]
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return {"items": rows, "count": len(rows)}


@app.patch("/api/admin/amenity-issues/{issue_id}")
def patch_admin_amenity_issue(issue_id: str, req: AmenityIssuePatch, principal: dict = Depends(require_admin)):
    rows = _list_amenity_issues()
    issue = next((dict(x) for x in rows if x.get("issue_id") == issue_id), None)
    if not issue:
        raise HTTPException(status_code=404, detail="Amenity issue not found")
    if issue.get("status") == "RESOLVED" and req.status != "RESOLVED":
        raise HTTPException(status_code=409, detail="A resolved issue cannot be reopened through this action")
    if req.status == "RESOLVED":
        missing_restorations = []
        for flag in issue.get("failed_flags", []):
            if flag in {"food_status"}:
                restored = req.food_status in {"HOT_MEAL_TODAY", "DRY_RATION"}
            elif flag == "health_hygiene_status":
                restored = req.health_hygiene_status == "CLEAN_BEDDING"
            else:
                restored = getattr(req, flag, None) is True
            if not restored:
                missing_restorations.append(flag)
        if missing_restorations:
            raise HTTPException(status_code=422, detail="Confirm every failed amenity is restored before resolving: " + ", ".join(missing_restorations))
    stamp = now_iso()
    update_fields = {"status": req.status, "updated_at": stamp, "resolution_note": req.resolution_note}
    if req.status == "IN_PROGRESS":
        update_fields["assigned_to_sub"] = principal["user_id"]
        update_fields["started_at"] = stamp
    else:
        update_fields["resolved_at"] = stamp
        update_fields["resolved_by_sub"] = principal["user_id"]
    updates_to_shelter = req.model_dump(exclude_none=True, exclude={"status", "resolution_note"})
    if "food_note" in updates_to_shelter:
        updates_to_shelter["food_note"] = updates_to_shelter["food_note"].strip() or None
        if updates_to_shelter["food_note"] is None:
            updates_to_shelter.pop("food_note")
    try:
        if AWS_DDB_ENABLED:
            _update_table_fields(_amenity_issues_table(), "issue_id", issue_id, update_fields)
        else:
            with _local_lock:
                _local_amenity_issues[issue_id].update(update_fields)
        if req.status == "RESOLVED":
            shelter = _get_shelter(str(issue["shelter_id"]))
            if shelter:
                merged = {**shelter, **updates_to_shelter}
                flags = [merged.get(k) for k in ("toilet_working", "drinking_water", "blankets_available")]
                has_food_issue = str(merged.get("food_status") or "").upper() == "NONE"
                has_hygiene_issue = str(merged.get("health_hygiene_status") or "").upper() == "ILLNESS_RISK"
                amenity_status = "OUT_OF_SERVICE" if flags[0] is False and flags[1] is False else "DEGRADED" if any(v is False for v in flags) or has_food_issue or has_hygiene_issue else "WORKING"
                shelter_fields = {**updates_to_shelter, "last_verified_at": stamp, "amenity_updated_at": stamp, "amenity_updated_by_sub": principal["user_id"], "amenity_status": amenity_status}
                if AWS_DDB_ENABLED:
                    _update_table_fields(_shelter_table(), "shelter_id", str(issue["shelter_id"]), shelter_fields)
                else:
                    with _local_lock:
                        for live in _SEEDED_SHELTERS:
                            if live.get("shelter_id") == issue["shelter_id"]:
                                live.update(shelter_fields)
                update_fields["shelter_amenity_status"] = amenity_status
        _write_audit_event("AMENITY_ISSUE_UPDATED", "AMENITY_ISSUE", issue_id, principal, update_fields)
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not update amenity issue: {exc}") from exc
    return {"issue_id": issue_id, **update_fields}


@app.patch("/api/admin/shelters/{shelter_id}/verification")
def patch_shelter_verification(shelter_id: str, req: ShelterVerificationPatch, principal: dict = Depends(require_admin)):
    current = _get_shelter(shelter_id)
    if not current:
        raise HTTPException(status_code=404, detail="Shelter not found")
    stamp = now_iso()
    fields = {
        "verification_status": req.verification_status,
        "verified": req.verification_status == "VERIFIED_OK",
        "last_verified_at": stamp,
        "verification_updated_by_sub": principal["user_id"],
        "verification_note": req.note,
    }
    if fields["verified"]:
        fields["field_verified_at"] = stamp
    if AWS_DDB_ENABLED:
        _update_table_fields(_shelter_table(), "shelter_id", shelter_id, fields)
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            for live in _SEEDED_SHELTERS:
                if live.get("shelter_id") == shelter_id:
                    live.update(fields)
    else:
        raise HTTPException(status_code=503, detail="Shelter storage is unavailable")
    _write_audit_event("SHELTER_VERIFICATION_UPDATED", "SHELTER", shelter_id, principal, fields)
    return {"shelter_id": shelter_id, **fields}


@app.get("/api/admin/audit-logs")
def get_admin_audit_logs(limit: int = Query(default=100, ge=1, le=500), principal: dict = Depends(require_admin)):
    rows = _list_audit_logs(limit)
    return {"items": rows, "count": len(rows)}


def _timeline_actor(actor_sub: str | None, actor_role: str | None, profiles: dict[str, dict]) -> tuple[str, str]:
    profile = profiles.get(str(actor_sub or ""), {}) if actor_sub else {}
    role = str(profile.get("role") or actor_role or "operator").lower()
    if role not in {"admin", "volunteer", "agent", "system", "citizen", "operator"}:
        role = "operator"
    name = str(profile.get("display_name") or profile.get("name") or "").strip()
    # Do not use emails, phone numbers, Cognito subjects, or IDs as names.
    has_contact_or_id = bool(re.search(r"@|\d{7,}|[0-9a-f]{8}-[0-9a-f-]{20,}", name, re.IGNORECASE))
    if not name or has_contact_or_id or (actor_sub and name == str(actor_sub)):
        name = {"admin": "Administrator", "volunteer": "Volunteer", "agent": "AshrayAI allocation", "system": "AshrayAI system", "citizen": "Citizen"}.get(role, "Operator")
    return name[:80], role


def _timeline_delta(value: Any) -> dict | None:
    if not isinstance(value, dict):
        return None
    clean = {}
    for field in ("available_beds", "occupied_beds", "reserved_beds"):
        try:
            clean[field] = int(value.get(field, 0) or 0)
        except (TypeError, ValueError):
            clean[field] = 0
    return clean if any(clean.values()) else None


def _timeline_basis(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    clean = []
    for entry in value[:10]:
        text = str(entry).strip()
        # User-specific safety flags can include sensitive health/protection data.
        if not text or text.lower().startswith("safety flags considered:"):
            continue
        clean.append(text[:220])
    return clean


def _timeline_sources() -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    if AWS_DDB_ENABLED:
        return (
            _scan_all(AUDIT_TABLE_NAME, consistent_read=True),
            _scan_all(STAYS_TABLE_NAME, consistent_read=True),
            _scan_all(INCIDENTS_TABLE_NAME, consistent_read=True),
            _scan_all(RESERVATIONS_TABLE_NAME, consistent_read=True),
        )
    if LOCAL_PREVIEW_MODE:
        with _local_lock:
            return (
                [dict(x) for x in _local_audit_logs.values()],
                [dict(x) for x in _local_stays.values()],
                [dict(x) for x in _local_incidents.values()],
                [dict(x) for x in _local_reservations.values()],
            )
    raise HTTPException(status_code=503, detail="Audit timeline requires configured DynamoDB storage")


@app.get("/api/shelters/{shelter_id}/timeline")
def get_shelter_timeline(
    shelter_id: str,
    limit: int = Query(default=80, ge=1, le=200),
    principal: dict = Depends(require_operator),
):
    """Return a zero-PII chronological shelter triage and handoff audit feed.

    Only operational labels, operator display names/roles, safe routing basis,
    timestamps, and aggregate bed deltas are returned. Raw source records are
    never passed through to the frontend.
    """
    shelter = _get_shelter(shelter_id)
    if not shelter:
        raise HTTPException(status_code=404, detail="Shelter not found")
    try:
        audit_rows, stays, incidents, reservations = _timeline_sources()
        profiles = _all_user_profiles() if (AWS_USERS_ENABLED or LOCAL_PREVIEW_MODE) else {}
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=503, detail="Could not assemble shelter timeline") from exc

    shelter_name = str(shelter.get("name") or shelter_id)
    events: list[dict] = []

    def add_event(*, timestamp: str | None, event_type: str, title: str, summary: str = "",
                  actor_sub: str | None = None, actor_role: str | None = None,
                  actor_label: str | None = None, source: str | None = None,
                  bed_delta: dict | None = None, selection_basis: list[str] | None = None,
                  reason: str | None = None):
        if not timestamp:
            return
        if actor_label:
            actor_name, role = actor_label, str(actor_role or "agent").lower()
        else:
            actor_name, role = _timeline_actor(actor_sub, actor_role, profiles)
        events.append({
            "event_type": str(event_type)[:60], "title": str(title)[:100],
            "summary": str(summary)[:260], "timestamp": str(timestamp),
            "actor_name": actor_name, "actor_role": role,
            "shelter_id": shelter_id, "shelter_name": shelter_name,
            "source": source if source in {"AUTO_FULL_CAPACITY", "MANUAL"} else None,
            "bed_delta": _timeline_delta(bed_delta),
            "selection_basis": _timeline_basis(selection_basis),
            "reason": str(reason)[:180] if reason in {"Moved on", "Already with NGO", "Wrong landmark"} else None,
        })

    # Walk-in stays: don't include any guest fields or guest identifiers.
    for stay in stays:
        if str(stay.get("shelter_id") or "") != shelter_id:
            continue
        beds = int(stay.get("beds", 1) or 1)
        add_event(
            timestamp=stay.get("checked_in_at") or stay.get("created_at"),
            event_type="WALKIN_CHECKED_IN", title="Walk-in guest checked in",
            summary=f"{beds} bed(s) moved from available to occupied.",
            actor_sub=stay.get("recorded_by_sub"), actor_role=stay.get("recorded_by_role"),
            actor_label=None if stay.get("recorded_by_sub") else (
                str(stay.get("recorded_by_name") or "Operator")[:80] if "@" not in str(stay.get("recorded_by_name") or "") else "Operator"
            ),
            bed_delta={"available_beds": -beds, "occupied_beds": beds, "reserved_beds": 0},
        )
        if str(stay.get("status") or "").upper() == "CHECKED_OUT" and stay.get("checked_out_at"):
            add_event(
                timestamp=stay.get("checked_out_at"), event_type="WALKIN_CHECKED_OUT",
                title="Walk-in guest checked out", summary=f"{beds} bed(s) returned to availability.",
                actor_sub=stay.get("checked_out_by_sub"), actor_role=stay.get("checked_out_by_role"),
                bed_delta={"available_beds": beds, "occupied_beds": -beds, "reserved_beds": 0},
            )

    # Source keys let us use the durable audit row when present and avoid
    # duplicate timeline entries when transaction timestamps differ by milliseconds.
    audit_event_keys = {
        (str(row.get("event_type") or ""), str(row.get("entity_id") or ""))
        for row in audit_rows
    }
    incident_transfer_ids: set[str] = set()

    # Incident routing decisions and overflow handoffs.
    for incident in incidents:
        incident_shelter = str(incident.get("shelter_id") or "")
        matched_shelter = str(incident.get("matched_shelter_id") or "")
        destination_shelter = str(incident.get("destination_shelter_id") or "")
        is_overflow_relevant = incident.get("incident_type") == "OVERFLOW_SOS" and shelter_id in {incident_shelter, destination_shelter}
        is_routing_relevant = shelter_id in {incident_shelter, matched_shelter}
        if not (is_overflow_relevant or is_routing_relevant):
            # Newly emitted agent events include details.shelter_id; older rows may
            # identify the selected shelter only by the shelter name.
            found_basis = False
            for wf in incident.get("agent_workflow") or []:
                details = wf.get("details") or {}
                if str(details.get("shelter_id") or "") == shelter_id:
                    found_basis = True
                    break
            if not found_basis:
                continue
        # Preserve the candidate shortlist as an explainable record, including
        # why this shelter was considered or why another option was ultimately used.
        for wf in incident.get("agent_workflow") or []:
            if wf.get("step") != "shelter_search" or wf.get("status") != "completed":
                continue
            details = wf.get("details") if isinstance(wf.get("details"), dict) else {}
            candidate = next((row for row in (details.get("shortlist") or [])
                              if isinstance(row, dict) and str(row.get("shelter_id") or "") == shelter_id), None)
            if not candidate:
                continue
            selected_id = str(incident.get("matched_shelter_id") or "")
            if selected_id == shelter_id:
                outcome = "This shelter was selected for the reservation."
            elif selected_id:
                outcome = "This shelter was evaluated, but another compatible shelter was selected."
            else:
                outcome = "This shelter was evaluated; no automatic reservation was completed and the request remained under review."
            basis = []
            if candidate.get("available_beds") is not None:
                basis.append(f"Free beds at evaluation: {int(candidate.get('available_beds') or 0)}")
            if candidate.get("distance_km") is not None:
                basis.append(f"Distance from resolved incident area: {float(candidate.get('distance_km')):.1f} km")
            if candidate.get("occupancy_pct") is not None:
                basis.append(f"Occupancy at evaluation: {float(candidate.get('occupancy_pct') or 0):.0f}%")
            if candidate.get("crowding_level"):
                basis.append(f"Crowding: {str(candidate.get('crowding_level'))[:40]}")
            if candidate.get("health_hygiene_status"):
                basis.append(f"Hygiene: {str(candidate.get('health_hygiene_status'))[:60]}")
            if candidate.get("food_status"):
                basis.append(f"Food: {str(candidate.get('food_status'))[:60]}")
            if candidate.get("amenity_status"):
                basis.append(f"Amenities: {str(candidate.get('amenity_status'))[:60]}")
            if candidate.get("requires_operator_review"):
                basis.append("Operator review required before allocation")
            add_event(
                timestamp=wf.get("timestamp"), event_type="AGENT_CANDIDATE_EVALUATED",
                title="Shelter evaluated during AI triage",
                summary=outcome,
                actor_label="AshrayAI allocation", actor_role="agent",
                selection_basis=basis,
            )

        if incident.get("incident_type") == "OVERFLOW_SOS":
            raised_sub = incident.get("raised_by_sub") or incident.get("created_by_sub")
            source_name = "Automatic overflow SOS dispatched" if incident.get("source") == "AUTO_FULL_CAPACITY" else "Manual overflow SOS dispatched"
            if incident_shelter == shelter_id:
                add_event(
                    timestamp=incident.get("created_at"), event_type="OVERFLOW_SOS_DISPATCHED",
                    title=source_name,
                    summary=f"Overflow handoff opened for {int(incident.get('guest_count', 1) or 1)} guest(s).",
                    actor_sub=raised_sub, actor_role=incident.get("created_by_role"),
                    source=incident.get("source"),
                )
            if str(incident.get("status") or "").upper() == "TRANSFER_ACCEPTED" and incident.get("accepted_at"):
                incident_transfer_ids.add(str(incident.get("incident_id") or ""))
                accepted_sub = incident.get("accepted_by_sub")
                if destination_shelter == shelter_id:
                    beds = int(incident.get("guest_count", 1) or 1)
                    add_event(
                        timestamp=incident.get("accepted_at"), event_type="OVERFLOW_TRANSFER_ACCEPTED",
                        title="Overflow transfer accepted",
                        summary=f"Receiving shelter held {beds} bed(s) for the transfer.",
                        actor_sub=accepted_sub, actor_role=incident.get("accepted_by_role") or "volunteer",
                        bed_delta={"available_beds": -beds, "occupied_beds": 0, "reserved_beds": beds},
                        source=incident.get("source"),
                    )
                elif incident_shelter == shelter_id:
                    add_event(
                        timestamp=incident.get("accepted_at"), event_type="OVERFLOW_TRANSFER_ACCEPTED",
                        title="Transfer accepted by receiving shelter",
                        summary="A receiving volunteer accepted the overflow handoff.",
                        actor_sub=accepted_sub, actor_role=incident.get("accepted_by_role") or "volunteer", source=incident.get("source"),
                    )

        # Only show explainability records tied to this shelter; never transcript,
        # user profile details, location coordinates or model-private reasoning.
        for wf in incident.get("agent_workflow") or []:
            details = wf.get("details") or {}
            if str(details.get("shelter_id") or "") != shelter_id:
                continue
            basis = _timeline_basis(details.get("selection_basis"))
            if not basis:
                continue
            add_event(
                timestamp=wf.get("timestamp"), event_type="AGENT_ROUTING_DECISION",
                title="Agent shelter selection basis",
                summary="Shelter matched using operational availability, distance and facility checks.",
                actor_label="AshrayAI allocation", actor_role="agent",
                selection_basis=basis,
            )

    # Reservations create the initial hold; audit rows cover operator transitions.
    for reservation in reservations:
        if str(reservation.get("shelter_id") or "") != shelter_id:
            continue
        beds = int(reservation.get("beds_requested", 1) or 1)
        add_event(
            timestamp=reservation.get("created_at"), event_type="RESERVATION_HELD",
            title="Shelter beds temporarily reserved",
            summary=f"{beds} bed(s) moved from available to reserved.",
            actor_label="AshrayAI allocation", actor_role="agent",
            bed_delta={"available_beds": -beds, "occupied_beds": 0, "reserved_beds": beds},
        )
        if reservation.get("arrival_reported_at"):
            add_event(timestamp=reservation.get("arrival_reported_at"), event_type="ARRIVAL_REPORTED",
                      title="Arrival reported", summary="Citizen arrival was reported; physical check-in is pending.",
                      actor_label="Citizen arrival", actor_role="citizen")
        reservation_id = str(reservation.get("reservation_id") or "")
        if reservation.get("status") in {"CHECKED_IN", "CHECKED_OUT", "COMPLETED"} and reservation.get("checked_in_at"):
            # Use reservation state only as a fallback when the corresponding audit
            # row is absent. Audit timestamps can differ slightly from transaction time.
            if ("RESERVATION_CHECKED_IN", reservation_id) not in audit_event_keys:
                add_event(timestamp=reservation.get("checked_in_at"), event_type="RESERVATION_CHECKED_IN",
                          title="Physical check-in confirmed", summary=f"{beds} reserved bed(s) moved to occupied.",
                          actor_sub=reservation.get("checked_in_by_sub"), actor_role=reservation.get("checked_in_by_role"),
                          bed_delta={"available_beds": 0, "occupied_beds": beds, "reserved_beds": -beds})
        if reservation.get("status") == "CHECKED_OUT" and reservation.get("checked_out_at"):
            if ("RESERVATION_CHECKED_OUT", reservation_id) not in audit_event_keys:
                add_event(timestamp=reservation.get("checked_out_at"), event_type="RESERVATION_CHECKED_OUT",
                          title="Reservation guest checked out", summary=f"{beds} occupied bed(s) returned to availability.",
                          actor_sub=reservation.get("checked_out_by_sub"), actor_role="operator",
                          bed_delta={"available_beds": beds, "occupied_beds": -beds, "reserved_beds": 0})
        elif reservation.get("status") in {"CANCELLED", "EXPIRED"} and reservation.get("updated_at"):
            add_event(timestamp=reservation.get("updated_at"), event_type=f"RESERVATION_{reservation.get('status')}",
                      title=f"Reservation hold {str(reservation.get('status')).lower()}",
                      summary=f"{beds} reserved bed(s) returned to availability.",
                      actor_label="AshrayAI reservation service", actor_role="system",
                      bed_delta={"available_beds": beds, "occupied_beds": 0, "reserved_beds": -beds})

    # Audit trail supplies operator attribution for check-outs, transfers and admin actions.
    for audit in audit_rows:
        details = audit.get("details") if isinstance(audit.get("details"), dict) else {}
        related_shelters = {
            str(details.get("shelter_id") or ""), str(details.get("source_shelter_id") or ""),
            str(details.get("destination_shelter_id") or ""),
        }
        if audit.get("entity_type") == "SHELTER":
            related_shelters.add(str(audit.get("entity_id") or ""))
        if shelter_id not in related_shelters:
            continue
        event_type = str(audit.get("event_type") or "OPERATOR_EVENT")
        if event_type in {"WALKIN_CHECKED_IN", "WALKIN_CHECKED_OUT"}:
            continue  # sourced from AshrayStays with explicit timestamps/attribution
        if event_type == "OVERFLOW_SOS_RAISED":
            continue  # sourced from AshrayIncidents (contains source + originator)
        if event_type == "OVERFLOW_TRANSFER_ACCEPTED" and str(audit.get("entity_id") or "") in incident_transfer_ids:
            continue  # incident state is authoritative for accepted transfers
        title_map = {
            "OVERFLOW_SOS_AUTO_DISPATCHED": "Automatic overflow SOS dispatched",
            "OVERFLOW_TRANSFER_ACCEPTED": "Overflow transfer accepted",
            "RESERVATION_CHECKED_IN": "Physical check-in confirmed",
            "RESERVATION_CHECKED_OUT": "Reservation guest checked out",
            "RESERVATION_HOLD_RELEASED_NOT_FOUND": "Reservation hold released",
            "SHELTER_CONTACT_UPDATED": "Shelter duty contact updated",
            "SHELTER_VERIFICATION_UPDATED": "Shelter verification updated",
            "AMENITY_PULSE_UPDATED": "Shelter amenity status updated",
            "AMENITY_ISSUE_UPDATED": "Amenity issue updated",
        }
        if event_type not in title_map:
            continue
        if event_type == "OVERFLOW_SOS_AUTO_DISPATCHED":
            # SOS creation record already supplies the event; avoid a duplicate card.
            continue
        source = details.get("source") if event_type.startswith("OVERFLOW") else None
        delta = details.get("bed_delta")
        if event_type == "OVERFLOW_TRANSFER_ACCEPTED" and str(details.get("source_shelter_id") or "") == shelter_id:
            delta = None  # beds are held at the destination, not the source shelter
        if event_type == "RESERVATION_CHECKED_IN" and not delta:
            beds = int(details.get("beds", 1) or 1)
            delta = {"available_beds": 0, "occupied_beds": beds, "reserved_beds": -beds}
        add_event(
            timestamp=audit.get("created_at"), event_type=event_type,
            title=title_map[event_type], summary={
                "OVERFLOW_TRANSFER_ACCEPTED": "A receiving volunteer accepted the overflow handoff.",
                "RESERVATION_CHECKED_IN": "Reserved beds converted to occupied beds.",
                "RESERVATION_CHECKED_OUT": "Occupied beds returned to availability.",
                "RESERVATION_HOLD_RELEASED_NOT_FOUND": "The reservation hold was released.",
                "SHELTER_CONTACT_UPDATED": "An operator saved the shelter's duty contact record.",
                "SHELTER_VERIFICATION_UPDATED": "An operator changed shelter verification status.",
                "AMENITY_PULSE_UPDATED": "An operator updated shelter amenity conditions.",
                "AMENITY_ISSUE_UPDATED": "An operator updated an amenity issue.",
            }[event_type],
            actor_sub=audit.get("actor_sub"), actor_role=audit.get("actor_role"),
            bed_delta=delta, source=source,
            reason=details.get("reason"),
        )

    events.sort(key=lambda event: event["timestamp"])
    selected_events = events[-limit:]
    return {"shelter_id": shelter_id, "shelter_name": shelter_name,
            "items": selected_events, "count": len(events), "privacy": "OPERATIONAL_FIELDS_ONLY"}


@app.get("/api/incidents/{incident_id}/timeline")
def get_incident_timeline(
    incident_id: str,
    limit: int = Query(default=80, ge=1, le=200),
    principal: dict = Depends(require_operator),
):
    """Request-focused sanitized timeline, including incidents not yet matched to a shelter."""
    incident = _get_incident_record(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # When a shelter is already linked, reuse the cross-table shelter timeline.
    related_shelter_id = str(incident.get("matched_shelter_id") or incident.get("shelter_id") or "")
    if related_shelter_id and _get_shelter(related_shelter_id):
        return get_shelter_timeline(related_shelter_id, limit, principal)

    events: list[dict] = []
    def add_safe_event(timestamp: str | None, event_type: str, title: str, summary: str,
                       actor_label: str = "AshrayAI allocation", actor_role: str = "agent",
                       shelter_id: str | None = None, shelter_name: str | None = None,
                       selection_basis: list[str] | None = None):
        if not timestamp:
            return
        events.append({
            "event_type": event_type, "title": title, "summary": summary,
            "timestamp": str(timestamp), "actor_name": actor_label,
            "actor_role": actor_role, "shelter_id": shelter_id,
            "shelter_name": shelter_name, "source": None,
            "bed_delta": None, "selection_basis": _timeline_basis(selection_basis),
            "reason": None,
        })

    add_safe_event(
        incident.get("created_at"), "INCIDENT_RECEIVED", "Emergency request received",
        "The request entered AshrayAI's response workflow.", "Citizen report", "citizen",
    )
    safe_steps = {
        "intake": ("Request intake", "Request details were received and checked."),
        "triage": ("Needs triaged", "The allocation workflow structured the operational requirements."),
        "location_resolution": ("Incident area resolved", "The service resolved a search area using the permitted location source."),
        "shelter_search": ("Shelter shortlist evaluated", "Compatible shelter options were assessed using availability and operational conditions."),
        "sanitation_check": ("Shelter safety check", "The candidate's sanitation and verification state was checked."),
        "reservation": ("Reservation step", "The allocation workflow attempted to secure beds."),
        "agent_fallback": ("Fallback routing used", "The assisted matching path was unavailable; verified shelter rules were used."),
        "complete": ("Triage outcome recorded", "The request workflow reached an outcome or was routed for operator review."),
    }
    for wf in incident.get("agent_workflow") or []:
        step = str(wf.get("step") or "")
        status = str(wf.get("status") or "").lower()
        if step not in safe_steps or status not in {"completed", "blocked", "fallback", "failed", "in_progress"}:
            continue
        title, summary = safe_steps[step]
        if status == "blocked":
            summary = "The requested step could not proceed; the request remains eligible for operator review."
        elif status == "fallback":
            summary = safe_steps[step][1]
        elif status in {"failed", "in_progress"}:
            summary = "The workflow recorded this step for operational follow-up."
        details = wf.get("details") if isinstance(wf.get("details"), dict) else {}
        shortlist = details.get("shortlist") if isinstance(details.get("shortlist"), list) else []
        # For unmatched incidents, include safe candidate labels and objective facts,
        # not the raw workflow message or any citizen-submitted text.
        if step == "shelter_search" and shortlist:
            for candidate in shortlist[:GROQ_MAX_CANDIDATES_TO_AGENT]:
                if not isinstance(candidate, dict):
                    continue
                basis = []
                if candidate.get("available_beds") is not None:
                    basis.append(f"Free beds at evaluation: {int(candidate.get('available_beds') or 0)}")
                if candidate.get("distance_km") is not None:
                    basis.append(f"Distance from resolved incident area: {float(candidate.get('distance_km')):.1f} km")
                if candidate.get("occupancy_pct") is not None:
                    basis.append(f"Occupancy at evaluation: {float(candidate.get('occupancy_pct') or 0):.0f}%")
                if candidate.get("crowding_level"):
                    basis.append(f"Crowding: {str(candidate.get('crowding_level'))[:40]}")
                if candidate.get("health_hygiene_status"):
                    basis.append(f"Hygiene: {str(candidate.get('health_hygiene_status'))[:60]}")
                if candidate.get("food_status"):
                    basis.append(f"Food: {str(candidate.get('food_status'))[:60]}")
                if candidate.get("amenity_status"):
                    basis.append(f"Amenities: {str(candidate.get('amenity_status'))[:60]}")
                add_safe_event(
                    wf.get("timestamp"), "AGENT_CANDIDATE_EVALUATED",
                    "Shelter considered by allocation agent",
                    "This shelter was considered as part of the compatibility shortlist; final suitability still depends on verification and live capacity.",
                    shelter_id=str(candidate.get("shelter_id") or "") or None,
                    shelter_name=str(candidate.get("name") or "Shelter")[:100],
                    selection_basis=basis,
                )
        else:
            add_safe_event(wf.get("timestamp"), f"AGENT_{step.upper()}", title, summary)

    final_status = str(incident.get("status") or "UNDER_REVIEW").upper()
    outcome_summary = {
        "RESERVED": "A shelter reservation was created.",
        "UNDER_REVIEW": "No automatic shelter reservation was completed; operator review is required.",
        "CHECKED_IN": "Physical shelter check-in was confirmed.",
        "COMPLETED": "The response workflow was completed.",
    }.get(final_status, "The request is awaiting the next operational action.")
    if incident.get("updated_at"):
        add_safe_event(incident.get("updated_at"), "INCIDENT_STATUS", f"Current outcome: {final_status.replace('_', ' ').title()}", outcome_summary, "AshrayAI system", "system")
    events.sort(key=lambda event: event["timestamp"])
    return {"items": events[-limit:], "count": len(events), "incident_status": final_status,
            "privacy": "OPERATIONAL_FIELDS_ONLY"}


@app.post("/api/shelters/{shelter_id}/register-entry", status_code=201)
def register_walkin_entry(shelter_id: str, req: WalkInEntryRequest, principal: dict = Depends(require_operator)):
    shelter = _get_shelter(shelter_id)
    if not shelter:
        raise HTTPException(status_code=404, detail="Shelter not found")
    available_snapshot = int(shelter.get("available_beds", 0) or 0)
    urgency_override = available_snapshot < req.beds
    stay_id = f"STY-{uuid.uuid4().hex[:12].upper()}"
    stamp = now_iso()
    stay = {
        "stay_id": stay_id, "shelter_id": shelter_id, "shelter_name": shelter.get("name"),
        "source": "WALKIN_REGISTER", "status": "CHECKED_IN",
        "display_name": req.display_name.strip() or f"Walk-in #{stay_id[-4:]}",
        "approx_age": req.approx_age, "gender": req.gender.strip(), "home_state": req.home_state.strip(),
        "reason": req.reason.strip(), "safety_flags": req.safety_flags,
        "photo_url": req.photo_url, "beds": req.beds,
        "recorded_by_sub": principal["user_id"], "recorded_by_role": principal["role"],
        "recorded_by_name": principal.get("name") or principal.get("username") or principal.get("email") or "Volunteer",
        "checked_in_at": stamp, "created_at": stamp, "updated_at": stamp,
        "checkin_warning": "OVERCROWDED" if urgency_override else None,
        "audit_note": "URGENCY_OVERRIDE: accepted despite insufficient available beds" if urgency_override else "",
    }
    try:
        if AWS_DDB_ENABLED:
            next_available = max(0, available_snapshot - req.beds)
            _ddb_client.transact_write_items(TransactItems=[
                {"Update": {
                    "TableName": SHELTERS_TABLE_NAME, "Key": {"shelter_id": {"S": shelter_id}},
                    "UpdateExpression": "SET available_beds = :next_available, occupied_beds = if_not_exists(occupied_beds, :zero) + :beds, updated_at = :now",
                    "ConditionExpression": "attribute_exists(shelter_id) AND available_beds = :observed_available",
                    "ExpressionAttributeValues": {":beds": {"N": str(req.beds)}, ":zero": {"N": "0"}, ":now": {"S": stamp}, ":observed_available": {"N": str(available_snapshot)}, ":next_available": {"N": str(next_available)}},
                }},
                {"Put": {"TableName": STAYS_TABLE_NAME, "Item": _serialize_item(stay), "ConditionExpression": "attribute_not_exists(stay_id)"}},
            ])
        else:
            raise HTTPException(status_code=503, detail="Persistent AshrayStays DynamoDB storage is required; local in-memory check-ins are disabled")
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=409, detail="Could not register walk-in; refresh bed availability and retry") from exc

    # The inventory/stay transaction has committed. An audit append failure must
    # not hide that success or prevent the required overflow handoff dispatch;
    # the timeline can reconstruct the check-in from AshrayStays as a fallback.
    checkin_audit_warning = None
    try:
        _write_audit_event("WALKIN_CHECKED_IN", "STAY", stay_id, principal, {
            "shelter_id": shelter_id, "beds": req.beds,
            "urgency_override": urgency_override, "warning": stay.get("checkin_warning"),
            "bed_delta": {"available_beds": -req.beds, "occupied_beds": req.beds, "reserved_beds": 0},
        })
    except HTTPException as exc:
        checkin_audit_warning = exc.detail
        logger.exception("Walk-in check-in committed but its audit append failed for %s", stay_id)

    # A full-capacity/urgency override automatically broadcasts one deduplicated
    # overflow handoff. The stay transaction remains committed even if dispatch
    # itself is unavailable; the response clearly reports that state.
    auto_sos = None
    if urgency_override or max(0, available_snapshot - req.beds) == 0 or int(shelter.get("available_beds", 0) or 0) == 0 or bool(shelter.get("is_full")):
        auto_sos = _dispatch_auto_overflow_sos(
            shelter=shelter, guest_count=req.beds, principal=principal,
            latitude=shelter.get("latitude"), longitude=shelter.get("longitude"),
        )
    return {**stay, "overflow_sos": auto_sos, "audit_warning": checkin_audit_warning}



class ShelterContactUpdate(BaseModel):
    contact_phone: str = Field(min_length=7, max_length=30)
    contact_name: str = Field(default="", max_length=100)


class OverflowSOSRequest(BaseModel):
    shelter_id: str = Field(min_length=1, max_length=150)
    guest_count: int = Field(default=1, ge=1, le=50)
    destination_shelter_id: str | None = Field(default=None, max_length=150)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    note: str = Field(default="", max_length=500)


class OverflowAcceptRequest(BaseModel):
    destination_shelter_id: str = Field(min_length=1, max_length=150)


def _shelter_contact_uncached(shelter: dict) -> dict:
    """Return separate duty and volunteer contacts, retaining placeholder metadata."""
    try:
        profiles = _all_user_profiles() if AWS_USERS_ENABLED or LOCAL_PREVIEW_MODE else {}
    except HTTPException:
        profiles = {}

    shelter_id = str(shelter.get("shelter_id") or "")
    volunteers = []
    for profile in profiles.values():
        if str(profile.get("role", "")).lower() != "volunteer":
            continue
        if profile.get("is_active") is False or str(profile.get("status", "ACTIVE")).upper() in {"DISABLED", "INACTIVE"}:
            continue
        assigned_ids = {str(profile.get("assigned_shelter_id") or ""), str(profile.get("home_shelter_id") or "")}
        if shelter_id in assigned_ids:
            volunteers.append(profile)

    volunteers.sort(key=lambda p: str(p.get("updated_at") or p.get("last_active_at") or ""), reverse=True)
    volunteer = next((p for p in volunteers if p.get("phone") or p.get("phone_number") or p.get("mobile")), None)
    if not volunteer and (AWS_DDB_ENABLED or LOCAL_PREVIEW_MODE):
        try:
            stays = [r for r in (_scan_all(STAYS_TABLE_NAME) if AWS_DDB_ENABLED else list(_local_stays.values()))
                     if str(r.get("shelter_id")) == shelter_id]
            stays.sort(key=lambda r: str(r.get("checked_in_at") or ""), reverse=True)
            recent_sub = next((r.get("recorded_by_sub") for r in stays if r.get("recorded_by_sub")), None)
            recent = profiles.get(str(recent_sub or ""), {})
            if str(recent.get("role", "")).lower() == "volunteer" and (recent.get("phone") or recent.get("phone_number") or recent.get("mobile")):
                volunteer = recent
        except (BotoCoreError, ClientError):
            pass

    assigned_phone = str((volunteer or {}).get("phone") or (volunteer or {}).get("phone_number") or (volunteer or {}).get("mobile") or "").strip()
    volunteer_phone = assigned_phone or str(shelter.get("volunteer_phone") or "").strip() or None
    duty_phone = str(shelter.get("contact_phone") or shelter.get("caretaker_phone") or "").strip() or None
    return {
        "contact_name": shelter.get("contact_name") or shelter.get("caretaker_name") or "Shelter duty contact",
        "contact_phone": duty_phone,
        "contact_phone_placeholder": bool(shelter.get("contact_phone_placeholder", False)),
        "volunteer_name": ((volunteer or {}).get("display_name") or (volunteer or {}).get("name") or (volunteer or {}).get("email") or shelter.get("volunteer_name") or "Assigned volunteer"),
        "volunteer_phone": volunteer_phone,
        "volunteer_phone_placeholder": (False if assigned_phone else bool(shelter.get("volunteer_phone_placeholder", False))),
        "volunteer_contact_source": "ASSIGNED_VOLUNTEER" if assigned_phone else ("SHELTER_FALLBACK" if volunteer_phone else "UNASSIGNED"),
        "contact_source": "SHELTER" if duty_phone else "UNASSIGNED",
        "contact_message": "Demo placeholder number; not callable" if shelter.get("contact_phone_placeholder") else (None if duty_phone else "No shelter duty phone assigned"),
    }


_SHELTER_CONTACT_CACHE: dict[str, tuple[float, dict]] = {}
_SHELTER_CONTACT_CACHE_LOCK = threading.Lock()


def _shelter_contact(shelter: dict) -> dict:
    shelter_id = str(shelter.get("shelter_id") or "")
    now = time.time()
    with _SHELTER_CONTACT_CACHE_LOCK:
        cached = _SHELTER_CONTACT_CACHE.get(shelter_id)
        if cached and cached[0] > now:
            return dict(cached[1])
    result = _shelter_contact_uncached(shelter)
    with _SHELTER_CONTACT_CACHE_LOCK:
        _SHELTER_CONTACT_CACHE[shelter_id] = (now + 60, dict(result))
    return result


def _dispatch_auto_overflow_sos(
    *, shelter: dict, guest_count: int, principal: dict,
    latitude: float | None = None, longitude: float | None = None,
) -> dict:
    """Create one AUTO_FULL_CAPACITY SOS per shelter cooldown window.

    DynamoDB's conditional PutItem makes retries in the same cooldown bucket
    idempotent. A strongly consistent scan also honours a rolling cooldown
    across bucket boundaries. The originator is retained in raised_by_sub and
    filtered from that operator's incoming feed.
    """
    shelter_id = str(shelter.get("shelter_id") or "")
    if not shelter_id:
        return {"dispatched": False, "reason": "Missing shelter identifier"}
    now_dt = datetime.now(timezone.utc)
    stamp = now_dt.isoformat()
    cutoff = (now_dt - timedelta(minutes=OVERFLOW_SOS_COOLDOWN_MINUTES)).isoformat()
    try:
        if AWS_DDB_ENABLED:
            existing_rows = [row for row in _scan_all(INCIDENTS_TABLE_NAME, consistent_read=True)
                             if row.get("incident_type") == "OVERFLOW_SOS"
                             and row.get("source") == "AUTO_FULL_CAPACITY"
                             and str(row.get("shelter_id") or "") == shelter_id
                             and str(row.get("created_at") or "") >= cutoff]
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                existing_rows = [dict(row) for row in _local_incidents.values()
                                 if row.get("incident_type") == "OVERFLOW_SOS"
                                 and row.get("source") == "AUTO_FULL_CAPACITY"
                                 and str(row.get("shelter_id") or "") == shelter_id
                                 and str(row.get("created_at") or "") >= cutoff]
        else:
            return {"dispatched": False, "reason": "Incident storage is not configured"}
        if existing_rows:
            latest = max(existing_rows, key=lambda row: str(row.get("created_at") or ""))
            return {"dispatched": False, "deduplicated": True,
                    "incident_id": latest.get("incident_id"),
                    "message": "An automatic overflow SOS is already active within the cooldown window."}

        window = int(now_dt.timestamp() // (OVERFLOW_SOS_COOLDOWN_MINUTES * 60))
        digest = hashlib.sha256(f"{shelter_id}:{window}".encode("utf-8")).hexdigest()[:16].upper()
        incident_id = f"OVRA-{digest}"
        item = {
            "incident_id": incident_id, "incident_type": "OVERFLOW_SOS", "status": "OPEN",
            "workflow_status": "AWAITING_TRANSFER", "shelter_id": shelter_id,
            "shelter_name": shelter.get("name"), "guest_count": max(1, int(guest_count or 1)),
            "source": "AUTO_FULL_CAPACITY", "raised_by_sub": str(principal.get("user_id") or ""),
            "created_by_sub": str(principal.get("user_id") or ""),
            "created_by_role": str(principal.get("role") or "volunteer"),
            "latitude": latitude if latitude is not None else shelter.get("latitude"),
            "longitude": longitude if longitude is not None else shelter.get("longitude"),
            "note": "Automatic overflow dispatch after a full-capacity check-in override.",
            "contact": _shelter_contact(shelter), "created_at": stamp, "updated_at": stamp,
            "cooldown_minutes": OVERFLOW_SOS_COOLDOWN_MINUTES,
        }
        if AWS_DDB_ENABLED:
            try:
                # The shelter-row cooldown marker and incident are committed in one
                # DynamoDB transaction. This closes the scan-then-put race, including
                # concurrent retries that straddle two cooldown bucket boundaries.
                _ddb_client.transact_write_items(TransactItems=[
                    {"Update": {
                        "TableName": SHELTERS_TABLE_NAME,
                        "Key": {"shelter_id": {"S": shelter_id}},
                        "UpdateExpression": "SET last_auto_overflow_sos_at = :stamp, last_auto_overflow_sos_id = :incident_id",
                        "ConditionExpression": "attribute_exists(shelter_id) AND (attribute_not_exists(last_auto_overflow_sos_at) OR last_auto_overflow_sos_at <= :cutoff)",
                        "ExpressionAttributeValues": {
                            ":stamp": {"S": stamp}, ":incident_id": {"S": incident_id}, ":cutoff": {"S": cutoff},
                        },
                    }},
                    {"Put": {
                        "TableName": INCIDENTS_TABLE_NAME,
                        "Item": _serialize_item(item),
                        "ConditionExpression": "attribute_not_exists(incident_id)",
                    }},
                ])
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in {"TransactionCanceledException", "ConditionalCheckFailedException"}:
                    current_shelter = _shelter_table().get_item(
                        Key={"shelter_id": shelter_id}, ConsistentRead=True
                    ).get("Item") or {}
                    last_at = str(current_shelter.get("last_auto_overflow_sos_at") or "")
                    last_id = str(current_shelter.get("last_auto_overflow_sos_id") or "")
                    if last_at >= cutoff and last_id:
                        return {"dispatched": False, "deduplicated": True, "incident_id": last_id,
                                "message": "An automatic overflow SOS is already active within the cooldown window."}
                    existing = _incident_table().get_item(
                        Key={"incident_id": incident_id}, ConsistentRead=True
                    ).get("Item") or {}
                    if existing:
                        return {"dispatched": False, "deduplicated": True, "incident_id": incident_id,
                                "message": "An automatic overflow SOS was already dispatched for this cooldown window."}
                raise
        else:
            with _local_lock:
                if incident_id in _local_incidents:
                    return {"dispatched": False, "deduplicated": True, "incident_id": incident_id}
                _local_incidents[incident_id] = item

        audit_error = None
        try:
            _write_audit_event("OVERFLOW_SOS_AUTO_DISPATCHED", "INCIDENT", incident_id, principal, {
                "shelter_id": shelter_id, "source": "AUTO_FULL_CAPACITY",
                "guest_count": item["guest_count"], "cooldown_minutes": OVERFLOW_SOS_COOLDOWN_MINUTES,
            })
        except HTTPException as exc:
            audit_error = exc.detail
            logger.exception("Automatic overflow SOS was created but its audit event could not be appended")
        return {"dispatched": True, "incident_id": incident_id, "source": "AUTO_FULL_CAPACITY",
                "audit_recorded": audit_error is None, "audit_warning": audit_error,
                "message": "Automatic overflow SOS dispatched to nearby volunteers."}
    except (BotoCoreError, ClientError, HTTPException) as exc:
        logger.exception("Automatic overflow SOS dispatch failed for shelter %s", shelter_id)
        return {"dispatched": False, "reason": "Automatic SOS dispatch failed; notify the control room manually.",
                "error_type": type(exc).__name__}


@app.patch("/api/shelters/{shelter_id}/contact")
def update_shelter_contact(shelter_id: str, req: ShelterContactUpdate, principal: dict = Depends(require_operator)):
    shelter = _get_shelter(shelter_id)
    if not shelter:
        raise HTTPException(status_code=404, detail="Shelter not found")
    fields = {"contact_phone": req.contact_phone.strip(), "contact_name": req.contact_name.strip(), "contact_phone_placeholder": False, "contact_verified_at": now_iso(), "contact_verified_by_sub": principal["user_id"]}
    if AWS_DDB_ENABLED:
        _update_table_fields(_shelter_table(), "shelter_id", shelter_id, fields)
    elif LOCAL_PREVIEW_MODE:
        target = next((x for x in _SEEDED_SHELTERS if x.get("shelter_id") == shelter_id), None)
        if target: target.update(fields)
    else:
        raise HTTPException(status_code=503, detail="Shelter storage is not configured")
    with _SHELTER_CONTACT_CACHE_LOCK:
        _SHELTER_CONTACT_CACHE.pop(shelter_id, None)
    _write_audit_event("SHELTER_CONTACT_UPDATED", "SHELTER", shelter_id, principal, {"contact_name": fields["contact_name"]})
    return {**fields, "shelter_id": shelter_id}


@app.get("/api/shelters/{shelter_id}/contact")
def get_shelter_contact(shelter_id: str):
    shelter = _get_shelter(shelter_id)
    if not shelter: raise HTTPException(status_code=404, detail="Shelter not found")
    return _shelter_contact(shelter)


@app.get("/api/volunteer/stays")
@app.get("/api/stays")
def volunteer_my_stays(principal: dict = Depends(require_operator)):
    if not AWS_DDB_ENABLED:
        raise HTTPException(status_code=503, detail="Persistent AshrayStays DynamoDB storage is required")
    rows = [r for r in _scan_all(STAYS_TABLE_NAME, consistent_read=True) if r.get("recorded_by_sub") == principal["user_id"]]
    # Include Citizen-request reservations physically checked in by this volunteer.
    for reservation in _scan_all(RESERVATIONS_TABLE_NAME, consistent_read=True):
        if reservation.get("checked_in_by_sub") != principal["user_id"]:
            continue
        if reservation.get("status") not in {"CHECKED_IN", "COMPLETED", "CHECKED_OUT"}:
            continue
        reservation_id = str(reservation.get("reservation_id") or "")
        if not reservation_id:
            continue
        rows.append({
            "stay_id": reservation_id, "reservation_id": reservation_id,
            "source": "RESERVATION", "shelter_id": reservation.get("shelter_id"),
            "shelter_name": reservation.get("shelter_name"),
            "display_name": reservation.get("user_name") or "Citizen emergency request",
            "beds": int(reservation.get("beds_requested", 1) or 1),
            "status": reservation.get("status"),
            "checked_in_at": reservation.get("checked_in_at"),
            "checked_out_at": reservation.get("checked_out_at"),
            "recorded_by_sub": reservation.get("checked_in_by_sub"),
            "recorded_by_role": reservation.get("checked_in_by_role"),
            "recorded_by_name": reservation.get("checked_in_by_name"),
        })
    rows.sort(key=lambda r: r.get("checked_in_at", ""), reverse=True)
    return {"items": rows, "count": len(rows)}


@app.post("/api/volunteer/overflow-sos", status_code=201)
def create_overflow_sos(req: OverflowSOSRequest, principal: dict = Depends(require_operator)):
    shelter = _get_shelter(req.shelter_id)
    if not shelter: raise HTTPException(status_code=404, detail="Shelter not found")
    incident_id = f"OVR-{uuid.uuid4().hex[:12].upper()}"
    stamp = now_iso()
    sos_latitude = DEMO_FIXED_GPS_LAT if DEMO_FIXED_GPS_ENABLED else req.latitude
    sos_longitude = DEMO_FIXED_GPS_LON if DEMO_FIXED_GPS_ENABLED else req.longitude
    item = {"incident_id": incident_id, "incident_type": "OVERFLOW_SOS", "status": "OPEN",
            "workflow_status": "AWAITING_TRANSFER", "shelter_id": req.shelter_id,
            "shelter_name": shelter.get("name"), "guest_count": req.guest_count,
            "destination_shelter_id": req.destination_shelter_id, "latitude": sos_latitude, "longitude": sos_longitude, "note": req.note,
            "source": "MANUAL", "created_by_sub": principal["user_id"], "raised_by_sub": principal["user_id"], "created_by_role": principal["role"],
            "contact": _shelter_contact(shelter), "created_at": stamp, "updated_at": stamp}
    if AWS_DDB_ENABLED:
        _incident_table().put_item(Item=_ddb_safe(item), ConditionExpression="attribute_not_exists(incident_id)")
    elif LOCAL_PREVIEW_MODE:
        with _local_lock: _local_incidents[incident_id] = item
    else: raise HTTPException(status_code=503, detail="Incident storage is not configured")
    _write_audit_event("OVERFLOW_SOS_RAISED", "INCIDENT", incident_id, principal, {"shelter_id": req.shelter_id, "guest_count": req.guest_count, "source": "MANUAL"})
    return item


@app.get("/api/volunteer/overflow-sos")
def list_overflow_sos(latitude: float | None = Query(default=None, ge=-90, le=90), longitude: float | None = Query(default=None, ge=-180, le=180), principal: dict = Depends(require_operator)):
    if DEMO_FIXED_GPS_ENABLED:
        latitude, longitude = DEMO_FIXED_GPS_LAT, DEMO_FIXED_GPS_LON
    if AWS_DDB_ENABLED:
        rows = [r for r in _scan_all(INCIDENTS_TABLE_NAME, consistent_read=True)
                if r.get("incident_type") == "OVERFLOW_SOS" and r.get("status") == "OPEN"
                and str(r.get("raised_by_sub") or r.get("created_by_sub") or "") != str(principal["user_id"])]
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            rows = [dict(r) for r in _local_incidents.values()
                    if r.get("incident_type") == "OVERFLOW_SOS" and r.get("status") == "OPEN"
                    and str(r.get("raised_by_sub") or r.get("created_by_sub") or "") != str(principal["user_id"])]
    else:
        raise HTTPException(status_code=503, detail="Incident storage is not configured")
    for row in rows:
        if latitude is not None and longitude is not None and row.get("latitude") is not None and row.get("longitude") is not None:
            row["distance_from_volunteer_km"] = round(_haversine_km(latitude, longitude, float(row["latitude"]), float(row["longitude"])), 2)
    if latitude is not None and longitude is not None:
        rows = [r for r in rows if r.get("distance_from_volunteer_km") is None or r["distance_from_volunteer_km"] <= VOLUNTEER_REQUEST_RADIUS_KM]
        rows.sort(key=lambda r: (r.get("distance_from_volunteer_km") is None, r.get("distance_from_volunteer_km", 999999), r.get("created_at", "")))
    else:
        rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    for row in rows:
        source = _get_shelter(str(row.get("shelter_id") or ""))
        if source:
            row["source_contact"] = _shelter_contact(source)
        target = _get_shelter(str(row.get("destination_shelter_id") or "")) if row.get("destination_shelter_id") else None
        if target:
            row["destination_contact"] = _shelter_contact(target)
    return {"items": rows, "count": len(rows)}


@app.post("/api/volunteer/overflow-sos/{incident_id}/accept")
def accept_overflow_transfer(incident_id: str, req: OverflowAcceptRequest, principal: dict = Depends(require_operator)):
    if AWS_DDB_ENABLED:
        sos = _incident_table().get_item(Key={"incident_id": incident_id}, ConsistentRead=True).get("Item")
    else:
        sos = _local_incidents.get(incident_id)
    if not sos or sos.get("incident_type") != "OVERFLOW_SOS": raise HTTPException(status_code=404, detail="Overflow SOS not found")
    target_id = str(req.destination_shelter_id or "")
    if not target_id: raise HTTPException(status_code=422, detail="Select a receiving shelter first")
    target_shelter = _get_shelter(target_id)
    if not target_shelter: raise HTTPException(status_code=404, detail="Receiving shelter not found")
    beds = int(sos.get("guest_count", 1))
    stamp = now_iso()
    if AWS_DDB_ENABLED:
        try:
            _ddb_client.transact_write_items(TransactItems=[
                {"Update": {"TableName": SHELTERS_TABLE_NAME, "Key": {"shelter_id": {"S": target_id}},
                    "UpdateExpression": "SET available_beds = available_beds - :beds, reserved_beds = if_not_exists(reserved_beds, :zero) + :beds, updated_at = :now",
                    "ConditionExpression": "attribute_exists(shelter_id) AND available_beds >= :beds",
                    "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":zero": {"N": "0"}, ":now": {"S": stamp}}}},
                {"Update": {"TableName": INCIDENTS_TABLE_NAME, "Key": {"incident_id": {"S": incident_id}},
                    "UpdateExpression": "SET #status = :accepted, accepted_by_sub = :actor, accepted_by_role = :actor_role, accepted_at = :now, destination_shelter_id = :destination, updated_at = :now",
                    "ConditionExpression": "#status = :open",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":accepted": {"S": "TRANSFER_ACCEPTED"}, ":open": {"S": "OPEN"}, ":actor": {"S": principal["user_id"]}, ":actor_role": {"S": str(principal.get("role") or "operator")}, ":destination": {"S": target_id}, ":now": {"S": stamp}}}}
            ])
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=409, detail="Transfer could not be accepted; receiving beds may no longer be available") from exc
    else:
        raise HTTPException(status_code=503, detail="Atomic transfer acceptance requires DynamoDB")
    _write_audit_event("OVERFLOW_TRANSFER_ACCEPTED", "INCIDENT", incident_id, principal, {
        "shelter_id": target_id, "source_shelter_id": sos.get("shelter_id"),
        "destination_shelter_id": target_id, "beds_held": beds,
        "bed_delta": {"available_beds": -beds, "occupied_beds": 0, "reserved_beds": beds},
    })
    return {"incident_id": incident_id, "status": "TRANSFER_ACCEPTED", "beds_held": beds}


def _enrich_stay_attribution(rows: list[dict]) -> list[dict]:
    try:
        profiles = _all_user_profiles() if AWS_USERS_ENABLED or LOCAL_PREVIEW_MODE else {}
    except HTTPException:
        profiles = {}
    for row in rows:
        profile = profiles.get(str(row.get("recorded_by_sub") or ""), {})
        row["recorded_by_name"] = profile.get("display_name") or profile.get("name") or row.get("recorded_by_name")
        row["recorded_by_email"] = profile.get("email") or row.get("recorded_by_email")
        row["recorded_by_role"] = profile.get("role") or row.get("recorded_by_role") or "operator"
    return rows


@app.get("/api/shelters/{shelter_id}/stays")
def list_shelter_stays(shelter_id: str, status: str = Query(default="CHECKED_IN"), principal: dict = Depends(require_operator)):
    if not _get_shelter(shelter_id):
        raise HTTPException(status_code=404, detail="Shelter not found")
    if not AWS_DDB_ENABLED:
        raise HTTPException(status_code=503, detail="Persistent AshrayStays DynamoDB storage is required")
    try:
        rows = [x for x in _scan_all(STAYS_TABLE_NAME, consistent_read=True) if x.get("shelter_id") == shelter_id]
        # Reservation-backed Citizen requests must appear in the same shelter
        # roster as volunteer walk-ins once physical check-in is confirmed.
        reservations = [x for x in _scan_all(RESERVATIONS_TABLE_NAME, consistent_read=True)
                        if str(x.get("shelter_id") or "") == shelter_id]
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not read shelter register: {exc}") from exc
    for reservation in reservations:
        reservation_status = str(reservation.get("status") or "")
        if reservation_status not in {"CHECKED_IN", "COMPLETED", "CHECKED_OUT"}:
            continue
        reservation_id = str(reservation.get("reservation_id") or "")
        if not reservation_id:
            continue
        rows.append({
            "stay_id": reservation_id, "reservation_id": reservation_id,
            "source": "RESERVATION", "shelter_id": shelter_id,
            "shelter_name": reservation.get("shelter_name") or _get_shelter(shelter_id).get("name"),
            "display_name": reservation.get("user_name") or "Citizen emergency request",
            "beds": int(reservation.get("beds_requested", 1) or 1),
            "status": reservation_status,
            "checked_in_at": reservation.get("checked_in_at"),
            "checked_out_at": reservation.get("checked_out_at"),
            "recorded_by_sub": reservation.get("checked_in_by_sub"),
            "recorded_by_role": reservation.get("checked_in_by_role"),
            "recorded_by_name": reservation.get("checked_in_by_name"),
        })
    if status.upper() != "ALL":
        rows = [x for x in rows if x.get("status") == status.upper()]
    rows.sort(key=lambda x: x.get("checked_in_at", ""), reverse=True)
    rows = _enrich_stay_attribution(rows)
    return {"items": rows, "count": len(rows)}


@app.post("/api/shelters/{shelter_id}/stays/{stay_id}/check-out")
def checkout_walkin_stay(shelter_id: str, stay_id: str, req: WalkInCheckoutRequest, principal: dict = Depends(require_operator)):
    stay = _get_stay_record(stay_id)
    if not stay or stay.get("shelter_id") != shelter_id:
        raise HTTPException(status_code=404, detail="Walk-in stay not found at this shelter")
    if stay.get("status") != "CHECKED_IN":
        raise HTTPException(status_code=409, detail="This stay is not currently checked in")
    beds = int(stay.get("beds", 1))
    stamp = now_iso()
    try:
        if AWS_DDB_ENABLED:
            _ddb_client.transact_write_items(TransactItems=[
                {"Update": {
                    "TableName": SHELTERS_TABLE_NAME, "Key": {"shelter_id": {"S": shelter_id}},
                    "UpdateExpression": "SET occupied_beds = occupied_beds - :beds, available_beds = available_beds + :beds, updated_at = :now",
                    "ConditionExpression": "attribute_exists(shelter_id) AND occupied_beds >= :beds",
                    "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":now": {"S": stamp}},
                }},
                {"Update": {
                    "TableName": STAYS_TABLE_NAME, "Key": {"stay_id": {"S": stay_id}},
                    "UpdateExpression": "SET #status = :out, checked_out_at = :now, checked_out_by_sub = :actor, checkout_note = :note, updated_at = :now",
                    "ConditionExpression": "#status = :in",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":out": {"S": "CHECKED_OUT"}, ":in": {"S": "CHECKED_IN"}, ":now": {"S": stamp}, ":actor": {"S": principal["user_id"]}, ":note": {"S": req.note}},
                }},
            ])
        else:
            raise HTTPException(status_code=503, detail="Persistent AshrayStays DynamoDB storage is required")
        _write_audit_event("WALKIN_CHECKED_OUT", "STAY", stay_id, principal, {
            "shelter_id": shelter_id, "beds": beds,
            "bed_delta": {"available_beds": beds, "occupied_beds": -beds, "reserved_beds": 0},
        })
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=409, detail="Could not check out this stay; verify current occupancy") from exc
    return {"stay_id": stay_id, "status": "CHECKED_OUT", "beds_released": beds}


def _list_stays_for_shelter(shelter_id: str) -> list[dict]:
    if not AWS_DDB_ENABLED:
        raise HTTPException(status_code=503, detail="Persistent AshrayStays DynamoDB storage is required")
    try:
        rows = [row for row in _scan_all(STAYS_TABLE_NAME, consistent_read=True) if row.get("shelter_id") == shelter_id]
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not read shelter stays: {exc}") from exc
    return sorted(rows, key=lambda row: row.get("checked_in_at") or row.get("created_at") or "", reverse=True)


@app.get("/api/admin/shelters/{shelter_id}/stays")
def admin_shelter_stays(shelter_id: str, status: str = Query(default="ALL"), principal: dict = Depends(require_admin)):
    if not _get_shelter(shelter_id):
        raise HTTPException(status_code=404, detail="Shelter not found")
    rows = _list_stays_for_shelter(shelter_id)
    if status.upper() != "ALL":
        rows = [row for row in rows if str(row.get("status", "")).upper() == status.upper()]
    rows = _enrich_stay_attribution(rows)
    return {"items": rows, "count": len(rows)}


@app.get("/api/admin/shelters/{shelter_id}/stays/export")
def export_admin_shelter_stays(
    shelter_id: str,
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    principal: dict = Depends(require_admin),
):
    shelter = _get_shelter(shelter_id)
    if not shelter:
        raise HTTPException(status_code=404, detail="Shelter not found")
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=422, detail="from_date must be on or before to_date")
    rows = _list_stays_for_shelter(shelter_id)
    def in_range(row: dict) -> bool:
        stamp = str(row.get("checked_in_at") or row.get("created_at") or "")
        day = stamp[:10]
        if not day:
            return False
        return (from_date is None or day >= from_date.isoformat()) and (to_date is None or day <= to_date.isoformat())
    rows = [row for row in rows if in_range(row)]
    output = io.StringIO(newline="")
    columns = ["stay_id", "shelter_id", "shelter_name", "source", "status", "display_name", "approx_age", "gender", "home_state", "reason", "safety_flags", "beds", "recorded_by_sub", "recorded_by_role", "checked_in_at", "checked_out_at", "checkout_note"]
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        item = dict(row)
        item["safety_flags"] = "; ".join(item.get("safety_flags") or [])
        writer.writerow({key: item.get(key, "") for key in columns})
    filename = re.sub(r"[^A-Za-z0-9_-]+", "-", shelter_id).strip("-") or "shelter"
    _write_audit_event("SHELTER_STAYS_EXPORTED", "SHELTER", shelter_id, principal, {"row_count": len(rows), "from_date": from_date.isoformat() if from_date else None, "to_date": to_date.isoformat() if to_date else None})
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="ashray-{filename}-stays.csv"', "Cache-Control": "no-store"},
    )


@app.get("/api/marketplace")
def list_marketplace_requests(
    q: str = Query(default="", max_length=160),
    category: str = Query(default="ALL", max_length=30),
    status: str = Query(default="OPEN", max_length=20),
    principal: dict = Depends(get_current_principal),
):
    if AWS_DDB_ENABLED:
        try:
            rows = _scan_all(MARKETPLACE_TABLE_NAME)
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not load marketplace requests: {exc}") from exc
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            rows = [dict(row) for row in _local_marketplace_requests.values()]
    else:
        raise HTTPException(status_code=503, detail="Marketplace storage is not configured")
    query = q.strip().casefold()
    if query:
        rows = [row for row in rows if query in " ".join(str(row.get(key) or "") for key in ("title", "shelter_name", "description", "requester_name", "item_category")).casefold()]
    if category.upper() != "ALL":
        rows = [row for row in rows if str(row.get("item_category", "")).upper() == category.upper()]
    if status.upper() != "ALL":
        rows = [row for row in rows if str(row.get("status", "OPEN")).upper() == status.upper()]
    rows.sort(key=lambda row: (row.get("urgency") == "HIGH", row.get("created_at", "")), reverse=True)
    return {"items": rows, "count": len(rows)}


@app.post("/api/marketplace", status_code=201)
def create_marketplace_request(req: MarketplaceCreateRequest, principal: dict = Depends(require_operator)):
    profile = _read_user_profile(principal)
    phone = re.sub(r"\s+", " ", req.requester_phone).strip()
    if len(re.sub(r"\D", "", phone)) < 7:
        raise HTTPException(status_code=422, detail="Enter a valid contact phone number for donor verification")
    shelter_name = req.shelter_name.strip()
    if req.shelter_id:
        shelter = _get_shelter(req.shelter_id)
        if not shelter:
            raise HTTPException(status_code=404, detail="Selected shelter was not found")
        shelter_name = shelter.get("name") or shelter_name
    claims = principal.get("claims") or {}
    item = {
        "request_id": f"MKT-{uuid.uuid4().hex[:12].upper()}",
        "shelter_id": req.shelter_id,
        "shelter_name": shelter_name,
        "title": req.title.strip(),
        "item_category": req.item_category,
        "quantity": req.quantity,
        "description": req.description.strip(),
        "urgency": req.urgency,
        "status": "OPEN",
        "requester_name": profile.get("display_name") or principal.get("name") or str(profile.get("email") or "AshrayAI operator"),
        "requester_email": profile.get("email") or principal.get("email") or "",
        "requester_email_verified": bool(profile.get("email_verified") or claims.get("email_verified", False)),
        "requester_phone": phone,
        "requester_sub": principal["user_id"],
        "requester_role": principal.get("role", "volunteer"),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    try:
        if AWS_DDB_ENABLED:
            _marketplace_table().put_item(Item=_ddb_safe(item), ConditionExpression="attribute_not_exists(request_id)")
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                _local_marketplace_requests[item["request_id"]] = item
        else:
            raise HTTPException(status_code=503, detail="Marketplace storage is not configured")
        _write_audit_event("MARKETPLACE_REQUEST_CREATED", "MARKETPLACE_REQUEST", item["request_id"], principal, {"shelter_id": item.get("shelter_id"), "category": item["item_category"], "quantity": item["quantity"]})
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        logger.exception("Marketplace request creation failed")
        raise HTTPException(status_code=503, detail="Could not save marketplace request") from exc
    return item


@app.post("/api/marketplace/{request_id}/resolve")
def resolve_marketplace_request(request_id: str, principal: dict = Depends(require_operator)):
    if AWS_DDB_ENABLED:
        try:
            item = _marketplace_table().get_item(Key={"request_id": request_id}, ConsistentRead=True).get("Item")
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail="Could not read marketplace request") from exc
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            item = dict(_local_marketplace_requests.get(request_id) or {}) or None
    else:
        raise HTTPException(status_code=503, detail="Marketplace storage is not configured")
    if not item:
        raise HTTPException(status_code=404, detail="Marketplace request not found")
    if principal.get("role") != "admin" and item.get("requester_sub") != principal.get("user_id"):
        raise HTTPException(status_code=403, detail="Only the creating volunteer or an administrator can resolve this request")
    if item.get("status") != "OPEN":
        raise HTTPException(status_code=409, detail="This marketplace request is already resolved")
    stamp = now_iso()
    try:
        if AWS_DDB_ENABLED:
            _marketplace_table().update_item(
                Key={"request_id": request_id},
                UpdateExpression="SET #status = :resolved, updated_at = :now, resolved_at = :now, resolved_by_sub = :actor",
                ConditionExpression="#status = :open",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={":resolved": "RESOLVED", ":open": "OPEN", ":now": stamp, ":actor": principal["user_id"]},
            )
        else:
            with _local_lock:
                item.update({"status": "RESOLVED", "updated_at": stamp, "resolved_at": stamp, "resolved_by_sub": principal["user_id"]})
                _local_marketplace_requests[request_id] = item
        _write_audit_event("MARKETPLACE_REQUEST_RESOLVED", "MARKETPLACE_REQUEST", request_id, principal, {"shelter_id": item.get("shelter_id")})
    except (BotoCoreError, ClientError) as exc:
        if isinstance(exc, ClientError) and exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise HTTPException(status_code=409, detail="This request was resolved by another operator") from exc
        raise HTTPException(status_code=503, detail="Could not resolve marketplace request") from exc
    return {"request_id": request_id, "status": "RESOLVED", "resolved_at": stamp}


@app.post("/api/volunteer/reservations/{reservation_id}/not-found")
def volunteer_release_hold_not_found(reservation_id: str, req: HoldReleaseRequest, principal: dict = Depends(require_volunteer)):
    reservation = _get_reservation_record(reservation_id)
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if reservation.get("volunteer_id") != principal["user_id"]:
        raise HTTPException(status_code=403, detail="Only the assigned volunteer can release this hold")
    if reservation.get("status") not in {"RESERVED", "RESCUE_ASSIGNED", "PICKED_UP"}:
        raise HTTPException(status_code=409, detail="Only an active unoccupied hold can be released")
    beds = int(reservation.get("beds_requested", 1))
    shelter_id = str(reservation.get("shelter_id"))
    incident_id = reservation.get("incident_id")
    stamp = now_iso()
    try:
        if AWS_DDB_ENABLED:
            ops = [
                {"Update": {
                    "TableName": SHELTERS_TABLE_NAME, "Key": {"shelter_id": {"S": shelter_id}},
                    "UpdateExpression": "SET reserved_beds = reserved_beds - :beds, available_beds = available_beds + :beds, updated_at = :now",
                    "ConditionExpression": "reserved_beds >= :beds",
                    "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":now": {"S": stamp}},
                }},
                {"Update": {
                    "TableName": RESERVATIONS_TABLE_NAME, "Key": {"reservation_id": {"S": reservation_id}},
                    "UpdateExpression": "SET #status = :not_found, not_found_reason = :reason, released_at = :now, updated_at = :now",
                    "ConditionExpression": "#status IN (:reserved, :assigned, :picked) AND volunteer_id = :volunteer",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":not_found": {"S": "NOT_FOUND"}, ":reason": {"S": req.reason}, ":now": {"S": stamp}, ":reserved": {"S": "RESERVED"}, ":assigned": {"S": "RESCUE_ASSIGNED"}, ":picked": {"S": "PICKED_UP"}, ":volunteer": {"S": principal["user_id"]}},
                }},
            ]
            if incident_id:
                ops.append({"Update": {
                    "TableName": INCIDENTS_TABLE_NAME, "Key": {"incident_id": {"S": str(incident_id)}},
                    "UpdateExpression": "SET #status = :not_found, not_found_reason = :reason, updated_at = :now",
                    "ConditionExpression": "#status IN (:reserved, :assigned, :picked) AND volunteer_id = :volunteer",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":not_found": {"S": "NOT_FOUND"}, ":reason": {"S": req.reason}, ":now": {"S": stamp}, ":reserved": {"S": "RESERVED"}, ":assigned": {"S": "RESCUE_ASSIGNED"}, ":picked": {"S": "PICKED_UP"}, ":volunteer": {"S": principal["user_id"]}},
                }})
            _ddb_client.transact_write_items(TransactItems=ops)
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live_res = _local_reservations.get(reservation_id)
                live_shelter = next((x for x in _SEEDED_SHELTERS if x.get("shelter_id") == shelter_id), None)
                live_inc = _local_incidents.get(str(incident_id)) if incident_id else None
                if not live_res or live_res.get("status") not in {"RESERVED", "RESCUE_ASSIGNED", "PICKED_UP"} or live_res.get("volunteer_id") != principal["user_id"] or not live_shelter or int(live_shelter.get("reserved_beds", 0)) < beds:
                    raise HTTPException(status_code=409, detail="Hold changed; refresh the queue")
                live_shelter["reserved_beds"] -= beds
                live_shelter["available_beds"] += beds
                live_res.update({"status": "NOT_FOUND", "not_found_reason": req.reason, "released_at": stamp, "updated_at": stamp})
                if live_inc:
                    live_inc.update({"status": "NOT_FOUND", "not_found_reason": req.reason, "updated_at": stamp})
        else:
            raise HTTPException(status_code=503, detail="Reservation storage is unavailable")
        _write_audit_event("RESERVATION_HOLD_RELEASED_NOT_FOUND", "RESERVATION", reservation_id, principal, {
            "shelter_id": shelter_id, "beds": beds, "reason": req.reason,
            "bed_delta": {"available_beds": beds, "occupied_beds": 0, "reserved_beds": -beds},
        })
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=409, detail="Could not release hold; it may have changed or expired") from exc
    return {"reservation_id": reservation_id, "status": "NOT_FOUND", "released_beds": beds, "reason": req.reason}


def _auto_claim_created_incident(incident: dict, reservation: dict) -> dict:
    """Attach a pre-claimed volunteer-created incident to its newly-created reservation."""
    if incident.get("requester_role") != "volunteer" or not incident.get("auto_claim"):
        return incident
    incident_id = str(incident["incident_id"])
    reservation_id = str(reservation["reservation_id"])
    volunteer_id = str(incident["user_id"])
    volunteer_name = str(incident.get("user_name") or "Volunteer")
    stamp = now_iso()
    if incident.get("volunteer_id") and incident.get("volunteer_id") != volunteer_id:
        raise HTTPException(status_code=409, detail="This field request is already assigned to another volunteer")
    if AWS_DDB_ENABLED:
        _ddb_client.transact_write_items(TransactItems=[
            {"Update": {
                "TableName": INCIDENTS_TABLE_NAME,
                "Key": {"incident_id": {"S": incident_id}},
                "UpdateExpression": "SET volunteer_id = :volunteer, volunteer_name = :name, volunteer_assigned_at = if_not_exists(volunteer_assigned_at, :now), #status = :assigned, updated_at = :now",
                "ConditionExpression": "#status = :reserved AND volunteer_id = :volunteer AND reservation_id = :reservation",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {":volunteer": {"S": volunteer_id}, ":name": {"S": volunteer_name}, ":now": {"S": stamp}, ":assigned": {"S": "RESCUE_ASSIGNED"}, ":reserved": {"S": "RESERVED"}, ":reservation": {"S": reservation_id}},
            }},
            {"Update": {
                "TableName": RESERVATIONS_TABLE_NAME,
                "Key": {"reservation_id": {"S": reservation_id}},
                "UpdateExpression": "SET volunteer_id = :volunteer, volunteer_name = :name, #status = :assigned, updated_at = :now",
                "ConditionExpression": "#status = :reserved AND attribute_not_exists(volunteer_id)",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {":volunteer": {"S": volunteer_id}, ":name": {"S": volunteer_name}, ":now": {"S": stamp}, ":assigned": {"S": "RESCUE_ASSIGNED"}, ":reserved": {"S": "RESERVED"}},
            }},
        ])
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            live_incident = _local_incidents.get(incident_id)
            live_reservation = _local_reservations.get(reservation_id)
            if (not live_incident or not live_reservation or live_incident.get("status") != "RESERVED"
                    or live_incident.get("volunteer_id") != volunteer_id or live_reservation.get("status") != "RESERVED"
                    or live_reservation.get("volunteer_id")):
                raise HTTPException(status_code=409, detail="Could not attach the reservation to this volunteer response")
            live_incident.update({"volunteer_name": volunteer_name, "volunteer_assigned_at": live_incident.get("volunteer_assigned_at") or stamp, "status": "RESCUE_ASSIGNED", "updated_at": stamp})
            live_reservation.update({"volunteer_id": volunteer_id, "volunteer_name": volunteer_name, "status": "RESCUE_ASSIGNED", "updated_at": stamp})
    else:
        raise HTTPException(status_code=503, detail="Request storage is unavailable")
    return {**incident, "volunteer_id": volunteer_id, "volunteer_name": volunteer_name, "status": "RESCUE_ASSIGNED"}


def _run_incident_allocation_task(incident_id: str) -> None:
    """Run the agent workflow after the HTTP response, persisting public progress between steps."""
    incident = _get_incident_record(incident_id)
    if not incident:
        logger.error("Incident %s disappeared before allocation started", incident_id)
        return
    try:
        allocation = _run_triage_and_allocation(incident)
        reservation = allocation.get("reservation")
        if reservation and incident.get("requester_role") == "volunteer" and incident.get("auto_claim"):
            try:
                _auto_claim_created_incident(incident, reservation)
                allocation["status"] = "RESCUE_ASSIGNED"
                allocation["auto_claimed"] = True
                reservation["status"] = "RESCUE_ASSIGNED"
                reservation["volunteer_id"] = incident.get("user_id")
                reservation["volunteer_name"] = incident.get("user_name")
                allocation["message"] = "Shelter beds secured. This response is assigned to you for pickup."
            except Exception as claim_exc:
                logger.exception("Auto-claim failed for volunteer-created incident %s", incident_id)
                allocation["auto_claim_error"] = type(claim_exc).__name__
        default_message = (
            f"Beds secured at {reservation.get('shelter_name') or 'your matched shelter'}."
            if allocation.get("status") in {"RESERVED", "RESCUE_ASSIGNED"} and reservation
            else "Your request is saved for response-team review."
        )
        workflow_result = {
            "status": allocation.get("status", "UNDER_REVIEW"),
            "message": allocation.get("message") or (reservation.get("message") if reservation else None) or default_message,
            "needs": allocation.get("needs"),
            "reservation": allocation.get("reservation"),
            "matched_shelter": allocation.get("matched_shelter"),
            "location_resolution": allocation.get("location_resolution"),
            "agent_mode": allocation.get("agent_mode"),
            "auto_claimed": bool(allocation.get("auto_claimed")),
        }
        if allocation.get("auto_claimed"):
            _update_incident_workflow(incident_id, {"status": "RESCUE_ASSIGNED", "updated_at": now_iso()})
        _update_incident_workflow(incident_id, {
            "workflow_status": "COMPLETED",
            "workflow_result": workflow_result,
            "workflow_current_message": workflow_result["message"],
            "workflow_updated_at": now_iso(),
            "updated_at": now_iso(),
        })
    except Exception as exc:
        logger.exception("Incident allocation failed for %s", incident_id)
        public_message = "The automatic matching step could not finish. Your request is saved for response-team review."
        try:
            record = _get_incident_record(incident_id) or {}
            events = list(record.get("agent_workflow") or [])
            events.append({
                "event_id": uuid.uuid4().hex[:12], "step": "complete", "status": "fallback",
                "message": public_message, "timestamp": now_iso(),
            })
            result = {"status": "UNDER_REVIEW", "message": public_message, "reservation": None,
                      "matched_shelter": None, "agent_mode": "workflow_error"}
            _update_incident_workflow(incident_id, {
                "status": "UNDER_REVIEW", "workflow_status": "COMPLETED",
                "workflow_current_message": public_message, "workflow_updated_at": now_iso(),
                "agent_workflow": events, "workflow_result": result,
                "allocation_error_type": type(exc).__name__, "updated_at": now_iso(),
            })
        except Exception:
            logger.exception("Could not persist failed workflow state for %s", incident_id)


@app.post("/api/incidents", status_code=202)
def create_incident(
    req: IncidentCreate,
    background_tasks: BackgroundTasks,
    principal: dict = Depends(get_current_principal),
):
    """Save the citizen request and start triage/allocation asynchronously."""
    transcription_job = TRANSCRIPTION_JOBS.get(req.transcription_job_id or "", {})
    submitted_transcript = req.transcript.strip() or str(transcription_job.get("transcript") or "").strip()
    if not (submitted_transcript or req.photo_key or req.notes.strip() or req.location_hint.strip()):
        raise HTTPException(status_code=422, detail="Add a voice transcript, photo, landmark, or written description before submitting")

    if req.auto_claim and principal.get("role") != "volunteer":
        raise HTTPException(status_code=403, detail="Only a signed-in volunteer can auto-claim a field request")
    if req.reporter_at_incident and (req.incident_lat is None or req.incident_lng is None):
        raise HTTPException(status_code=422, detail="A one-time GPS snapshot is required when you confirm you are standing at the person's location")

    incident_id = f"INC-{uuid.uuid4().hex[:10].upper()}"
    stamp = now_iso()
    profile = _read_user_profile(principal)
    request_fields = req.model_dump(exclude={"user_id", "user_name"})
    # Ignore any legacy latitude/longitude values unless the on-site checkbox was explicitly selected.
    if not req.reporter_at_incident:
        # Do not persist a GPS snapshot at all unless the reporter explicitly opts in.
        for snapshot_field in ("incident_lat", "incident_lng", "location_accuracy_m", "location_snapshot_recorded_at"):
            request_fields.pop(snapshot_field, None)
        request_fields["location_label"] = req.location_hint or req.location_label or "Location from spoken or written landmark"
    else:
        request_fields["latitude"] = req.incident_lat
        request_fields["longitude"] = req.incident_lng
        request_fields["location_snapshot_recorded_at"] = stamp
        request_fields["location_label"] = req.location_hint or req.location_label or "Reporter-confirmed incident location"
    initial_event = {
        "event_id": uuid.uuid4().hex[:12], "step": "intake", "status": "in_progress",
        "message": "Request received. Preparing the intake agent.", "timestamp": stamp,
    }
    requester_name = profile.get("display_name") or principal.get("name") or profile.get("email", "").split("@", 1)[0]
    item = {
        "incident_id": incident_id, **request_fields,
        "user_id": principal["user_id"],
        "user_name": requester_name,
        "user_email": principal.get("email", ""),
        "requester_role": principal.get("role", "citizen"),
        "auto_claim": bool(req.auto_claim and principal.get("role") == "volunteer"),
        "transcript": submitted_transcript,
        "language_code": str(transcription_job.get("language_code") or req.language_code or "auto"),
        "detected_language_name": str(transcription_job.get("language_name") or "")[:40],
        "location_context": str(transcription_job.get("location_context") or "")[:300],
        "status": "UNDER_REVIEW", "workflow_status": "PROCESSING",
        "agent_mode": "strands_groq_pending" if AGENTIC_ENABLED and STRANDS_AVAILABLE and GROQ_API_KEY else "deterministic_fallback",
        "workflow_current_message": initial_event["message"],
        "workflow_updated_at": stamp, "agent_workflow": [initial_event],
        "created_at": stamp, "updated_at": stamp,
    }
    if not req.reporter_at_incident:
        item.pop("latitude", None)
        item.pop("longitude", None)
    if item["auto_claim"]:
        item.update({
            "volunteer_id": principal["user_id"],
            "volunteer_name": requester_name or "Volunteer",
            "volunteer_assigned_at": stamp,
        })
    try:
        if AWS_DDB_ENABLED:
            _incident_table().put_item(Item=_ddb_safe(item), ConditionExpression="attribute_not_exists(incident_id)")
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                _local_incidents[incident_id] = item
        else:
            raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    except ClientError as exc:
        raise HTTPException(status_code=503, detail=f"Could not save the incident: {exc}")

    background_tasks.add_task(_run_incident_allocation_task, incident_id)
    return {
        "incident_id": incident_id,
        "status": "PROCESSING",
        "workflow_status": "PROCESSING",
        "current_message": initial_event["message"],
        "agent_mode": item["agent_mode"],
        "workflow": [initial_event],
        "message": "Your request was received. AshrayAI is finding a suitable shelter.",
    }


@app.get("/api/incidents/{incident_id}/progress")
def get_incident_progress(incident_id: str, principal: dict = Depends(get_current_principal)):
    """Return safe, user-facing agent activity for the owner or an administrator."""
    incident = _get_incident_record(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Request not found")
    if incident.get("user_id") != principal.get("user_id") and principal.get("role") != "admin":
        # Avoid leaking whether another citizen's incident ID exists.
        raise HTTPException(status_code=404, detail="Request not found")
    return {
        "incident_id": incident_id,
        "status": incident.get("status", "UNDER_REVIEW"),
        "workflow_status": incident.get("workflow_status", "COMPLETED"),
        "current_message": incident.get("workflow_current_message", "Your request has been received."),
        "agent_mode": incident.get("agent_mode", "deterministic_fallback"),
        "workflow_updated_at": incident.get("workflow_updated_at"),
        "workflow": incident.get("agent_workflow", []),
        "result": incident.get("workflow_result"),
    }


def _assemble_request_items(user_id: str | None = None, include_stays: bool = False) -> list[dict]:
    """Assemble request rows from incidents, reservations and optional walk-in stays.

    Reservation state is authoritative for inventory transitions. Strongly consistent
    scans keep the admin queue in sync with volunteer/admin check-in transactions.
    """
    if AWS_DDB_ENABLED:
        try:
            incidents = _scan_all(INCIDENTS_TABLE_NAME, consistent_read=True)
            reservations = _scan_all(RESERVATIONS_TABLE_NAME, consistent_read=True)
            stays = _scan_all(STAYS_TABLE_NAME, consistent_read=True) if include_stays else []
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(status_code=503, detail=f"Could not load requests: {exc}")
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            incidents = [dict(value) for value in _local_incidents.values()]
            reservations = [dict(value) for value in _local_reservations.values()]
            stays = [dict(value) for value in _local_stays.values()] if include_stays else []
    else:
        raise HTTPException(status_code=503, detail="DynamoDB is not configured")

    if user_id is not None:
        incidents = [row for row in incidents if row.get("user_id") == user_id]
        reservations = [row for row in reservations if row.get("user_id") == user_id]

    profiles = _all_user_profiles() if AWS_USERS_ENABLED or LOCAL_PREVIEW_MODE else {}
    shelter_records = {str(row["shelter_id"]): row for row in _get_shelters() if row.get("shelter_id")}
    shelter_names = {key: value.get("name") for key, value in shelter_records.items()}
    reservation_by_id = {str(row.get("reservation_id")): row for row in reservations if row.get("reservation_id")}
    reservation_by_incident_id = {str(row.get("incident_id")): row for row in reservations if row.get("incident_id")}
    linked_reservation_ids = {
        str(row.get("reservation_id")) for row in incidents if row.get("reservation_id")
    } | {
        str(row.get("reservation_id")) for row in reservations if row.get("incident_id")
    }
    status_order = {
        "SUBMITTED": 0, "UNDER_REVIEW": 1, "RESERVED": 2, "RESCUE_ASSIGNED": 3,
        "PICKED_UP": 4, "ARRIVAL_REPORTED": 5, "CHECKED_IN": 6,
        "CHECKED_OUT": 7, "COMPLETED": 8,
    }
    terminal_reservation_states = {"CANCELLED", "EXPIRED", "NOT_FOUND"}
    results: list[dict] = []

    for incident in incidents:
        incident_id = str(incident.get("incident_id") or "")
        linked_reservation = (
            reservation_by_id.get(str(incident.get("reservation_id")))
            if incident.get("reservation_id") else None
        ) or reservation_by_incident_id.get(incident_id)
        reservation_status = str((linked_reservation or {}).get("status") or "")
        incident_status = str(incident.get("status") or "SUBMITTED")
        effective_status = incident_status
        if reservation_status in terminal_reservation_states:
            effective_status = reservation_status
        elif status_order.get(reservation_status, -1) > status_order.get(incident_status, -1):
            effective_status = reservation_status

        profile = profiles.get(str(incident.get("user_id") or ""), {})
        resolved_location = incident.get("resolved_location") if isinstance(incident.get("resolved_location"), dict) else None
        needs = incident.get("needs") if isinstance(incident.get("needs"), dict) else {}
        explicit_location = bool(str(needs.get("location_query") or incident.get("location_hint") or "").strip())
        if resolved_location is not None:
            responder_latitude = resolved_location.get("latitude")
            responder_longitude = resolved_location.get("longitude")
        elif incident.get("reporter_at_incident") and not explicit_location:
            responder_latitude = incident.get("incident_lat")
            responder_longitude = incident.get("incident_lng")
        else:
            responder_latitude = None
            responder_longitude = None

        shelter_id = incident.get("matched_shelter_id") or (linked_reservation or {}).get("shelter_id")
        shelter = shelter_records.get(str(shelter_id or ""), {})
        updated_at = max(
            str(incident.get("updated_at") or ""),
            str((linked_reservation or {}).get("updated_at") or ""),
        ) or incident.get("created_at")
        results.append({
            "id": incident.get("incident_id"), "incident_id": incident.get("incident_id"), "type": "incident",
            "status": effective_status, "incident_status": incident_status,
            "created_at": incident.get("created_at"), "updated_at": updated_at,
            "transcript": incident.get("transcript"), "group_size": incident.get("group_size"),
            "group_type": incident.get("group_type"), "medical_need": incident.get("medical_need"),
            "location_label": (resolved_location or {}).get("label") or incident.get("location_label"),
            "location_query": needs.get("location_query"), "location_hint": incident.get("location_hint", ""),
            "resolved_location": resolved_location, "allocation_distance_km": incident.get("allocation_distance_km"),
            "location_warning": (resolved_location or {}).get("location_warning"),
            "shelter_id": shelter_id,
            "shelter_name": incident.get("matched_shelter_name") or (linked_reservation or {}).get("shelter_name") or shelter_names.get(str(shelter_id or "")),
            "shelter_address": shelter.get("address"), "shelter_latitude": shelter.get("latitude"),
            "shelter_longitude": shelter.get("longitude"),
            "reservation_id": incident.get("reservation_id") or (linked_reservation or {}).get("reservation_id"),
            "beds_requested": incident.get("group_size") or (linked_reservation or {}).get("beds_requested"),
            "reservation_status": reservation_status or None,
            "reservation_updated_at": (linked_reservation or {}).get("updated_at"),
            "hold_expires_at": (linked_reservation or {}).get("hold_expires_at"),
            "checked_in_at": (linked_reservation or {}).get("checked_in_at") or incident.get("checked_in_at"),
            "checked_in_by_sub": (linked_reservation or {}).get("checked_in_by_sub") or incident.get("checked_in_by_sub"),
            "checked_in_by_role": (linked_reservation or {}).get("checked_in_by_role") or incident.get("checked_in_by_role"),
            "checked_in_by_name": (linked_reservation or {}).get("checked_in_by_name") or incident.get("checked_in_by_name"),
            "agent_mode": incident.get("agent_mode"), "allocation_message": incident.get("allocation_message"),
            "selection_basis": next((
                (wf.get("details") or {}).get("selection_basis")
                for wf in reversed(incident.get("agent_workflow") or [])
                if isinstance(wf, dict) and isinstance(wf.get("details"), dict)
                and (wf.get("details") or {}).get("selection_basis")
            ), []),
            "allocation_shortlist": next((
                (wf.get("details") or {}).get("shortlist")
                for wf in (incident.get("agent_workflow") or [])
                if isinstance(wf, dict) and wf.get("step") == "shelter_search"
                and isinstance(wf.get("details"), dict)
                and (wf.get("details") or {}).get("shortlist")
            ), []),
            "user_id": incident.get("user_id"), "user_name": incident.get("user_name") or profile.get("display_name"),
            "user_email": incident.get("user_email") or profile.get("email"), "notes": incident.get("notes", ""),
            "latitude": responder_latitude, "longitude": responder_longitude,
            "incident_lat": incident.get("incident_lat"), "incident_lng": incident.get("incident_lng"),
            "reporter_at_incident": bool(incident.get("reporter_at_incident")),
            "location_precision": (resolved_location or {}).get("precision"),
            "location_source": (resolved_location or {}).get("source"),
            "location_accuracy_m": incident.get("location_accuracy_m"),
            "location_snapshot_recorded_at": incident.get("location_snapshot_recorded_at"),
            "workflow_status": incident.get("workflow_status"),
            "volunteer_id": incident.get("volunteer_id") or (linked_reservation or {}).get("volunteer_id"),
            "volunteer_name": incident.get("volunteer_name") or (linked_reservation or {}).get("volunteer_name"),
            "volunteer_assigned_at": incident.get("volunteer_assigned_at") or (linked_reservation or {}).get("volunteer_assigned_at"),
            "pickup_started_at": incident.get("pickup_started_at") or (linked_reservation or {}).get("pickup_started_at"),
            "volunteer_arrived_at": incident.get("volunteer_arrived_at") or (linked_reservation or {}).get("volunteer_arrived_at"),
            "arrival_location_verified": incident.get("arrival_location_verified") if incident.get("arrival_location_verified") is not None else (linked_reservation or {}).get("arrival_location_verified"),
        })

    for reservation in reservations:
        reservation_id = str(reservation.get("reservation_id") or "")
        if reservation_id in linked_reservation_ids:
            continue
        profile = profiles.get(str(reservation.get("user_id") or ""), {})
        shelter_id = str(reservation.get("shelter_id") or "")
        shelter = shelter_records.get(shelter_id, {})
        results.append({
            "id": reservation_id, "type": "reservation", "status": reservation.get("status", "RESERVED"),
            "created_at": reservation.get("created_at"), "updated_at": reservation.get("updated_at"),
            "shelter_id": shelter_id, "shelter_name": reservation.get("shelter_name") or shelter_names.get(shelter_id),
            "shelter_address": shelter.get("address"), "shelter_latitude": shelter.get("latitude"),
            "shelter_longitude": shelter.get("longitude"), "beds_requested": reservation.get("beds_requested"),
            "group_type": reservation.get("group_type"), "reservation_id": reservation_id,
            "reservation_status": reservation.get("status"), "hold_expires_at": reservation.get("hold_expires_at"),
            "checked_in_at": reservation.get("checked_in_at"), "checked_in_by_sub": reservation.get("checked_in_by_sub"),
            "checked_in_by_role": reservation.get("checked_in_by_role"), "checked_in_by_name": reservation.get("checked_in_by_name"), "user_id": reservation.get("user_id"),
            "user_name": reservation.get("user_name") or profile.get("display_name"), "user_email": profile.get("email"),
            "incident_id": reservation.get("incident_id"), "volunteer_id": reservation.get("volunteer_id"),
            "volunteer_name": reservation.get("volunteer_name"),
        })

    if include_stays:
        for stay in stays:
            shelter = shelter_records.get(str(stay.get("shelter_id") or ""), {})
            results.append({
                "id": stay.get("stay_id"), "stay_id": stay.get("stay_id"), "type": "walkin",
                "source": "WALKIN_REGISTER", "status": stay.get("status", "CHECKED_IN"),
                "created_at": stay.get("created_at") or stay.get("checked_in_at"), "updated_at": stay.get("updated_at"),
                "checked_in_at": stay.get("checked_in_at"), "checked_out_at": stay.get("checked_out_at"),
                "shelter_id": stay.get("shelter_id"), "shelter_name": stay.get("shelter_name") or shelter.get("name"),
                "display_name": stay.get("display_name"), "user_name": stay.get("display_name"),
                "group_size": stay.get("beds", 1), "beds_requested": stay.get("beds", 1),
                "approx_age": stay.get("approx_age"), "gender": stay.get("gender"),
                "home_state": stay.get("home_state"), "reason": stay.get("reason"),
                "recorded_by_sub": stay.get("recorded_by_sub"), "recorded_by_role": stay.get("recorded_by_role"),
                "safety_flags": stay.get("safety_flags", []), "photo_url": stay.get("photo_url"),
            })

    results.sort(key=lambda row: row.get("updated_at") or row.get("created_at") or "", reverse=True)
    return results


@app.get("/api/requests")
def list_my_requests(principal: dict = Depends(get_current_principal)):
    # Ignore any user_id query parameter: ownership comes only from the verified token.
    items = _assemble_request_items(principal["user_id"])
    return {"items": items, "count": len(items)}


@app.get("/api/admin/requests")
def list_all_requests(principal: dict = Depends(require_admin)):
    _sweep_expired_holds()
    items = _assemble_request_items(None, include_stays=True)
    return {"items": items, "count": len(items)}


@app.get("/api/volunteer/requests")
def list_volunteer_requests(
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    principal: dict = Depends(require_volunteer),
):
    """Return all eligible open requests; location only annotates/sorts distance.

    Volunteers must still see the response queue when GPS is denied, inaccurate,
    or the incident is outside the configured radius. Claim permissions remain
    enforced by the existing atomic claim endpoint.
    """
    if DEMO_FIXED_GPS_ENABLED:
        latitude, longitude = DEMO_FIXED_GPS_LAT, DEMO_FIXED_GPS_LON
    if (latitude is None) != (longitude is None):
        raise HTTPException(status_code=422, detail="Provide both latitude and longitude, or neither")
    _sweep_expired_holds()
    all_items = _assemble_request_items(None)
    active_statuses = {"SUBMITTED", "UNDER_REVIEW", "RESERVED", "RESCUE_ASSIGNED", "PICKED_UP", "ARRIVAL_REPORTED", "CHECKED_IN", "COMPLETED"}
    items = []
    for item in all_items:
        if item.get("type") != "incident" or item.get("status") not in active_statuses:
            continue
        if item.get("reservation_status") == "CHECKED_OUT":
            continue
        assigned_id = item.get("volunteer_id")
        if assigned_id and assigned_id != principal["user_id"]:
            continue
        if not assigned_id and item.get("status") not in {"SUBMITTED", "RESERVED", "UNDER_REVIEW"}:
            continue
        distance = None
        try:
            if latitude is not None and longitude is not None and item.get("latitude") is not None and item.get("longitude") is not None:
                distance = round(_haversine_km(float(latitude), float(longitude), float(item["latitude"]), float(item["longitude"])), 2)
        except (TypeError, ValueError):
            distance = None
        item["distance_from_volunteer_km"] = distance
        # Deliberately do not radius-filter the queue: GPS is advisory, not a
        # prerequisite for visibility. A volunteer can inspect all eligible
        # requests and decide whether they can safely travel to the location.
        item["can_claim"] = (not bool(assigned_id)) and item.get("status") == "RESERVED" and bool(item.get("reservation_id"))
        item["claimed_by_me"] = assigned_id == principal["user_id"]
        item["can_mark_picked_up"] = assigned_id == principal["user_id"] and item.get("status") == "RESCUE_ASSIGNED" and bool(item.get("reservation_id"))
        item["can_mark_arrived"] = assigned_id == principal["user_id"] and item.get("status") == "PICKED_UP" and bool(item.get("reservation_id"))
        item["can_check_in"] = assigned_id == principal["user_id"] and item.get("status") == "ARRIVAL_REPORTED" and bool(item.get("reservation_id"))
        item["can_check_out"] = assigned_id == principal["user_id"] and item.get("status") in {"CHECKED_IN", "COMPLETED"} and item.get("reservation_status") in {"CHECKED_IN", "COMPLETED"} and bool(item.get("reservation_id"))
        items.append(item)
    items.sort(key=lambda item: (item.get("distance_from_volunteer_km") is None, item.get("distance_from_volunteer_km") or 999999, item.get("created_at") or ""))
    return {"items": items, "count": len(items), "volunteer_id": principal["user_id"]}


@app.post("/api/volunteer/incidents/{incident_id}/claim")
def volunteer_claim_incident(incident_id: str, principal: dict = Depends(require_volunteer)):
    incident = _get_incident_record(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Request not found")
    if incident.get("volunteer_id") == principal["user_id"]:
        return {"incident_id": incident_id, "status": incident.get("status"), "message": "You already accepted this request."}
    if incident.get("volunteer_id"):
        raise HTTPException(status_code=409, detail="Another volunteer has already accepted this request")
    if incident.get("status") != "RESERVED" or not incident.get("reservation_id") or incident.get("workflow_status") not in {"COMPLETED", "FAILED", None}:
        raise HTTPException(status_code=409, detail="This request needs a confirmed shelter reservation before a volunteer can accept pickup")

    stamp = now_iso()
    profile = _read_user_profile(principal)
    volunteer_name = profile.get("display_name") or principal.get("name") or "Volunteer"
    reservation_id = incident.get("reservation_id")
    reservation = _get_reservation_record(str(reservation_id)) if reservation_id else None
    if not reservation or reservation.get("status") != "RESERVED":
        raise HTTPException(status_code=409, detail="The linked bed reservation is not available for volunteer pickup")
    try:
        if AWS_DDB_ENABLED:
            ops = [{"Update": {
                "TableName": INCIDENTS_TABLE_NAME,
                "Key": {"incident_id": {"S": incident_id}},
                "UpdateExpression": "SET volunteer_id = :volunteer, volunteer_name = :name, volunteer_assigned_at = :now, #status = :assigned, updated_at = :now",
                "ConditionExpression": "attribute_exists(incident_id) AND attribute_not_exists(volunteer_id) AND #status = :reserved AND attribute_exists(reservation_id)",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {":volunteer": {"S": principal["user_id"]}, ":name": {"S": volunteer_name}, ":now": {"S": stamp}, ":assigned": {"S": "RESCUE_ASSIGNED"}, ":reserved": {"S": "RESERVED"}},
            }}]
            if reservation_id:
                ops.append({"Update": {
                    "TableName": RESERVATIONS_TABLE_NAME,
                    "Key": {"reservation_id": {"S": str(reservation_id)}},
                    "UpdateExpression": "SET volunteer_id = :volunteer, volunteer_name = :name, #status = :assigned, updated_at = :now",
                    "ConditionExpression": "#status = :reserved",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":volunteer": {"S": principal["user_id"]}, ":name": {"S": volunteer_name}, ":assigned": {"S": "RESCUE_ASSIGNED"}, ":reserved": {"S": "RESERVED"}, ":now": {"S": stamp}},
                }})
            _ddb_client.transact_write_items(TransactItems=ops)
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live = _local_incidents.get(incident_id)
                if not live or live.get("volunteer_id") or live.get("status") != "RESERVED" or not live.get("reservation_id"):
                    raise HTTPException(status_code=409, detail="This request is not ready for pickup or was just accepted by another volunteer")
                live.update({"volunteer_id": principal["user_id"], "volunteer_name": volunteer_name, "volunteer_assigned_at": stamp, "status": "RESCUE_ASSIGNED", "updated_at": stamp})
                if reservation_id and reservation_id in _local_reservations:
                    _local_reservations[reservation_id].update({"volunteer_id": principal["user_id"], "volunteer_name": volunteer_name, "status": "RESCUE_ASSIGNED", "updated_at": stamp})
        else:
            raise HTTPException(status_code=503, detail="Request storage is unavailable")
    except HTTPException:
        raise
    except ClientError as exc:
        raise HTTPException(status_code=409, detail="This request was just accepted or changed. Refresh the volunteer queue.") from exc
    return {"incident_id": incident_id, "status": "RESCUE_ASSIGNED", "volunteer_name": volunteer_name, "message": "You have accepted this response request."}


@app.post("/api/volunteer/incidents/{incident_id}/action")
def volunteer_update_incident_action(
    incident_id: str, req: VolunteerIncidentAction, principal: dict = Depends(require_volunteer),
):
    incident = _get_incident_record(incident_id)
    if not incident or incident.get("volunteer_id") != principal["user_id"]:
        raise HTTPException(status_code=404, detail="Assigned request not found")
    reservation_id = incident.get("reservation_id")
    if not reservation_id:
        raise HTTPException(status_code=409, detail="A shelter reservation is required before pickup can begin")
    reservation = _get_reservation_record(str(reservation_id))
    if not reservation:
        raise HTTPException(status_code=409, detail="The linked shelter reservation could not be found")

    current_status = str(incident.get("status") or "")
    target = req.status
    if target == "PICKED_UP" and current_status != "RESCUE_ASSIGNED":
        raise HTTPException(status_code=409, detail="Mark picked up only after accepting the request")
    if target == "ARRIVAL_REPORTED" and current_status != "PICKED_UP":
        raise HTTPException(status_code=409, detail="Mark arrival only after the citizen has been picked up")

    location_verified = False
    if target == "ARRIVAL_REPORTED":
        check_lat = DEMO_FIXED_GPS_LAT if DEMO_FIXED_GPS_ENABLED else req.latitude
        check_lon = DEMO_FIXED_GPS_LON if DEMO_FIXED_GPS_ENABLED else req.longitude
        shelter = _get_shelter(str(reservation.get("shelter_id") or "")) or {}
        if check_lat is not None and check_lon is not None and shelter.get("latitude") is not None and shelter.get("longitude") is not None:
            distance = _haversine_km(float(check_lat), float(check_lon), float(shelter["latitude"]), float(shelter["longitude"]))
            max_distance = DEMO_FIXED_GPS_ARRIVAL_RADIUS_KM if DEMO_FIXED_GPS_ENABLED else 3.0
            if distance > max_distance:
                raise HTTPException(status_code=409, detail=f"Your location is {distance:.1f} km from the matched shelter. Mark arrival when you reach the shelter.")
            location_verified = True

    stamp = now_iso()
    incident_fields = {"status": target, "updated_at": stamp, "last_updated_by": principal["user_id"]}
    reservation_fields = {"status": target, "updated_at": stamp}
    if target == "PICKED_UP":
        incident_fields["pickup_started_at"] = stamp
        reservation_fields["pickup_started_at"] = stamp
    else:
        incident_fields.update({"volunteer_arrived_at": stamp, "arrival_reported_at": stamp, "arrival_location_verified": location_verified})
        reservation_fields.update({"volunteer_arrived_at": stamp, "arrival_reported_at": stamp, "arrival_location_verified": location_verified})
    try:
        if AWS_DDB_ENABLED:
            expected = "RESCUE_ASSIGNED" if target == "PICKED_UP" else "PICKED_UP"
            values = {":next": {"S": target}, ":expected": {"S": expected}, ":volunteer": {"S": principal["user_id"]}, ":now": {"S": stamp}}
            extra_incident = ""
            extra_reservation = ""
            if target == "PICKED_UP":
                extra_incident = ", pickup_started_at = :now"
                extra_reservation = ", pickup_started_at = :now"
            else:
                values[":verified"] = {"BOOL": location_verified}
                extra_incident = ", volunteer_arrived_at = :now, arrival_reported_at = :now, arrival_location_verified = :verified"
                extra_reservation = ", volunteer_arrived_at = :now, arrival_reported_at = :now, arrival_location_verified = :verified"
            _ddb_client.transact_write_items(TransactItems=[
                {"Update": {
                    "TableName": INCIDENTS_TABLE_NAME, "Key": {"incident_id": {"S": incident_id}},
                    "UpdateExpression": "SET #status = :next, updated_at = :now, last_updated_by = :volunteer" + extra_incident,
                    "ConditionExpression": "#status = :expected AND volunteer_id = :volunteer",
                    "ExpressionAttributeNames": {"#status": "status"}, "ExpressionAttributeValues": values,
                }},
                {"Update": {
                    "TableName": RESERVATIONS_TABLE_NAME, "Key": {"reservation_id": {"S": str(reservation_id)}},
                    "UpdateExpression": "SET #status = :next, updated_at = :now" + extra_reservation,
                    "ConditionExpression": "#status = :expected AND volunteer_id = :volunteer",
                    "ExpressionAttributeNames": {"#status": "status"}, "ExpressionAttributeValues": values,
                }},
            ])
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live_incident = _local_incidents.get(incident_id)
                live_reservation = _local_reservations.get(str(reservation_id))
                if not live_incident or not live_reservation or live_incident.get("status") != current_status or live_reservation.get("status") != current_status or live_incident.get("volunteer_id") != principal["user_id"]:
                    raise HTTPException(status_code=409, detail="The request changed. Refresh and try again.")
                live_incident.update(incident_fields)
                live_reservation.update(reservation_fields)
        else:
            raise HTTPException(status_code=503, detail="Request storage is unavailable")
    except HTTPException:
        raise
    except ClientError as exc:
        raise HTTPException(status_code=409, detail="The request status changed. Refresh and try again.") from exc
    return {"incident_id": incident_id, "reservation_id": reservation_id, "status": target, "location_verified": location_verified}


@app.patch("/api/admin/incidents/{incident_id}/status")
def admin_update_incident_status(incident_id: str, req: AdminIncidentStatusUpdate, principal: dict = Depends(require_admin)):
    incident = _get_incident_record(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Request not found")
    stamp = now_iso()
    _update_incident_workflow(incident_id, {"status": req.status, "updated_at": stamp, "last_updated_by": principal["user_id"]})
    return {"incident_id": incident_id, "status": req.status, "updated_at": stamp}


@app.post("/api/reservations", status_code=201)
def create_reservation(req: ReservationCreate, principal: dict = Depends(require_operator)):
    profile = _read_user_profile(principal)
    result = _reserve_beds_atomic(
        shelter_id=req.shelter_id, user_id=principal["user_id"], user_name=profile.get("display_name") or principal.get("name") or profile.get("email", "").split("@", 1)[0],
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
    elif LOCAL_PREVIEW_MODE:
        with _local_lock:
            reservation = _local_reservations.get(reservation_id)
            if not reservation:
                raise HTTPException(status_code=404, detail="Reservation not found")
            if reservation["status"] != "RESERVED":
                raise HTTPException(status_code=409, detail="Only active reservations can be cancelled")
            shelter = next(s for s in _SEEDED_SHELTERS if s["shelter_id"] == reservation["shelter_id"])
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
    check_lat = DEMO_FIXED_GPS_LAT if DEMO_FIXED_GPS_ENABLED else req.latitude
    check_lon = DEMO_FIXED_GPS_LON if DEMO_FIXED_GPS_ENABLED else req.longitude
    if check_lat is not None and check_lon is not None and shelter:
        if shelter.get("latitude") is not None and shelter.get("longitude") is not None:
            distance = _haversine_km(float(check_lat), float(check_lon), float(shelter["latitude"]), float(shelter["longitude"]))
            max_distance = DEMO_FIXED_GPS_ARRIVAL_RADIUS_KM if DEMO_FIXED_GPS_ENABLED else 1.5
            if distance > max_distance:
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
        elif LOCAL_PREVIEW_MODE:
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


def _complete_reservation_checkin(reservation_id: str, actor: dict | None = None) -> dict:
    """Atomically convert reserved beds to occupied and persist who checked in."""
    stamp = now_iso()
    actor = actor or {}
    actor_sub = str(actor.get("user_id") or "system")
    actor_role = str(actor.get("role") or "operator")
    actor_name = str(actor.get("name") or actor.get("username") or ("Volunteer" if actor_role == "volunteer" else "Administrator"))[:120]
    reservation = _get_reservation_record(reservation_id)
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if reservation.get("status") != "ARRIVAL_REPORTED":
        if reservation.get("status") in {"CHECKED_IN", "CHECKED_OUT", "COMPLETED"}:
            return {
                "reservation_id": reservation_id,
                "status": reservation.get("status"),
                "checked_in_at": reservation.get("checked_in_at"),
                "checked_in_by_sub": reservation.get("checked_in_by_sub"),
                "checked_in_by_role": reservation.get("checked_in_by_role"),
                "checked_in_by_name": reservation.get("checked_in_by_name"),
                "message": "Already checked in",
            }
        raise HTTPException(status_code=409, detail="Volunteer or citizen arrival must be reported before physical check-in")

    beds = int(reservation["beds_requested"])
    shelter_id = str(reservation["shelter_id"])
    linked_incident_id = str(reservation.get("incident_id") or "")
    if not linked_incident_id:
        # Recover the relationship for older reservations where the incident held
        # reservation_id but the reservation did not receive incident_id.
        if AWS_DDB_ENABLED:
            linked = next((row for row in _scan_all(INCIDENTS_TABLE_NAME, consistent_read=True)
                           if str(row.get("reservation_id") or "") == reservation_id), None)
            linked_incident_id = str((linked or {}).get("incident_id") or "")
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                linked = next((row for row in _local_incidents.values()
                               if str(row.get("reservation_id") or "") == reservation_id), None)
                linked_incident_id = str((linked or {}).get("incident_id") or "")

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
                    "UpdateExpression": "SET #status = :checked, updated_at = :now, checked_in_at = :now, checked_in_by_sub = :actor, checked_in_by_role = :role, checked_in_by_name = :actor_name",
                    "ConditionExpression": "#status = :arrived",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {
                        ":checked": {"S": "CHECKED_IN"}, ":arrived": {"S": "ARRIVAL_REPORTED"},
                        ":now": {"S": stamp}, ":actor": {"S": actor_sub}, ":role": {"S": actor_role}, ":actor_name": {"S": actor_name},
                    },
                }},
            ]
            if linked_incident_id:
                ops.append({"Update": {
                    "TableName": INCIDENTS_TABLE_NAME,
                    "Key": {"incident_id": {"S": linked_incident_id}},
                    "UpdateExpression": "SET #status = :checked, updated_at = :now, checked_in_at = :now, checked_in_by_sub = :actor, checked_in_by_role = :role, checked_in_by_name = :actor_name",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {
                        ":checked": {"S": "CHECKED_IN"}, ":now": {"S": stamp},
                        ":actor": {"S": actor_sub}, ":role": {"S": actor_role}, ":actor_name": {"S": actor_name},
                    },
                }})
            _ddb_client.transact_write_items(TransactItems=ops)
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live = _local_reservations.get(reservation_id)
                if not live or live.get("status") != "ARRIVAL_REPORTED":
                    raise HTTPException(status_code=409, detail="Arrival must be reported before physical check-in")
                shelter = next((row for row in _SEEDED_SHELTERS if row["shelter_id"] == shelter_id), None)
                if not shelter or int(shelter.get("reserved_beds", 0)) < beds:
                    raise HTTPException(status_code=409, detail="Reserved bed inventory no longer matches this reservation")
                shelter["reserved_beds"] = int(shelter.get("reserved_beds", 0)) - beds
                shelter["occupied_beds"] = int(shelter.get("occupied_beds", 0)) + beds
                shelter["updated_at"] = stamp
                live.update({
                    "status": "CHECKED_IN", "checked_in_at": stamp, "checked_in_by_sub": actor_sub,
                    "checked_in_by_role": actor_role, "checked_in_by_name": actor_name, "updated_at": stamp,
                })
                if linked_incident_id and linked_incident_id in _local_incidents:
                    _local_incidents[linked_incident_id].update({
                        "status": "CHECKED_IN", "checked_in_at": stamp, "checked_in_by_sub": actor_sub,
                        "checked_in_by_role": actor_role, "checked_in_by_name": actor_name, "updated_at": stamp,
                    })
        else:
            raise HTTPException(status_code=503, detail="DynamoDB is not configured")
    except HTTPException:
        raise
    except ClientError as exc:
        raise HTTPException(status_code=409, detail="Could not complete check-in. Refresh the reservation status.") from exc

    try:
        _write_audit_event("RESERVATION_CHECKED_IN", "RESERVATION", reservation_id,
            {"user_id": actor_sub, "role": actor_role, "name": actor_name}, {
                "shelter_id": shelter_id, "beds": beds, "incident_id": linked_incident_id or reservation.get("incident_id"),
                "bed_delta": {"available_beds": 0, "occupied_beds": beds, "reserved_beds": -beds},
            })
    except HTTPException:
        # Inventory transaction already committed; timeline consumers can still
        # reconstruct the event from the reservation row.
        logger.exception("Reservation check-in committed but audit append failed for %s", reservation_id)
    return {
        "reservation_id": reservation_id,
        "incident_id": linked_incident_id or reservation.get("incident_id"),
        "status": "CHECKED_IN", "checked_in_at": stamp,
        "checked_in_by_sub": actor_sub, "checked_in_by_role": actor_role, "checked_in_by_name": actor_name,
        "message": "Shelter check-in confirmed",
    }


@app.post("/api/admin/reservations/{reservation_id}/check-in")
def admin_confirm_checkin(reservation_id: str, principal: dict = Depends(require_admin)):
    return _complete_reservation_checkin(reservation_id, principal)


@app.post("/api/volunteer/reservations/{reservation_id}/check-in")
def volunteer_confirm_checkin(reservation_id: str, principal: dict = Depends(require_volunteer)):
    reservation = _get_reservation_record(reservation_id)
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if reservation.get("volunteer_id") != principal.get("user_id"):
        raise HTTPException(status_code=403, detail="Only the volunteer assigned to this response can confirm the field check-in")
    if reservation.get("status") != "ARRIVAL_REPORTED":
        raise HTTPException(status_code=409, detail="Report arrival at the shelter before confirming physical check-in")
    result = _complete_reservation_checkin(reservation_id, principal)
    return {**result, "checked_in_by": "volunteer", "message": "Physical check-in confirmed by the assigned volunteer"}


@app.post("/api/reservations/{reservation_id}/check-out")
def operator_checkout_reservation(reservation_id: str, principal: dict = Depends(get_current_principal)):
    """Release occupied inventory when the assigned field operator/admin records departure."""
    if principal.get("role") not in {"admin", "volunteer"}:
        raise HTTPException(status_code=403, detail="Volunteer or administrator access is required")
    reservation = _get_reservation_record(reservation_id)
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if principal.get("role") == "volunteer" and reservation.get("volunteer_id") != principal.get("user_id"):
        raise HTTPException(status_code=403, detail="Only the assigned volunteer can check out this reservation")
    current_status = str(reservation.get("status") or "")
    if current_status == "CHECKED_OUT":
        return {"reservation_id": reservation_id, "status": "CHECKED_OUT", "message": "Reservation was already checked out"}
    if current_status not in {"CHECKED_IN", "COMPLETED"}:
        raise HTTPException(status_code=409, detail="Only an occupied reservation can be checked out")
    beds = int(reservation.get("beds_requested", 1))
    shelter_id = str(reservation.get("shelter_id"))
    incident_id = reservation.get("incident_id")
    stamp = now_iso()
    try:
        if AWS_DDB_ENABLED:
            ops = [{"Update": {
                "TableName": SHELTERS_TABLE_NAME,
                "Key": {"shelter_id": {"S": shelter_id}},
                "UpdateExpression": "SET occupied_beds = occupied_beds - :beds, available_beds = available_beds + :beds, updated_at = :now",
                "ConditionExpression": "attribute_exists(shelter_id) AND occupied_beds >= :beds",
                "ExpressionAttributeValues": {":beds": {"N": str(beds)}, ":now": {"S": stamp}},
            }}, {"Update": {
                "TableName": RESERVATIONS_TABLE_NAME,
                "Key": {"reservation_id": {"S": reservation_id}},
                "UpdateExpression": "SET #status = :out, checked_out_at = :now, checked_out_by_sub = :actor, updated_at = :now",
                "ConditionExpression": "#status IN (:checked, :completed)",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {":out": {"S": "CHECKED_OUT"}, ":checked": {"S": "CHECKED_IN"}, ":completed": {"S": "COMPLETED"}, ":now": {"S": stamp}, ":actor": {"S": principal["user_id"]}},
            }}]
            if incident_id:
                incident = _get_incident_record(str(incident_id))
                if incident and incident.get("status") == "CHECKED_IN":
                    ops.append({"Update": {
                        "TableName": INCIDENTS_TABLE_NAME,
                        "Key": {"incident_id": {"S": str(incident_id)}},
                        "UpdateExpression": "SET #status = :out, checked_out_at = :now, updated_at = :now",
                        "ConditionExpression": "#status = :checked",
                        "ExpressionAttributeNames": {"#status": "status"},
                        "ExpressionAttributeValues": {":out": {"S": "CHECKED_OUT"}, ":checked": {"S": "CHECKED_IN"}, ":now": {"S": stamp}},
                    }})
            _ddb_client.transact_write_items(TransactItems=ops)
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live = _local_reservations.get(reservation_id)
                shelter = next((x for x in _SEEDED_SHELTERS if x.get("shelter_id") == shelter_id), None)
                if not live or live.get("status") not in {"CHECKED_IN", "COMPLETED"} or not shelter or int(shelter.get("occupied_beds", 0)) < beds:
                    raise HTTPException(status_code=409, detail="Reservation or occupied inventory changed; refresh and retry")
                live.update({"status": "CHECKED_OUT", "checked_out_at": stamp, "checked_out_by_sub": principal["user_id"], "updated_at": stamp})
                shelter["occupied_beds"] = int(shelter.get("occupied_beds", 0)) - beds
                shelter["available_beds"] = int(shelter.get("available_beds", 0)) + beds
                incident = _local_incidents.get(str(incident_id or ""))
                if incident and incident.get("status") == "CHECKED_IN":
                    incident.update({"status": "CHECKED_OUT", "checked_out_at": stamp, "updated_at": stamp})
        else:
            raise HTTPException(status_code=503, detail="Reservation storage is unavailable")
        _write_audit_event("RESERVATION_CHECKED_OUT", "RESERVATION", reservation_id, principal, {
            "shelter_id": shelter_id, "beds": beds, "incident_id": incident_id,
            "bed_delta": {"available_beds": beds, "occupied_beds": -beds, "reserved_beds": 0},
        })
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=409, detail="Could not check out reservation; refresh inventory and retry") from exc
    return {"reservation_id": reservation_id, "status": "CHECKED_OUT", "beds_released": beds, "checked_out_at": stamp}


@app.post("/api/admin/incidents/{incident_id}/complete")
def admin_complete_incident(incident_id: str, principal: dict = Depends(require_admin)):
    """Close a response only after admin has confirmed the citizen's physical check-in."""
    incident = _get_incident_record(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Request not found")
    if incident.get("status") == "COMPLETED":
        return {"incident_id": incident_id, "status": "COMPLETED", "message": "Request is already completed"}
    if incident.get("status") not in {"CHECKED_IN", "CHECKED_OUT"}:
        raise HTTPException(status_code=409, detail="Confirm physical check-in before completing this request")
    reservation_id = incident.get("reservation_id")
    if not reservation_id:
        raise HTTPException(status_code=409, detail="This request has no linked shelter reservation")
    reservation = _get_reservation_record(str(reservation_id))
    if not reservation or reservation.get("status") not in {"CHECKED_IN", "CHECKED_OUT"}:
        raise HTTPException(status_code=409, detail="The linked reservation must have a confirmed physical check-in before completion")
    stamp = now_iso()
    try:
        if AWS_DDB_ENABLED:
            _ddb_client.transact_write_items(TransactItems=[
                {"Update": {
                    "TableName": INCIDENTS_TABLE_NAME, "Key": {"incident_id": {"S": incident_id}},
                    "UpdateExpression": "SET #status = :completed, completed_at = :now, updated_at = :now, completed_by = :admin",
                    "ConditionExpression": "#status IN (:checked, :checked_out)",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":completed": {"S": "COMPLETED"}, ":checked": {"S": "CHECKED_IN"}, ":checked_out": {"S": "CHECKED_OUT"}, ":now": {"S": stamp}, ":admin": {"S": principal["user_id"]}},
                }},
                {"Update": {
                    "TableName": RESERVATIONS_TABLE_NAME, "Key": {"reservation_id": {"S": str(reservation_id)}},
                    "UpdateExpression": "SET #status = :completed, completed_at = :now, updated_at = :now",
                    "ConditionExpression": "#status IN (:checked, :checked_out)",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":completed": {"S": "COMPLETED"}, ":checked": {"S": "CHECKED_IN"}, ":checked_out": {"S": "CHECKED_OUT"}, ":now": {"S": stamp}},
                }},
            ])
        elif LOCAL_PREVIEW_MODE:
            with _local_lock:
                live_incident = _local_incidents.get(incident_id)
                live_reservation = _local_reservations.get(str(reservation_id))
                if not live_incident or not live_reservation or live_incident.get("status") not in {"CHECKED_IN", "CHECKED_OUT"} or live_reservation.get("status") not in {"CHECKED_IN", "CHECKED_OUT"}:
                    raise HTTPException(status_code=409, detail="The request changed. Refresh and try again.")
                live_incident.update({"status": "COMPLETED", "completed_at": stamp, "completed_by": principal["user_id"], "updated_at": stamp})
                live_reservation.update({"status": "COMPLETED", "completed_at": stamp, "updated_at": stamp})
        else:
            raise HTTPException(status_code=503, detail="Request storage is unavailable")
    except HTTPException:
        raise
    except ClientError as exc:
        raise HTTPException(status_code=409, detail="Could not complete request; refresh and verify its current status") from exc
    return {"incident_id": incident_id, "reservation_id": reservation_id, "status": "COMPLETED", "completed_at": stamp}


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
    if LOCAL_PREVIEW_MODE:
        local_name = f"{uuid.uuid4().hex}.{ext}"
        (LOCAL_UPLOAD_DIR / local_name).write_bytes(data)
        return {"key": f"local-uploads/{local_name}", "storage": "local", "message": "Photo saved to local storage"}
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

    # Never request or use browser GPS during transcription. A static incident snapshot is
    # captured only at final submission after the explicit on-site checkbox is checked.
    # Here Whisper receives only the active shelter network's service-area name as spelling context.
    area_context = await asyncio.to_thread(_shelter_service_area_context)
    if not area_context:
        area_context = DEMO_DEFAULT_CITY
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
    if LOCAL_PREVIEW_MODE and key.startswith("local-uploads/"):
        return {"url": f"/{key}", "expires_in": None}
    raise HTTPException(status_code=404, detail="Upload not found")
