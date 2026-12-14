"""Dashboard, projects and collections."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import storage
from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..imaging.packaging import slugify
from ..models import STATUSES, WORKFLOW_STAGES, Asset, AuditLog, Collection, Job, Listing, Project
from ..security import AGENT_ROLE_PRESETS, SCOPES, Principal, require
from ..serializers import collection_out, project_out
from ..services import assets as svc
from ..services.workflow import init_workflow, set_stage

router = APIRouter(prefix="/api", tags=["core"])

SEASONS = [
    "Christmas",
    "Halloween",
    "Valentine's Day",
    "Easter",
    "Thanksgiving",
    "Spring",
    "Summer",
    "Autumn",
    "Winter",
    "Evergreen",
]


# ------------------------------------------------------------------ meta
@router.get("/meta")
def meta(_: Principal = Depends(require("projects:read"))):
    from ..imaging import background, paper, pattern, separation
    from ..imaging.enhance import PRESETS
    from ..services.listing import MARKETPLACES

    return {
        "statuses": list(STATUSES) + ["rejected"],
        "workflow_stages": [{"key": k, "label": label} for k, label in WORKFLOW_STAGES],
        "seasons": SEASONS,
        "separation_methods": list(separation.METHODS),
        "background_methods": list(background.METHODS),
        "ai_background_available": background.ai_available(),
        "rembg_model": get_settings().rembg_model,
        "enhance_presets": list(PRESETS),
        "upscale_provider": get_settings().upscale_provider,
        "pattern_layouts": list(pattern.LAYOUTS),
        "pattern_sizes": list(pattern.SIZE_PRESETS),
        "paper_styles": list(paper.STYLES),
        "paper_textures": list(paper.TEXTURES),
        "marketplaces": {k: v["label"] for k, v in MARKETPLACES.items()},
        "scopes": SCOPES,
        "agent_roles": AGENT_ROLE_PRESETS,
        "limits": {
            "max_upload_mb": get_settings().max_upload_mb,
            "max_files_per_upload": get_settings().max_files_per_upload,
            "max_output_pixels": get_settings().max_output_pixels,
        },
    }


# ------------------------------------------------------------- dashboard
@router.get("/dashboard")
def dashboard(p: Principal = Depends(require("dashboard:read")), db: Session = Depends(get_db)):
    t = p.tenant_id

    def count(model, *where) -> int:
        return db.scalar(select(func.count(model.id)).where(model.tenant_id == t, *where)) or 0

    kinds = dict(
        db.execute(select(Asset.kind, func.count(Asset.id)).where(Asset.tenant_id == t).group_by(Asset.kind)).all()
    )
    job_status = dict(
        db.execute(select(Job.status, func.count(Job.id)).where(Job.tenant_id == t).group_by(Job.status)).all()
    )
    db_bytes = db.scalar(select(func.coalesce(func.sum(Asset.size_bytes), 0)).where(Asset.tenant_id == t)) or 0
    completed_products = count(Collection, Collection.status.in_(("completed", "approved")))
    recent = db.scalars(select(AuditLog).where(AuditLog.tenant_id == t).order_by(AuditLog.id.desc()).limit(15)).all()
    quota = get_settings().storage_quota_mb * 1024 * 1024
    disk = storage.usage_bytes(t)
    return {
        "stats": {
            "projects": count(Project),
            "collections": count(Collection),
            "imported_images": kinds.get("source", 0),
            "processed_illustrations": (kinds.get("illustration", 0)),
            "cutouts": kinds.get("cutout", 0),
            "enhanced": kinds.get("enhanced", 0),
            "stickers": kinds.get("sticker", 0),
            "patterns": kinds.get("pattern", 0),
            "papers": kinds.get("paper", 0),
            "previews": kinds.get("preview", 0),
            "completed_products": completed_products,
            "exported_bundles": kinds.get("package", 0),
            "listings": count(Listing),
            "jobs_total": sum(job_status.values()),
            "jobs_by_status": job_status,
            "jobs_active": job_status.get("queued", 0) + job_status.get("processing", 0),
            "storage_bytes": max(db_bytes, disk),
            "storage_quota_bytes": quota,
        },
        "recent_activity": [
            {
                "id": r.id,
                "action": r.action,
                "summary": r.summary,
                "actor": r.actor_id,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "created_at": r.created_at.isoformat(),
            }
            for r in recent
        ],
    }


# -------------------------------------------------------------- projects
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=5000)
    palette: list[str] = Field(default_factory=list, max_length=12)
    status: str | None = None


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    project_id: int | None = None
    description: str = Field(default="", max_length=5000)
    theme: str = Field(default="", max_length=255)
    season: str = Field(default="", max_length=50)
    palette: list[str] = Field(default_factory=list, max_length=12)
    target_count: int = Field(default=0, ge=0, le=10000)
    settings: dict | None = None


class CollectionPatch(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    theme: str | None = Field(default=None, max_length=255)
    season: str | None = Field(default=None, max_length=50)
    palette: list[str] | None = Field(default=None, max_length=12)
    target_count: int | None = Field(default=None, ge=0, le=10000)
    settings: dict | None = None
    position: int | None = None


class StageIn(BaseModel):
    status: str
    note: str = Field(default="", max_length=300)


def _counts(db: Session, collection_ids: list[int]) -> dict[int, dict]:
    out: dict[int, dict] = {i: {} for i in collection_ids}
    if not collection_ids:
        return out
    rows = db.execute(
        select(Asset.collection_id, Asset.kind, func.count(Asset.id))
        .where(Asset.collection_id.in_(collection_ids))
        .group_by(Asset.collection_id, Asset.kind)
    ).all()
    for cid, kind, n in rows:
        out[cid][kind] = n
    return out


@router.get("/projects")
def list_projects(p: Principal = Depends(require("projects:read")), db: Session = Depends(get_db)):
    projects = db.scalars(select(Project).where(Project.tenant_id == p.tenant_id).order_by(Project.id.desc())).all()
    ids = [c.id for pr in projects for c in pr.collections]
    counts = _counts(db, ids)
    return [project_out(pr, [collection_out(c, counts.get(c.id)) for c in pr.collections]) for pr in projects]


@router.post("/projects", status_code=201)
def create_project(
    body: ProjectIn, request: Request, p: Principal = Depends(require("projects:write")), db: Session = Depends(get_db)
):
    pr = Project(
        tenant_id=p.tenant_id,
        name=body.name.strip(),
        slug=slugify(body.name),
        description=body.description,
        palette=body.palette,
    )
    db.add(pr)
    db.flush()
    audit(
        db,
        p,
        "project.create",
        "project",
        pr.id,
        f"Created project {pr.name}",
        ip=request.client.host if request.client else "",
    )
    return project_out(pr, [])


@router.get("/projects/{project_id}")
def get_project(project_id: int, p: Principal = Depends(require("projects:read")), db: Session = Depends(get_db)):
    pr = svc.get_project(db, p, project_id)
    counts = _counts(db, [c.id for c in pr.collections])
    return project_out(pr, [collection_out(c, counts.get(c.id)) for c in pr.collections])


@router.patch("/projects/{project_id}")
def update_project(
    project_id: int, body: ProjectIn, p: Principal = Depends(require("projects:write")), db: Session = Depends(get_db)
):
    pr = svc.get_project(db, p, project_id)
    pr.name, pr.description, pr.palette = body.name.strip(), body.description, body.palette
    pr.slug = slugify(body.name)
    if body.status:
        pr.status = body.status
    audit(db, p, "project.update", "project", pr.id, f"Updated project {pr.name}")
    return project_out(pr, None)


@router.delete("/projects/{project_id}")
def delete_project(project_id: int, p: Principal = Depends(require("projects:write")), db: Session = Depends(get_db)):
    if not p.is_owner:
        raise HTTPException(403, "Only the owner can delete projects")
    pr = svc.get_project(db, p, project_id)
    for a in db.scalars(select(Asset).where(Asset.project_id == pr.id)).all():
        svc.delete_asset_files(a)
        db.delete(a)
    name = pr.name
    db.delete(pr)
    audit(db, p, "project.delete", "project", project_id, f"Deleted project {name}")
    return {"ok": True}


# ----------------------------------------------------------- collections
@router.get("/collections")
def list_collections(
    project_id: int | None = None, p: Principal = Depends(require("projects:read")), db: Session = Depends(get_db)
):
    q = select(Collection).where(Collection.tenant_id == p.tenant_id)
    if project_id:
        q = q.where(Collection.project_id == project_id)
    cols = db.scalars(q.order_by(Collection.project_id, Collection.position, Collection.id)).all()
    counts = _counts(db, [c.id for c in cols])
    return [collection_out(c, counts.get(c.id)) for c in cols]


@router.post("/collections", status_code=201)
def create_collection(
    body: CollectionIn, p: Principal = Depends(require("projects:write")), db: Session = Depends(get_db)
):
    if not body.project_id:
        raise HTTPException(422, "project_id is required")
    pr = svc.get_project(db, p, body.project_id)
    pos = (db.scalar(select(func.max(Collection.position)).where(Collection.project_id == pr.id)) or 0) + 1
    c = Collection(
        tenant_id=p.tenant_id,
        project_id=pr.id,
        name=body.name.strip(),
        slug=slugify(body.name),
        description=body.description,
        theme=body.theme,
        season=body.season,
        palette=body.palette or pr.palette,
        target_count=body.target_count,
        position=pos,
        workflow=init_workflow(),
        settings=body.settings or {},
    )
    db.add(c)
    db.flush()
    audit(db, p, "collection.create", "collection", c.id, f"Created collection {c.name}")
    return collection_out(c, {})


@router.get("/collections/{collection_id}")
def get_collection(collection_id: int, p: Principal = Depends(require("projects:read")), db: Session = Depends(get_db)):
    c = svc.get_collection(db, p, collection_id)
    return collection_out(c, _counts(db, [c.id])[c.id])


@router.patch("/collections/{collection_id}")
def update_collection(
    collection_id: int,
    body: CollectionPatch,
    p: Principal = Depends(require("projects:write")),
    db: Session = Depends(get_db),
):
    c = svc.get_collection(db, p, collection_id)
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        if k == "settings" and v is not None:
            c.settings = {**(c.settings or {}), **v}
        else:
            setattr(c, k, v)
    if "name" in data and data["name"]:
        c.slug = slugify(data["name"])
    audit(db, p, "collection.update", "collection", c.id, f"Updated collection {c.name}", details=list(data))
    return collection_out(c, _counts(db, [c.id])[c.id])


@router.delete("/collections/{collection_id}")
def delete_collection(
    collection_id: int, p: Principal = Depends(require("projects:write")), db: Session = Depends(get_db)
):
    if not p.is_owner:
        raise HTTPException(403, "Only the owner can delete collections")
    c = svc.get_collection(db, p, collection_id)
    for a in db.scalars(select(Asset).where(Asset.collection_id == c.id)).all():
        svc.delete_asset_files(a)
        db.delete(a)
    name = c.name
    db.delete(c)
    audit(db, p, "collection.delete", "collection", collection_id, f"Deleted collection {name}")
    return {"ok": True}


@router.put("/collections/{collection_id}/workflow/{stage}")
def set_workflow_stage(
    collection_id: int,
    stage: str,
    body: StageIn,
    p: Principal = Depends(require("projects:write")),
    db: Session = Depends(get_db),
):
    c = svc.get_collection(db, p, collection_id)
    if stage == "approval" and body.status == "approved" and not p.is_owner:
        raise HTTPException(403, "Only the owner can approve")
    try:
        set_stage(db, c, stage, body.status, body.note)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    audit(db, p, "workflow.stage", "collection", c.id, f"{c.name}: {stage} → {body.status}")
    return collection_out(c, _counts(db, [c.id])[c.id])


@router.get("/activity")
def activity(limit: int = 100, p: Principal = Depends(require("dashboard:read")), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(AuditLog).where(AuditLog.tenant_id == p.tenant_id).order_by(AuditLog.id.desc()).limit(min(limit, 500))
    ).all()
    return [
        {
            "id": r.id,
            "action": r.action,
            "summary": r.summary,
            "actor": r.actor_id,
            "actor_type": r.actor_type,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "ip": r.ip,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
