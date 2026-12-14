"""Image import, asset browsing and clipart-sheet region editing."""

from __future__ import annotations

import io
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from .. import storage
from ..audit import audit, track_usage
from ..config import get_settings
from ..db import get_db
from ..imaging import io as imio
from ..imaging.background import apply_brush_strokes
from ..imaging.separation import Region, detect_regions, split_region, union
from ..models import Asset
from ..security import Principal, require
from ..serializers import asset_out
from ..services import assets as svc
from ..services.workflow import set_stage

router = APIRouter(prefix="/api", tags=["assets"])


# ----------------------------------------------------------------- upload
@router.post("/uploads", status_code=201)
async def upload_images(
    request: Request,
    files: list[UploadFile] = File(...),
    project_id: int = Form(...),
    collection_id: int | None = Form(None),
    allow_duplicates: bool = Form(False),
    p: Principal = Depends(require("assets:write")),
    db: Session = Depends(get_db),
):
    s = get_settings()
    project = svc.get_project(db, p, project_id)
    coll = svc.get_collection(db, p, collection_id) if collection_id else None
    if coll and coll.project_id != project.id:
        raise HTTPException(422, "Collection does not belong to that project")
    if len(files) > s.max_files_per_upload:
        raise HTTPException(413, f"At most {s.max_files_per_upload} files per upload")
    used = db.scalar(select(func.coalesce(func.sum(Asset.size_bytes), 0)).where(Asset.tenant_id == p.tenant_id)) or 0
    quota = s.storage_quota_mb * 1024 * 1024
    max_bytes = s.max_upload_mb * 1024 * 1024
    results = []
    for f in files:
        name = Path(f.filename or "upload").name[:255]
        entry: dict = {"filename": name}
        ext = Path(name).suffix.lower()
        if ext not in imio.ALLOWED_EXTENSIONS:
            entry["error"] = f"Unsupported file type '{ext or '?'}'. Use PNG, JPG, JPEG or WebP."
            results.append(entry)
            continue
        data = await f.read(max_bytes + 1)
        if len(data) > max_bytes:
            entry["error"] = f"File exceeds {s.max_upload_mb} MB upload limit"
            results.append(entry)
            continue
        if used + len(data) > quota:
            entry["error"] = "Storage quota exceeded"
            results.append(entry)
            continue
        try:
            im = imio.open_validated(data)
            info = imio.inspect(data, im)
        except imio.ImageValidationError as e:
            entry["error"] = str(e)
            results.append(entry)
            continue
        exact = db.scalar(
            select(Asset).where(Asset.tenant_id == p.tenant_id, Asset.kind == "source", Asset.sha256 == info.sha256)
        )
        similar = []
        if not exact:
            for aid, ph in db.execute(
                select(Asset.id, Asset.phash).where(Asset.tenant_id == p.tenant_id, Asset.kind == "source")
            ).all():
                if imio.hamming(ph, info.phash) <= s.duplicate_hash_distance:
                    similar.append(aid)
        if exact and not allow_duplicates:
            entry.update(duplicate_of=exact.id, error="Exact duplicate of an existing upload (skipped)")
            results.append(entry)
            continue
        # Preserve the original bytes exactly as uploaded.
        key = storage.new_key(p.tenant_id, "source", {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[info.format])
        storage.write_bytes(key, data)
        a = Asset(
            tenant_id=p.tenant_id,
            project_id=project.id,
            collection_id=coll.id if coll else None,
            kind="source",
            name=Path(name).stem[:255],
            original_filename=name,
            storage_key=key,
            mime=info.mime,
            fmt=info.format,
            width=info.width,
            height=info.height,
            native_width=info.width,
            native_height=info.height,
            dpi=info.dpi,
            size_bytes=info.size_bytes,
            has_alpha=info.has_alpha,
            transparent_ratio=info.transparent_ratio,
            sha256=info.sha256,
            phash=info.phash,
            status="queued",
            meta={"similar_to": similar} if similar else {},
        )
        db.add(a)
        db.flush()
        used += len(data)
        track_usage(db, p.tenant_id, "upload_bytes", len(data))
        entry.update(asset=asset_out(a), similar_to=similar)
        results.append(entry)
    ok = [r for r in results if "asset" in r]
    if ok and coll:
        set_stage(db, coll, "import", "completed", f"{len(ok)} image(s) imported")
    audit(
        db,
        p,
        "asset.upload",
        "project",
        project.id,
        f"Imported {len(ok)} of {len(files)} image(s)",
        details={"files": [r["filename"] for r in results][:50]},
        ip=request.client.host if request.client else "",
    )
    return {"results": results, "imported": len(ok), "rejected": len(results) - len(ok)}


# ----------------------------------------------------------------- browse
@router.get("/assets")
def list_assets(
    collection_id: int | None = None,
    project_id: int | None = None,
    kind: str | None = None,
    status: str | None = None,
    parent_id: int | None = None,
    limit: int = 500,
    p: Principal = Depends(require("assets:read")),
    db: Session = Depends(get_db),
):
    q = select(Asset).where(Asset.tenant_id == p.tenant_id)
    if collection_id:
        q = q.where(Asset.collection_id == collection_id)
    if project_id:
        q = q.where(Asset.project_id == project_id)
    if kind:
        q = q.where(Asset.kind.in_(kind.split(",")))
    if status:
        q = q.where(Asset.status.in_(status.split(",")))
    if parent_id:
        q = q.where(Asset.parent_id == parent_id)
    rows = db.scalars(q.order_by(Asset.sequence, Asset.id).limit(min(limit, 2000))).all()
    return [asset_out(a) for a in rows]


@router.get("/assets/{asset_id}")
def get_asset(asset_id: int, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)):
    return asset_out(svc.get_asset(db, p, asset_id))


