from __future__ import annotations

from .models import Asset, Collection, Job, Listing, Project


def asset_out(a: Asset) -> dict:
    meta = dict(a.meta or {})
    meta.pop("raw_key", None)  # internal storage key, never exposed
    is_image = a.mime.startswith("image/")
    return {
        "id": a.id,
        "kind": a.kind,
        "name": a.name,
        "original_filename": a.original_filename,
        "project_id": a.project_id,
        "collection_id": a.collection_id,
        "parent_id": a.parent_id,
        "mime": a.mime,
        "format": a.fmt,
        "width": a.width,
        "height": a.height,
        "native_width": a.native_width,
        "native_height": a.native_height,
        "upscaled": a.upscaled,
        "upscale_method": a.upscale_method,
        "dpi": a.dpi,
        "size_bytes": a.size_bytes,
        "has_alpha": a.has_alpha,
        "transparent_ratio": a.transparent_ratio,
        "sha256": a.sha256,
        "sequence": a.sequence,
        "status": a.status,
        "watermarked": a.watermarked,
        "regions": a.regions or [],
        "qc": a.qc or {},
        "meta": meta,
        "file_url": f"/api/assets/{a.id}/file",
        "thumb_url": f"/api/assets/{a.id}/thumb" if is_image else None,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def collection_out(c: Collection, counts: dict | None = None) -> dict:
    return {
        "id": c.id,
        "project_id": c.project_id,
        "name": c.name,
        "slug": c.slug,
        "description": c.description,
        "theme": c.theme,
        "season": c.season,
        "palette": c.palette or [],
        "target_count": c.target_count,
        "position": c.position,
        "status": c.status,
        "workflow": c.workflow or {},
        "settings": c.settings or {},
        "counts": counts or {},
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def project_out(p: Project, collections: list[dict] | None = None) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "slug": p.slug,
        "description": p.description,
        "status": p.status,
        "palette": p.palette or [],
        "collections": collections,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def job_out(j: Job) -> dict:
    return {
        "id": j.id,
        "type": j.type,
        "status": j.status,
        "params": j.params,
        "result": j.result,
        "error": j.error,
        "progress": j.progress,
        "attempts": j.attempts,
        "collection_id": j.collection_id,
        "created_by": j.created_by,
        "created_at": j.created_at.isoformat() if j.created_at else None,
        "started_at": j.started_at.isoformat() if j.started_at else None,
        "finished_at": j.finished_at.isoformat() if j.finished_at else None,
    }


def listing_out(item: Listing, collection_name: str = "") -> dict:
    return {
        "id": item.id,
        "collection_id": item.collection_id,
        "collection": collection_name,
        "marketplace": item.marketplace,
        "status": item.status,
        "fields": item.fields,
        "source": item.source,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }
