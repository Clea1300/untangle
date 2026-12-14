"""Marketplace listings, owner approvals, API keys for agents, audit log and admin."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from .. import storage
from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import ApiKey, ApprovalRequest, Asset, Collection, Job, Listing, Project, Tenant, UsageEvent
from ..security import AGENT_ROLE_PRESETS, SCOPES, Principal, generate_api_key, require, require_owner
from ..serializers import listing_out
from ..services import assets as svc
from ..services import listing as lst
from ..services.workflow import set_stage

router = APIRouter(prefix="/api", tags=["business"])


# --------------------------------------------------------------- listings
def _stats(db: Session, coll: Collection) -> dict:
    kinds = dict(
        db.execute(
            select(Asset.kind, func.count(Asset.id))
            .where(Asset.collection_id == coll.id, Asset.status.notin_(("rejected", "failed")))
            .group_by(Asset.kind)
        ).all()
    )
    best = svc.best_versions(db, coll.id)
    return {
        "illustrations": len(best),
        "stickers": kinds.get("sticker", 0),
        "sticker_sheets": kinds.get("sticker_sheet", 0),
        "patterns": kinds.get("pattern", 0),
        "papers": kinds.get("paper", 0),
        "dimensions": sorted({f"{a.width}x{a.height} px" for a in best}),
        "upscaled": sum(1 for a in best if a.upscaled),
    }


class GenerateListingIn(BaseModel):
    collection_id: int
    marketplaces: list[str] = Field(min_length=1)


class ListingPatch(BaseModel):
    fields: dict | None = None
    status: str | None = Field(default=None, pattern="^(draft|needs_review)$")


@router.post("/listings/generate", status_code=201)
def generate_listings(
    body: GenerateListingIn, p: Principal = Depends(require("listings:write")), db: Session = Depends(get_db)
):
    coll = svc.get_collection(db, p, body.collection_id)
    project = db.get(Project, coll.project_id)
    stats = _stats(db, coll)
    out = []
    for mk in body.marketplaces:
        if mk not in lst.MARKETPLACES:
            raise HTTPException(422, f"Unsupported marketplace {mk}")
        fields = lst.generate(mk, coll, project, stats)
        item = Listing(
            tenant_id=p.tenant_id,
            collection_id=coll.id,
            marketplace=mk,
            fields=fields,
            source="agent" if p.kind == "api_key" else "template",
        )
        db.add(item)
        db.flush()
        out.append(listing_out(item, coll.name))
    set_stage(db, coll, "listing", "completed", f"{len(out)} draft(s)")
    audit(db, p, "listing.generate", "collection", coll.id, f"Generated {len(out)} listing draft(s) for {coll.name}")
    return out


@router.get("/listings")
def list_listings(
    collection_id: int | None = None, p: Principal = Depends(require("listings:read")), db: Session = Depends(get_db)
):
    q = (
        select(Listing, Collection.name)
        .join(Collection, Collection.id == Listing.collection_id)
        .where(Listing.tenant_id == p.tenant_id)
    )
    if collection_id:
        q = q.where(Listing.collection_id == collection_id)
    return [listing_out(item, name) for item, name in db.execute(q.order_by(Listing.id.desc())).all()]


def _listing(db: Session, p: Principal, listing_id: int) -> Listing:
    item = db.get(Listing, listing_id)
    if not item or item.tenant_id != p.tenant_id:
        raise HTTPException(404, "Listing not found")
    return item


@router.get("/listings/export")
def export_listings(
    format: str = "json",
    collection_id: int | None = None,
    p: Principal = Depends(require("listings:read")),
    db: Session = Depends(get_db),
):
    rows = list_listings(collection_id, p, db)
    if format == "csv":
        return Response(
            lst.to_csv(rows),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="listings.csv"'},
        )
    return Response(
        json.dumps(rows, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="listings.json"'},
    )


@router.get("/listings/{listing_id}")
def get_listing(listing_id: int, p: Principal = Depends(require("listings:read")), db: Session = Depends(get_db)):
    item = _listing(db, p, listing_id)
    out = listing_out(item, db.get(Collection, item.collection_id).name)
    out["issues"] = lst.validate(item.marketplace, item.fields)
    return out


@router.patch("/listings/{listing_id}")
def update_listing(
    listing_id: int,
    body: ListingPatch,
    p: Principal = Depends(require("listings:write")),
    db: Session = Depends(get_db),
):
    item = _listing(db, p, listing_id)
    if item.status == "approved" and not p.is_owner:
        raise HTTPException(409, "Approved listings can only be changed by the owner")
    if body.fields is not None:
        item.fields = {**item.fields, **body.fields}
        flag_modified(item, "fields")
        if item.status == "approved":
            item.status = "draft"  # edits after approval require re-approval
    if body.status:
        item.status = body.status
    audit(db, p, "listing.update", "listing", item.id, f"Edited {item.marketplace} listing #{item.id}")
    out = listing_out(item, db.get(Collection, item.collection_id).name)
    out["issues"] = lst.validate(item.marketplace, item.fields)
    return out


@router.delete("/listings/{listing_id}")
def delete_listing(listing_id: int, p: Principal = Depends(require("listings:write")), db: Session = Depends(get_db)):
    item = _listing(db, p, listing_id)
    db.delete(item)
    audit(db, p, "listing.delete", "listing", listing_id, f"Deleted listing #{listing_id}")
    return {"ok": True}


# -------------------------------------------------------------- approvals
class ApprovalIn(BaseModel):
    target_type: str = Field(pattern="^(collection|listing|asset|package)$")
    target_id: int
    title: str = Field(default="", max_length=255)
    note: str = Field(default="", max_length=4000)


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    note: str = Field(default="", max_length=4000)


def _check_target(db: Session, p: Principal, t: str, tid: int):
    if t == "collection":
        return svc.get_collection(db, p, tid)
    if t == "listing":
        return _listing(db, p, tid)
    return svc.get_asset(db, p, tid)


@router.post("/approvals", status_code=201)
def request_approval(
    body: ApprovalIn, p: Principal = Depends(require("approvals:request")), db: Session = Depends(get_db)
):
    target = _check_target(db, p, body.target_type, body.target_id)
    ar = ApprovalRequest(
        tenant_id=p.tenant_id,
        target_type=body.target_type,
        target_id=body.target_id,
        title=body.title or f"{body.target_type} #{body.target_id}",
        note=body.note,
        requested_by=p.label,
    )
    db.add(ar)
    if body.target_type == "listing":
        target.status = "needs_review"
    if body.target_type == "collection":
        set_stage(db, target, "approval", "needs_review", "approval requested")
    db.flush()
    audit(db, p, "approval.request", body.target_type, body.target_id, f"Approval requested: {ar.title}")
    return _approval_out(ar)


def _approval_out(a: ApprovalRequest) -> dict:
    return {
        "id": a.id,
        "target_type": a.target_type,
        "target_id": a.target_id,
        "title": a.title,
        "note": a.note,
        "requested_by": a.requested_by,
        "status": a.status,
        "decision_note": a.decision_note,
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


@router.get("/approvals")
def list_approvals(
    status: str | None = None, p: Principal = Depends(require("projects:read")), db: Session = Depends(get_db)
):
    q = select(ApprovalRequest).where(ApprovalRequest.tenant_id == p.tenant_id)
    if status:
        q = q.where(ApprovalRequest.status == status)
    return [_approval_out(a) for a in db.scalars(q.order_by(ApprovalRequest.id.desc()).limit(500)).all()]


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: int, body: DecisionIn, p: Principal = Depends(require_owner), db: Session = Depends(get_db)):
    ar = db.get(ApprovalRequest, approval_id)
    if not ar or ar.tenant_id != p.tenant_id:
        raise HTTPException(404, "Approval request not found")
    if ar.status != "pending":
        raise HTTPException(409, "Already decided")
    ar.status, ar.decision_note, ar.decided_at = body.decision, body.note, datetime.now(UTC)
    target = _check_target(db, p, ar.target_type, ar.target_id)
    approved = body.decision == "approved"
    if ar.target_type == "listing":
        target.status = "approved" if approved else "rejected"
    elif ar.target_type == "collection":
        set_stage(db, target, "approval", "approved" if approved else "needs_review", body.note or body.decision)
    else:
        target.status = "approved" if approved else "rejected"
    audit(db, p, f"approval.{body.decision}", ar.target_type, ar.target_id, f"{body.decision}: {ar.title}")
    return _approval_out(ar)


# ---------------------------------------------------------------- API keys
class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    agent_role: str = Field(default="", max_length=100)
    scopes: list[str] = Field(default_factory=list)
    rate_limit_per_min: int | None = Field(default=None, ge=1, le=10000)


def _key_out(k: ApiKey) -> dict:
    return {
        "id": k.id,
        "name": k.name,
        "agent_role": k.agent_role,
        "prefix": k.prefix,
        "scopes": k.scopes,
        "rate_limit_per_min": k.rate_limit_per_min,
        "active": k.active,
        "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
        "created_at": k.created_at.isoformat() if k.created_at else None,
        "revoked_at": k.revoked_at.isoformat() if k.revoked_at else None,
    }


@router.get("/api-keys")
def list_keys(p: Principal = Depends(require_owner), db: Session = Depends(get_db)):
    return [
        _key_out(k)
        for k in db.scalars(select(ApiKey).where(ApiKey.tenant_id == p.tenant_id).order_by(ApiKey.id.desc())).all()
    ]


@router.post("/api-keys", status_code=201)
def create_key(body: ApiKeyIn, p: Principal = Depends(require_owner), db: Session = Depends(get_db)):
    scopes = body.scopes or AGENT_ROLE_PRESETS.get(body.agent_role, [])
    unknown = [s for s in scopes if s not in SCOPES]
    if unknown or not scopes:
        raise HTTPException(422, f"Unknown or empty scopes: {unknown}")
    raw, prefix, h = generate_api_key()
    k = ApiKey(
        tenant_id=p.tenant_id,
        name=body.name,
        agent_role=body.agent_role,
        prefix=prefix,
        key_hash=h,
        scopes=sorted(set(scopes)),
        rate_limit_per_min=body.rate_limit_per_min,
    )
    db.add(k)
    db.flush()
    audit(db, p, "api_key.create", "api_key", k.id, f"Created API key '{k.name}'", details={"scopes": k.scopes})
    return {**_key_out(k), "key": raw, "warning": "Copy this key now. It will not be shown again."}


@router.post("/api-keys/{key_id}/revoke")
def revoke_key(key_id: int, p: Principal = Depends(require_owner), db: Session = Depends(get_db)):
    k = db.get(ApiKey, key_id)
    if not k or k.tenant_id != p.tenant_id:
        raise HTTPException(404, "API key not found")
    k.active, k.revoked_at = False, datetime.now(UTC)
    audit(db, p, "api_key.revoke", "api_key", k.id, f"Revoked API key '{k.name}'")
    return _key_out(k)


# ------------------------------------------------------------------- admin
@router.get("/admin/overview")
def admin_overview(p: Principal = Depends(require_owner), db: Session = Depends(get_db)):
    tenants = db.scalars(select(Tenant)).all()
    since = datetime.now(UTC) - timedelta(days=30)
    usage = db.execute(
        select(UsageEvent.metric, func.sum(UsageEvent.quantity), func.count(UsageEvent.id))
        .where(UsageEvent.tenant_id == p.tenant_id, UsageEvent.created_at >= since)
        .group_by(UsageEvent.metric)
    ).all()
    s = get_settings()
    return {
        "tenants": [
            {
                "id": t.id,
                "name": t.name,
                "slug": t.slug,
                "plan": t.plan,
                "active": t.active,
                "storage_bytes": storage.usage_bytes(t.id),
            }
            for t in tenants
        ],
        "usage_30d": [{"metric": m, "total": float(q or 0), "events": n} for m, q, n in usage],
        "config": {
            "environment": s.environment,
            "public_registration": False,
            "billing": "not implemented",
            "job_mode": s.job_mode,
            "job_workers": s.job_workers,
            "rembg_model": s.rembg_model,
            "upscale_provider": s.upscale_provider,
            "storage_quota_mb": s.storage_quota_mb,
            "retention_days_packages": s.retention_days_packages,
            "retention_days_failed_jobs": s.retention_days_failed_jobs,
            "database": s.database_url.split(":", 1)[0],
        },
    }


@router.post("/admin/retention/run")
def run_retention(request: Request, p: Principal = Depends(require_owner), db: Session = Depends(get_db)):
    result = apply_retention(db, p.tenant_id)
    audit(db, p, "admin.retention", "tenant", p.tenant_id, f"Retention cleanup: {result}")
    return result


def apply_retention(db: Session, tenant_id: int | None = None) -> dict:
    s = get_settings()
    now = datetime.now(UTC)
    removed_pkgs = removed_jobs = 0
    if s.retention_days_packages > 0:
        cutoff = now - timedelta(days=s.retention_days_packages)
        q = select(Asset).where(Asset.kind == "package", Asset.created_at < cutoff)
        if tenant_id:
            q = q.where(Asset.tenant_id == tenant_id)
        for a in db.scalars(q).all():
            svc.delete_asset_files(a)
            db.delete(a)
            removed_pkgs += 1
    if s.retention_days_failed_jobs > 0:
        cutoff = now - timedelta(days=s.retention_days_failed_jobs)
        q = select(Job).where(Job.status == "failed", Job.created_at < cutoff)
        if tenant_id:
            q = q.where(Job.tenant_id == tenant_id)
        for j in db.scalars(q).all():
            db.delete(j)
            removed_jobs += 1
    db.commit()
    return {"packages_removed": removed_pkgs, "failed_jobs_removed": removed_jobs}
