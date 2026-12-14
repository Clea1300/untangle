"""Endpoints that start processing jobs, plus fast synchronous previews."""

from __future__ import annotations

import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import jobs
from ..audit import audit
from ..db import get_db
from ..imaging import background as bgmod
from ..imaging import paper as papermod
from ..imaging import pattern as patmod
from ..imaging.enhance import EnhanceOptions, enhance
from ..imaging.sticker import make_sticker
from ..security import Principal, require
from ..serializers import job_out
from ..services import assets as svc

router = APIRouter(prefix="/api/studio", tags=["studio"])

Ids = list[int]


def _start(db: Session, p: Principal, job_type: str, params: dict, collection_id: int | None) -> dict:
    if collection_id:
        svc.get_collection(db, p, collection_id)
    for aid in params.get("asset_ids") or []:
        svc.get_asset(db, p, aid)
    try:
        job = jobs.submit(db, p.tenant_id, job_type, params, collection_id, p.label)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    audit(db, p, f"job.{job_type}", "job", job.id, f"Started {job_type} job #{job.id}")
    db.refresh(job)
    return job_out(job)


def _collection_for(db: Session, p: Principal, ids: Ids, collection_id: int | None) -> int | None:
    if collection_id or not ids:
        return collection_id
    return svc.get_asset(db, p, ids[0]).collection_id


def _png(im) -> Response:
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------- separate
class SeparateIn(BaseModel):
    asset_ids: Ids = Field(min_length=1, max_length=200)
    padding: int = Field(default=16, ge=0, le=1000)
    isolate: bool = True
    redetect: bool = False
    method: str = "auto"
    sensitivity: int = Field(default=50, ge=0, le=100)
    grid_rows: int = Field(default=0, ge=0, le=50)
    grid_cols: int = Field(default=0, ge=0, le=50)
    collection_id: int | None = None


