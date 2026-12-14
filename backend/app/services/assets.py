"""Asset persistence helpers."""

from __future__ import annotations

from fastapi import HTTPException
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import storage
from ..imaging import io as imio
from ..models import Asset, Collection, Project
from ..security import Principal

EXT = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
ACTIVE_STATUSES_EXCLUDE = ("rejected", "failed")


def get_asset(db: Session, p: Principal, asset_id: int) -> Asset:
    a = db.get(Asset, asset_id)
    if not a or a.tenant_id != p.tenant_id:
        raise HTTPException(404, "Asset not found")
    return a


def get_collection(db: Session, p: Principal, collection_id: int) -> Collection:
    c = db.get(Collection, collection_id)
    if not c or c.tenant_id != p.tenant_id:
        raise HTTPException(404, "Collection not found")
    return c


def get_project(db: Session, p: Principal, project_id: int) -> Project:
    pr = db.get(Project, project_id)
    if not pr or pr.tenant_id != p.tenant_id:
        raise HTTPException(404, "Project not found")
    return pr


def read_bytes(asset: Asset) -> bytes | None:
    try:
        path = storage.resolve(asset.storage_key)
    except storage.StorageError:
        return None
    return path.read_bytes() if path.exists() else None


def load_image(asset: Asset) -> Image.Image:
    data = read_bytes(asset)
    if data is None:
        raise HTTPException(410, f"File for asset {asset.id} is missing from storage")
    return imio.normalize(imio.open_validated(data))


def save_image(
    db: Session,
    *,
    tenant_id: int,
    kind: str,
    im: Image.Image,
    project_id: int | None,
    collection_id: int | None,
    parent: Asset | None = None,
    name: str = "",
    fmt: str = "PNG",
    dpi: int | None = 300,
    status: str = "completed",
    meta: dict | None = None,
    sequence: int | None = None,
    watermarked: bool = False,
    native: tuple[int, int] | None = None,
    upscale_method: str = "",
    commit: bool = False,
) -> Asset:
    data = imio.encode(im, fmt, dpi=dpi)
    info = imio.inspect(data)
    key = storage.new_key(tenant_id, kind, EXT[fmt.upper()])
    storage.write_bytes(key, data)
    a = Asset(
        tenant_id=tenant_id,
        project_id=project_id,
        collection_id=collection_id,
        parent_id=parent.id if parent else None,
        kind=kind,
        name=name or (parent.name if parent else ""),
        storage_key=key,
        mime=info.mime,
        fmt=info.format,
        width=info.width,
        height=info.height,
        native_width=native[0] if native else (parent.native_width or parent.width) if parent else info.width,
        native_height=native[1] if native else (parent.native_height or parent.height) if parent else info.height,
        upscaled=bool(upscale_method),
        upscale_method=upscale_method,
        dpi=info.dpi,
        size_bytes=info.size_bytes,
        has_alpha=info.has_alpha,
        transparent_ratio=info.transparent_ratio,
        sha256=info.sha256,
        phash=info.phash,
        sequence=sequence if sequence is not None else (parent.sequence if parent else 0),
        status=status,
        watermarked=watermarked,
        meta=meta or {},
    )
    db.add(a)
    db.flush()
    if commit:
        db.commit()
    return a


def replace_image(asset: Asset, im: Image.Image) -> None:
    """Overwrite an asset's file in place (used for refinements/brush edits of derived assets)."""
    data = imio.encode(im, asset.fmt or "PNG", dpi=asset.dpi or 300)
    info = imio.inspect(data)
    storage.write_bytes(asset.storage_key, data)
    try:
        storage.resolve(asset.storage_key + ".thumb.webp").unlink(missing_ok=True)
    except storage.StorageError:
        pass
    asset.width, asset.height = info.width, info.height
    asset.size_bytes, asset.sha256, asset.phash = info.size_bytes, info.sha256, info.phash
    asset.has_alpha, asset.transparent_ratio = info.has_alpha, info.transparent_ratio


def save_file(
    db: Session,
    *,
    tenant_id: int,
    kind: str,
    data: bytes,
    ext: str,
    mime: str,
    project_id: int | None,
    collection_id: int | None,
    name: str,
    meta: dict | None = None,
    status: str = "completed",
) -> Asset:
    import hashlib

    key = storage.new_key(tenant_id, kind, ext)
    storage.write_bytes(key, data)
    a = Asset(
        tenant_id=tenant_id,
        project_id=project_id,
        collection_id=collection_id,
        kind=kind,
        name=name,
        storage_key=key,
        mime=mime,
        fmt=ext.upper(),
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        status=status,
        meta=meta or {},
    )
    db.add(a)
    db.flush()
    return a


def delete_asset_files(asset: Asset) -> None:
    storage.delete(asset.storage_key)
    storage.delete(asset.storage_key + ".thumb.webp")
    raw = (asset.meta or {}).get("raw_key")
    if raw:
        storage.delete(raw)


def next_sequence(db: Session, collection_id: int | None) -> int:
    if collection_id is None:
        return 1
    m = db.scalar(
        select(func.max(Asset.sequence)).where(Asset.collection_id == collection_id, Asset.kind == "illustration")
    )
    return (m or 0) + 1


def lineage_root(db: Session, asset: Asset) -> Asset:
    cur = asset
    seen = set()
    while cur.parent_id and cur.kind not in ("illustration", "source") and cur.id not in seen:
        seen.add(cur.id)
        nxt = db.get(Asset, cur.parent_id)
        if not nxt:
            break
        cur = nxt
    return cur


def best_versions(db: Session, collection_id: int) -> list[Asset]:
    """For every illustration in a collection, pick the most finished version:
    approved > newest enhanced > newest cutout > illustration (if transparent)."""
    illos = db.scalars(
        select(Asset)
        .where(
            Asset.collection_id == collection_id,
            Asset.kind == "illustration",
            Asset.status.notin_(ACTIVE_STATUSES_EXCLUDE),
        )
        .order_by(Asset.sequence, Asset.id)
    ).all()
    derived = db.scalars(
        select(Asset).where(
            Asset.collection_id == collection_id,
            Asset.kind.in_(("cutout", "enhanced")),
            Asset.status.notin_(ACTIVE_STATUSES_EXCLUDE),
        )
    ).all()
    by_root: dict[int, list[Asset]] = {}
    for d in derived:
        r = lineage_root(db, d)
        by_root.setdefault(r.id, []).append(d)
    out = []
    for il in illos:
        cands = by_root.get(il.id, [])

        def rank(a: Asset) -> tuple:
            return (a.status == "approved", a.kind == "enhanced", a.id)

        if cands:
            out.append(max(cands, key=rank))
        elif il.has_alpha:
            out.append(il)
    return out
