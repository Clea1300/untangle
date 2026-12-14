"""Authentication, API keys, scopes and permission dependencies.

Two kinds of principals exist:

* the **owner** (a human, authenticated with email + password; session JWT kept in
  an httpOnly cookie, or sent as a Bearer token), who holds every scope;
* **API keys** for automation such as Claude Managed Agents, each limited to an
  explicit list of scopes. API keys can never approve their own work: approval
  decisions are owner-only.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import ApiKey, User
from .ratelimit import limiter

SESSION_COOKIE = "clipforge_session"
API_KEY_PREFIX = "cfk_"

SCOPES: dict[str, str] = {
    "projects:read": "List and read projects and collections",
    "projects:write": "Create and update projects and collections",
    "assets:read": "List, read and download assets",
    "assets:write": "Upload images and edit detection regions",
    "jobs:read": "Check job status",
    "jobs:write": "Start, cancel and retry processing jobs",
    "qc:write": "Run quality-control checks and flag assets for review",
    "previews:write": "Generate product preview graphics",
    "packages:write": "Create ZIP product packages",
    "listings:read": "Read marketplace listing drafts and metadata",
    "listings:write": "Create and edit listing drafts",
    "approvals:request": "Request owner approval (cannot decide approvals)",
    "dashboard:read": "Read dashboard statistics and activity",
}

# Suggested scope bundles for the planned agent roster (documentation + UI presets).
AGENT_ROLE_PRESETS: dict[str, list[str]] = {
    "Creative Director Agent": ["projects:read", "projects:write", "assets:read", "approvals:request"],
    "Market Research Agent": ["projects:read", "listings:read", "dashboard:read"],
    "Product Development Agent": ["projects:read", "projects:write", "assets:read", "jobs:read"],
    "Image Production Agent": [
        "projects:read",
        "assets:read",
        "assets:write",
        "jobs:read",
        "jobs:write",
    ],
    "Quality Control Agent": ["projects:read", "assets:read", "jobs:read", "qc:write", "approvals:request"],
    "SEO Specialist Agent": ["projects:read", "listings:read", "listings:write"],
    "Social Media Marketing Agent": ["projects:read", "assets:read", "previews:write"],
    "Sales Analyst Agent": ["projects:read", "listings:read", "dashboard:read"],
    "Marketplace Manager Agent": [
        "projects:read",
        "assets:read",
        "packages:write",
        "listings:read",
        "listings:write",
        "approvals:request",
    ],
}


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    if len(password.encode()) > 72:
        raise ValueError("Password too long (max 72 bytes)")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], password_hash.encode())
    except ValueError:
        return False


# ---------------------------------------------------------------- JWT sessions
def _secret() -> str:
    s = get_settings()
    if not s.secret_key:
        if s.is_production:
            raise RuntimeError("CLIPFORGE_SECRET_KEY must be set in production")
        # Development fallback: random per-process key (sessions reset on restart).
        s.secret_key = secrets.token_urlsafe(48)
    return s.secret_key


def create_session_token(user: User) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "tid": user.tenant_id,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=get_settings().session_hours)).timestamp()),
    }
    return jwt.encode(payload, _secret(), algorithm="HS256")


def decode_session_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


# ---------------------------------------------------------------- API keys
def hash_api_key(raw: str) -> str:
    # Keys carry 256 bits of randomness, so a fast SHA-256 digest is sufficient and
    # lets us look keys up by hash. Raw keys are shown once and never stored.
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    raw = API_KEY_PREFIX + secrets.token_urlsafe(32)
    return raw, raw[:10], hash_api_key(raw)


# ---------------------------------------------------------------- principal
@dataclass
class Principal:
    kind: str  # "user" | "api_key"
    id: int
    tenant_id: int
    name: str
    scopes: set[str] = field(default_factory=set)
    is_owner: bool = False

    @property
    def label(self) -> str:
        return f"{self.kind}:{self.id}:{self.name}"

    def has(self, scope: str) -> bool:
        return self.is_owner or scope in self.scopes


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    s = get_settings()
    raw_key = request.headers.get("x-api-key")
    auth = request.headers.get("authorization", "")
    if not raw_key and auth.lower().startswith("bearer ") and auth[7:].startswith(API_KEY_PREFIX):
        raw_key = auth[7:]

    if raw_key:
        key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key)))
        if not key or not key.active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or revoked API key")
        limit = key.rate_limit_per_min or s.rate_limit_api_key_per_min
        if not limiter.hit(f"key:{key.id}", limit):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "API key rate limit exceeded")
        key.last_used_at = datetime.now(UTC)
        db.commit()
        p = Principal("api_key", key.id, key.tenant_id, key.name, set(key.scopes or []))
        request.state.principal = p
        return p

    token = request.cookies.get(SESSION_COOKIE)
    via_cookie = bool(token)
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    payload = decode_session_token(token)
    if not payload:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid")
    # CSRF defence for cookie sessions: state-changing requests must carry a custom
    # header, which browsers will not send cross-site without a CORS pre-flight.
    if via_cookie and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-requested-with") != "ClipForge":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF header")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User disabled")
    if not limiter.hit(f"user:{user.id}", s.rate_limit_default_per_min):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded")
    p = Principal("user", user.id, user.tenant_id, user.email, set(SCOPES), is_owner=user.role == "owner")
    request.state.principal = p
    return p


def require(scope: str):
    def dep(p: Principal = Depends(get_principal)) -> Principal:
        if not p.has(scope):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing scope: {scope}")
        return p

    return dep


def require_owner(p: Principal = Depends(get_principal)) -> Principal:
    if not p.is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Owner authentication required")
    return p