@router.post("/separate", status_code=202)
def separate(body: SeparateIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    cid = _collection_for(db, p, body.asset_ids, body.collection_id)
    return _start(db, p, "separate", body.model_dump(exclude={"collection_id"}), cid)


# ------------------------------------------------------------- background
class BackgroundIn(BaseModel):
    asset_ids: Ids = Field(min_length=1, max_length=500)
    method: str = "auto"
    color: list[int] | None = Field(default=None, min_length=3, max_length=3)
    tolerance: float = Field(default=20, ge=0, le=150)
    softness: float = Field(default=12, ge=0, le=100)
    contiguous: bool = True
    model: str | None = Field(default=None, pattern="^(u2net|u2netp|isnet-general-use|silueta|isnet-anime)$")
    alpha_matting: bool = False
    shift: int = Field(default=0, ge=-50, le=50)
    feather: float = Field(default=0, ge=0, le=50)
    spill: float = Field(default=0, ge=0, le=1)
    min_island: int = Field(default=0, ge=0, le=1_000_000)
    smooth: int = Field(default=0, ge=0, le=15)
    collection_id: int | None = None


@router.post("/remove-background", status_code=202)
def remove_background(body: BackgroundIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    if body.method not in bgmod.METHODS:
        raise HTTPException(422, f"method must be one of {bgmod.METHODS}")
    cid = _collection_for(db, p, body.asset_ids, body.collection_id)
    return _start(db, p, "remove_bg", body.model_dump(exclude={"collection_id"}), cid)


class RefineIn(BaseModel):
    asset_ids: Ids = Field(min_length=1, max_length=500)
    shift: int = Field(default=0, ge=-50, le=50)
    feather: float = Field(default=0, ge=0, le=50)
    spill: float = Field(default=0, ge=0, le=1)
    spill_color: list[int] | None = Field(default=None, min_length=3, max_length=3)
    min_island: int = Field(default=0, ge=0, le=1_000_000)
    smooth: int = Field(default=0, ge=0, le=15)
    collection_id: int | None = None


@router.post("/refine", status_code=202)
def refine(body: RefineIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    cid = _collection_for(db, p, body.asset_ids, body.collection_id)
    return _start(db, p, "refine", body.model_dump(exclude={"collection_id"}), cid)


@router.post("/remove-background/preview")
def remove_background_preview(
    body: BackgroundIn, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)
):
    """Quick low-resolution preview of a removal setting without saving anything."""
    a = svc.get_asset(db, p, body.asset_ids[0])
    im = svc.load_image(a)
    im.thumbnail((700, 700))
    opts = body.model_dump(exclude={"asset_ids", "method", "collection_id"})
    try:
        out, _ = bgmod.remove_background(im, body.method, **opts)
    except (ValueError, bgmod.BackgroundRemovalUnavailable) as e:
        raise HTTPException(422, str(e)) from e
    return _png(out)


# ---------------------------------------------------------------- enhance
class EnhanceIn(BaseModel):
    asset_ids: Ids = Field(min_length=1, max_length=500)
    preset: str | None = Field(default=None, pattern="^(1024|2048|3000|4096|custom)$")
    target_width: int | None = Field(default=None, ge=16, le=12000)
    target_height: int | None = Field(default=None, ge=16, le=12000)
    fit: str = Field(default="contain", pattern="^(contain|width|height|exact)$")
    padding: int = Field(default=0, ge=0, le=2000)
    brightness: float = Field(default=1.0, ge=0.2, le=3)
    contrast: float = Field(default=1.0, ge=0.2, le=3)
    saturation: float = Field(default=1.0, ge=0, le=3)
    sharpen: float = Field(default=0, ge=0, le=3)
    denoise: float = Field(default=0, ge=0, le=20)
    allow_upscale: bool = True
    upscale_provider: str | None = Field(default=None, pattern="^(lanczos|onnx)$")
    trim: bool = False
    collection_id: int | None = None


@router.post("/enhance", status_code=202)
def enhance_start(body: EnhanceIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    cid = _collection_for(db, p, body.asset_ids, body.collection_id)
    return _start(db, p, "enhance", body.model_dump(exclude={"collection_id"}), cid)


@router.post("/enhance/preview")
def enhance_preview(body: EnhanceIn, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)):
    a = svc.get_asset(db, p, body.asset_ids[0])
    im = svc.load_image(a)
    im.thumbnail((800, 800))
    o = EnhanceOptions(**body.model_dump(include=set(EnhanceOptions.__dataclass_fields__)))
    o.preset, o.target_width, o.target_height, o.padding = None, None, None, 0  # tonal preview only
    out, _ = enhance(im, o)
    return _png(out)


# ---------------------------------------------------------------- sticker
class SheetIn(BaseModel):
    page: str = Field(default="letter", pattern="^(letter|a4)$")
    margin_in: float = Field(default=0.5, ge=0, le=2)
    spacing_in: float = Field(default=0.25, ge=0, le=2)
    sticker_size_in: float = Field(default=2.0, ge=0.5, le=7.5)
    background: str | None = None


class StickerIn(BaseModel):
    asset_ids: Ids = Field(min_length=1, max_length=300)
    outline_px: int = Field(default=24, ge=0, le=300)
    outline_color: str = "#FFFFFF"
    shadow: bool = False
    shadow_offset: list[int] = Field(default=[8, 10], min_length=2, max_length=2)
    shadow_blur: float = Field(default=10, ge=0, le=100)
    shadow_opacity: float = Field(default=0.35, ge=0, le=1)
    make_sheet: bool = False
    sheet: SheetIn = Field(default_factory=SheetIn)
    collection_id: int | None = None


@router.post("/stickers", status_code=202)
def stickers(body: StickerIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    cid = _collection_for(db, p, body.asset_ids, body.collection_id)
    return _start(db, p, "sticker", body.model_dump(exclude={"collection_id"}), cid)


@router.post("/stickers/preview")
def sticker_preview(body: StickerIn, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)):
    a = svc.get_asset(db, p, body.asset_ids[0])
    im = svc.load_image(a)
    k = 600 / max(im.size)
    if k < 1:
        im = im.resize((int(im.width * k), int(im.height * k)))
    else:
        k = 1
    try:
        out = make_sticker(
            im,
            max(1, int(body.outline_px * k)) if body.outline_px else 0,
            body.outline_color,
            body.shadow,
            (int(body.shadow_offset[0] * k), int(body.shadow_offset[1] * k)),
            body.shadow_blur * k,
            body.shadow_opacity,
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return _png(out)


class StickerSheetIn(BaseModel):
    asset_ids: Ids = Field(min_length=1, max_length=300)
    sheet: SheetIn = Field(default_factory=SheetIn)
    collection_id: int | None = None


@router.post("/sticker-sheets", status_code=202)
def sticker_sheets(body: StickerSheetIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    for aid in body.asset_ids:
        if svc.get_asset(db, p, aid).kind != "sticker":
            raise HTTPException(422, f"Asset {aid} is not a sticker")
    cid = _collection_for(db, p, body.asset_ids, body.collection_id)
    return _start(db, p, "sticker_sheet", body.model_dump(exclude={"collection_id"}), cid)


# ---------------------------------------------------------------- pattern
class PatternIn(BaseModel):
    asset_ids: Ids = Field(min_length=1, max_length=50)
    size: int = Field(default=3600, ge=256, le=6000)
    layout: str = "straight"
    columns: int = Field(default=4, ge=1, le=40)
    scale: float = Field(default=0.8, ge=0.1, le=2)
    spacing: int = Field(default=0, ge=0, le=2000)
    rotation: float = Field(default=0, ge=-360, le=360)
    rotation_jitter: float = Field(default=0, ge=0, le=180)
    background: str | None = "#F5EEDC"
    seed: int = 7
    alternate_flip: bool = False
    format: str = Field(default="PNG", pattern="^(PNG|JPEG|JPG|png|jpeg|jpg)$")
    name: str = Field(default="", max_length=200)
    collection_id: int | None = None


@router.post("/patterns", status_code=202)
def patterns(body: PatternIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    if body.layout not in patmod.LAYOUTS:
        raise HTTPException(422, f"layout must be one of {patmod.LAYOUTS}")
    cid = _collection_for(db, p, body.asset_ids, body.collection_id)
    return _start(db, p, "pattern", body.model_dump(exclude={"collection_id"}), cid)


@router.post("/patterns/preview")
def pattern_preview(body: PatternIn, p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)):
    if body.layout not in patmod.LAYOUTS:
        raise HTTPException(422, f"layout must be one of {patmod.LAYOUTS}")
    imgs = []
    for aid in body.asset_ids:
        im = svc.load_image(svc.get_asset(db, p, aid))
        im.thumbnail((400, 400))
        imgs.append(im)
    k = 600 / body.size
    tile = patmod.generate_pattern(
        imgs,
        600,
        body.layout,
        body.columns,
        body.scale,
        int(body.spacing * k),
        body.rotation,
        body.rotation_jitter,
        body.background,
        body.seed,
        body.alternate_flip,
    )
    check = patmod.verify_seamless(tile)
    r = _png(tile)
    r.headers["X-Seamless"] = "1" if check["seamless"] else "0"
    return r


# ------------------------------------------------------------------ paper
class PaperIn(BaseModel):
    collection_id: int
    styles: list[str] = Field(default_factory=lambda: ["solid", "stripes", "polka", "gingham", "diamond"])
    colors: list[str] = Field(default_factory=list, max_length=8)
    width: int = Field(default=3600, ge=256, le=6000)
    height: int = Field(default=3600, ge=256, le=6000)
    scale: int = Field(default=8, ge=1, le=60)
    texture: str = "paper"
    texture_strength: float = Field(default=0.5, ge=0, le=2)
    color_variants: int = Field(default=1, ge=1, le=6)
    pattern_asset_id: int | None = None
    collection_name: str = Field(default="", max_length=200)
    format: str = Field(default="JPEG", pattern="^(PNG|JPEG|JPG|png|jpeg|jpg)$")


@router.post("/papers", status_code=202)
def papers(body: PaperIn, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    bad = [s for s in body.styles if s not in papermod.STYLES]
    if bad or body.texture not in papermod.TEXTURES:
        raise HTTPException(422, f"Unknown style/texture: {bad or body.texture}")
    if "damask_pattern" in body.styles and not body.pattern_asset_id:
        raise HTTPException(422, "damask_pattern style needs pattern_asset_id")
    return _start(db, p, "paper", body.model_dump(exclude={"collection_id"}), body.collection_id)


@router.post("/papers/preview")
def paper_preview(
    body: PaperIn, style: str = "stripes", p: Principal = Depends(require("assets:read")), db: Session = Depends(get_db)
):
    coll = svc.get_collection(db, p, body.collection_id)
    tile = None
    if body.pattern_asset_id:
        tile = svc.load_image(svc.get_asset(db, p, body.pattern_asset_id))
        tile.thumbnail((600, 600))
    k = 600 / max(body.width, body.height)
    try:
        im = papermod.generate_paper(
            style,
            int(body.width * k),
            int(body.height * k),
            body.colors or coll.palette,
            body.scale,
            body.texture,
            body.texture_strength,
            tile,
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return _png(im)


# ---------------------------------------------------------------- preview
class PreviewIn(BaseModel):
    collection_id: int
    type: str = Field(default="sheet", pattern="^(sheet|cover)$")
    asset_ids: Ids | None = None
    title: str = Field(default="", max_length=200)
    width: int = Field(default=3000, ge=500, le=6000)
    height: int = Field(default=2250, ge=500, le=6000)
    columns: int = Field(default=0, ge=0, le=12)
    watermark: bool = True
    watermark_text: str = Field(default="", max_length=80)
    background: str = "#14101C"
    accent: str = "#B8963E"
    text_color: str = "#F5EEDC"
    panel: str | None = None
    brand: str = Field(default="", max_length=80)
    formats_line: str = Field(default="", max_length=200)
    item_noun: str = Field(default="illustrations", max_length=40)


@router.post("/previews", status_code=202)
def previews(body: PreviewIn, p: Principal = Depends(require("previews:write")), db: Session = Depends(get_db)):
    if not p.has("jobs:write") and not p.has("previews:write"):
        raise HTTPException(403, "Missing scope")
    return _start(db, p, "preview", body.model_dump(exclude={"collection_id"}), body.collection_id)


# ---------------------------------------------------------------- package
class PackageIn(BaseModel):
    collection_id: int
    asset_ids: Ids | None = None
    product_name: str = Field(default="", max_length=200)
    file_prefix: str = Field(default="", max_length=60)
    seller: str = Field(default="Nexus Legacy Holdings LLC", max_length=200)
    renumber: bool = True
    include_stickers: bool = True
    include_sticker_sheets: bool = True
    include_patterns: bool = True
    include_papers: bool = True
    include_previews: bool = True


@router.post("/packages", status_code=202)
def packages(body: PackageIn, p: Principal = Depends(require("packages:write")), db: Session = Depends(get_db)):
    return _start(db, p, "package", body.model_dump(exclude={"collection_id"}), body.collection_id)


# --------------------------------------------------------------------- QC
class QcIn(BaseModel):
    collection_id: int | None = None
    asset_ids: Ids | None = None


@router.post("/qc", status_code=202)
def qc(body: QcIn, p: Principal = Depends(require("qc:write")), db: Session = Depends(get_db)):
    if not body.collection_id and not body.asset_ids:
        raise HTTPException(422, "collection_id or asset_ids required")
    cid = _collection_for(db, p, body.asset_ids or [], body.collection_id)
    return _start(db, p, "qc", body.model_dump(exclude={"collection_id"}), cid)