@router.get("/assets/{asset_id}/file")
def asset_file(
    asset_id: int, download: bool = False, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)
):
    a = svc.get_asset(db, p, asset_id)
    path = storage.resolve(a.storage_key)
    if not path.exists():
        raise HTTPException(410, "File missing from storage")
    ext = path.suffix
    fname = (a.meta or {}).get("download_name") or f"{a.kind}-{a.id}{ext}"
    return FileResponse(
        path,
        media_type=a.mime,
        filename=fname if download else None,
        headers={"Cache-Control": "private, max-age=60", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/assets/{asset_id}/thumb")
def asset_thumb(
    asset_id: int, size: int = 512, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)
):
    a = svc.get_asset(db, p, asset_id)
    if not a.mime.startswith("image/"):
        raise HTTPException(404, "No thumbnail for this file type")
    size = 512 if size not in (256, 512, 1024) else size
    tkey = a.storage_key + (".thumb.webp" if size == 512 else f".thumb{size}.webp")
    tpath = storage.resolve(tkey)
    if not tpath.exists():
        im = svc.load_image(a)
        storage.write_bytes(tkey, imio.thumbnail_bytes(im, size))
    return FileResponse(tpath, media_type="image/webp", headers={"Cache-Control": "private, max-age=300"})


class AssetPatch(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    collection_id: int | None = None
    sequence: int | None = Field(default=None, ge=0, le=100000)


@router.patch("/assets/{asset_id}")
def update_asset(
    asset_id: int, body: AssetPatch, p: Principal = Depends(require("assets:write")), db: Session = Depends(get_db)
):
    a = svc.get_asset(db, p, asset_id)
    data = body.model_dump(exclude_unset=True)
    if "collection_id" in data and data["collection_id"] is not None:
        c = svc.get_collection(db, p, data["collection_id"])
        a.project_id = c.project_id
    for k, v in data.items():
        setattr(a, k, v)
    audit(db, p, "asset.update", "asset", a.id, f"Updated {a.kind} #{a.id}", details=data)
    return asset_out(a)


@router.delete("/assets/{asset_id}")
def delete_asset(asset_id: int, p: Principal = Depends(require("assets:write")), db: Session = Depends(get_db)):
    a = svc.get_asset(db, p, asset_id)
    if a.kind == "source" and not p.is_owner:
        raise HTTPException(403, "Only the owner can delete original uploads")
    for child in db.scalars(select(Asset).where(Asset.parent_id == a.id)).all():
        child.parent_id = None
    svc.delete_asset_files(a)
    db.delete(a)
    audit(db, p, "asset.delete", "asset", asset_id, f"Deleted {a.kind} #{asset_id}")
    return {"ok": True}


class DecisionIn(BaseModel):
    decision: str  # approve | reject | reset
    note: str = Field(default="", max_length=1000)


@router.post("/assets/{asset_id}/review")
def review_asset(
    asset_id: int, body: DecisionIn, p: Principal = Depends(require("qc:write")), db: Session = Depends(get_db)
):
    a = svc.get_asset(db, p, asset_id)
    if body.decision == "approve":
        if not p.is_owner:
            raise HTTPException(403, "Only the owner can approve assets; agents may flag for review")
        a.status = "approved"
    elif body.decision == "reject":
        a.status = "rejected"
    elif body.decision == "reset":
        a.status = "needs_review"
    else:
        raise HTTPException(422, "decision must be approve, reject or reset")
    a.qc = {**(a.qc or {}), "decision": body.decision, "note": body.note, "decided_by": p.label}
    flag_modified(a, "qc")
    audit(db, p, f"qc.{body.decision}", "asset", a.id, f"{body.decision} {a.kind} #{a.id}", details={"note": body.note})
    return asset_out(a)


# ------------------------------------------------------- region editing
class DetectIn(BaseModel):
    method: str = "auto"
    sensitivity: int = Field(default=50, ge=0, le=100)
    merge_gap: int | None = Field(default=None, ge=0, le=500)
    min_area_ratio: float | None = Field(default=None, ge=0, le=0.5)
    grid_rows: int = Field(default=0, ge=0, le=50)
    grid_cols: int = Field(default=0, ge=0, le=50)


class RegionModel(BaseModel):
    x: int
    y: int
    w: int = Field(gt=0)
    h: int = Field(gt=0)
    label: str = Field(default="", max_length=120)
    method: str = "manual"
    score: float = 1.0


class RegionsIn(BaseModel):
    regions: list[RegionModel] = Field(max_length=500)


class SplitIn(BaseModel):
    index: int = Field(ge=0)
    axis: str = "auto"
    at: int | None = None


class MergeIn(BaseModel):
    indices: list[int] = Field(min_length=2)


def _source(db: Session, p: Principal, asset_id: int) -> Asset:
    a = svc.get_asset(db, p, asset_id)
    if a.kind != "source":
        raise HTTPException(422, "Region editing applies to source images")
    return a


def _save_regions(db: Session, a: Asset, regions: list[Region]) -> dict:
    a.regions = [r.clamp(a.width, a.height).to_dict() for r in regions]
    flag_modified(a, "regions")
    db.commit()
    return {
        "asset_id": a.id,
        "regions": a.regions,
        "width": a.width,
        "height": a.height,
        "detection": (a.meta or {}).get("detection"),
    }


@router.get("/assets/{asset_id}/regions")
def get_regions(asset_id: int, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)):
    a = _source(db, p, asset_id)
    return {
        "asset_id": a.id,
        "regions": a.regions or [],
        "width": a.width,
        "height": a.height,
        "detection": (a.meta or {}).get("detection"),
    }


@router.post("/assets/{asset_id}/detect")
def detect(
    asset_id: int, body: DetectIn, p: Principal = Depends(require("assets:write")), db: Session = Depends(get_db)
):
    a = _source(db, p, asset_id)
    try:
        regions, info = detect_regions(
            svc.load_image(a),
            body.method,
            body.sensitivity,
            body.min_area_ratio,
            body.merge_gap,
            body.grid_rows,
            body.grid_cols,
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    a.meta = {**(a.meta or {}), "detection": {**info, **body.model_dump()}}
    flag_modified(a, "meta")
    a.status = "needs_review" if not regions else "completed"
    if a.collection_id:
        set_stage(
            db,
            _coll(db, a),
            "detect",
            "completed" if regions else "needs_review",
            f"{len(regions)} region(s) on source #{a.id}",
        )
    out = _save_regions(db, a, regions)
    audit(db, p, "separation.detect", "asset", a.id, f"Detected {len(regions)} illustration(s)", details=info)
    return out


def _coll(db: Session, a: Asset):
    from ..models import Collection

    return db.get(Collection, a.collection_id) if a.collection_id else None


@router.put("/assets/{asset_id}/regions")
def put_regions(
    asset_id: int, body: RegionsIn, p: Principal = Depends(require("assets:write")), db: Session = Depends(get_db)
):
    a = _source(db, p, asset_id)
    return _save_regions(db, a, [Region.from_dict(r.model_dump()) for r in body.regions])


@router.post("/assets/{asset_id}/regions/split")
def split(asset_id: int, body: SplitIn, p: Principal = Depends(require("assets:write")), db: Session = Depends(get_db)):
    a = _source(db, p, asset_id)
    regions = [Region.from_dict(r) for r in (a.regions or [])]
    if body.index >= len(regions):
        raise HTTPException(404, "Region index out of range")
    try:
        parts = split_region(svc.load_image(a), regions[body.index], body.axis, body.at)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    regions[body.index : body.index + 1] = parts
    return _save_regions(db, a, regions)


@router.post("/assets/{asset_id}/regions/merge")
def merge(asset_id: int, body: MergeIn, p: Principal = Depends(require("assets:write")), db: Session = Depends(get_db)):
    a = _source(db, p, asset_id)
    regions = [Region.from_dict(r) for r in (a.regions or [])]
    idx = sorted(set(body.indices))
    if any(i >= len(regions) or i < 0 for i in idx):
        raise HTTPException(404, "Region index out of range")
    merged = union([regions[i] for i in idx])
    keep = [r for i, r in enumerate(regions) if i not in idx]
    keep.insert(idx[0], merged)
    return _save_regions(db, a, keep)


@router.get("/assets/{asset_id}/compare")
def duplicates(asset_id: int, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)):
    a = svc.get_asset(db, p, asset_id)
    rows = db.execute(
        select(Asset.id, Asset.phash, Asset.kind).where(
            Asset.tenant_id == p.tenant_id, Asset.id != a.id, Asset.kind == a.kind
        )
    ).all()
    d = get_settings().duplicate_hash_distance
    return {
        "asset_id": a.id,
        "near_duplicates": [
            {"id": i, "distance": imio.hamming(a.phash, h)} for i, h, _ in rows if imio.hamming(a.phash, h) <= d
        ],
    }


# ----------------------------------------------------------- brush edits
class Stroke(BaseModel):
    mode: str
    radius: int = Field(default=12, ge=1, le=500)
    hardness: float = Field(default=0.8, ge=0, le=1)
    points: list[list[float]] = Field(max_length=5000)


class BrushIn(BaseModel):
    strokes: list[Stroke] = Field(min_length=1, max_length=500)


@router.post("/assets/{asset_id}/brush")
def brush(asset_id: int, body: BrushIn, p: Principal = Depends(require("assets:write")), db: Session = Depends(get_db)):
    """Manual erase/restore on a cut-out. Restore pulls pixels from the parent image."""
    a = svc.get_asset(db, p, asset_id)
    if a.kind not in ("cutout", "enhanced", "sticker"):
        raise HTTPException(422, "Brush editing applies to cut-outs, enhanced images and stickers")
    parent = db.get(Asset, a.parent_id) if a.parent_id else None
    current = svc.load_image(a)
    original = svc.load_image(parent) if parent else current
    try:
        strokes = [s.model_dump() for s in body.strokes]
        out = apply_brush_strokes(current, original, strokes)
        raw_key = (a.meta or {}).get("raw_key")
        if raw_key:  # keep the un-refined matte in sync so later refinements keep manual edits
            raw = imio.normalize(imio.open_validated(storage.resolve(raw_key).read_bytes()))
            storage.write_bytes(raw_key, imio.encode(apply_brush_strokes(raw, original, strokes), "PNG"))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    svc.replace_image(a, out)
    a.meta = {**(a.meta or {}), "brush_edits": int((a.meta or {}).get("brush_edits", 0)) + len(body.strokes)}
    flag_modified(a, "meta")
    audit(db, p, "background.brush", "asset", a.id, f"{len(body.strokes)} brush stroke(s) on #{a.id}")
    return asset_out(a)


@router.get("/assets/{asset_id}/download")
def download(asset_id: int, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)):
    a = svc.get_asset(db, p, asset_id)
    data = svc.read_bytes(a)
    if data is None:
        raise HTTPException(410, "File missing from storage")
    ext = Path(a.storage_key).suffix
    name = (a.meta or {}).get("download_name") or f"{a.kind}-{a.id}{ext}"
    if a.kind == "package":
        audit(db, p, "package.download", "asset", a.id, f"Downloaded {name}")
    return Response(
        content=io.BytesIO(data).getvalue(),
        media_type=a.mime,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
