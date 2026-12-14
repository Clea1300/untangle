from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import User
from ..ratelimit import limiter
from ..security import (
    SESSION_COOKIE,
    Principal,
    create_session_token,
    get_principal,
    hash_password,
    require_owner,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=200)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=12, max_length=72)


@router.get("/status")
def auth_status(db: Session = Depends(get_db)):
    """Public: tells the login screen whether an owner account exists (never who)."""
    return {"owner_configured": (db.scalar(select(func.count(User.id))) or 0) > 0, "public_registration": False}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    s = get_settings()
    if not limiter.hit(f"login:{ip}", s.rate_limit_login_per_min):
        raise HTTPException(429, "Too many login attempts. Wait a minute and try again.")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        audit(db, None, "auth.login_failed", "user", "", f"Failed login for {body.email[:80]}", ip=ip)
        raise HTTPException(401, "Invalid email or password")
    user.last_login_at = datetime.now(UTC)
    token = create_session_token(user)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        max_age=s.session_hours * 3600,
        path="/",
    )
    p = Principal("user", user.id, user.tenant_id, user.email, is_owner=user.role == "owner")
    audit(db, p, "auth.login", "user", user.id, "Owner signed in", ip=ip)
    return {"user": {"id": user.id, "email": user.email, "name": user.name, "role": user.role}}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if p.kind == "user":
        u = db.get(User, p.id)
        return {
            "kind": "user",
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "role": u.role,
            "tenant_id": u.tenant_id,
            "scopes": sorted(p.scopes),
        }
    return {"kind": "api_key", "id": p.id, "name": p.name, "tenant_id": p.tenant_id, "scopes": sorted(p.scopes)}


@router.post("/change-password")
def change_password(
    body: PasswordChangeIn, request: Request, p: Principal = Depends(require_owner), db: Session = Depends(get_db)
):
    u = db.get(User, p.id)
    if not verify_password(body.current_password, u.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    u.password_hash = hash_password(body.new_password)
    audit(
        db,
        p,
        "auth.password_changed",
        "user",
        u.id,
        "Password changed",
        ip=request.client.host if request.client else "",
    )
    return {"ok": True}
