"""Job handlers: each production step runs as a persistent, retryable job."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from .. import storage
from ..config import get_settings
from ..imaging import background as bgmod
from ..imaging import io as imio
from ..imaging import packaging as pkg
from ..imaging import paper as papermod
from ..imaging import pattern as patmod
from ..imaging import preview as prev
from ..imaging import qc as qcmod
from ..imaging import sticker as stk
from ..imaging.enhance import EnhanceOptions, enhance
from ..imaging.separation import Region, detect_regions, extract_region
from ..jobs import JobNeedsReview, register
from ..models import Asset, Collection, Job, Project
from . import assets as svc
from .workflow import set_stage

Progress = Callable[[float], None]


def _assets(db: Session, job: Job, ids: list[int], kinds: tuple[str, ...] | None = None) -> list[Asset]:
    out = []
    for i in ids:
        a = db.get(Asset, int(i))
        if not a or a.tenant_id != job.tenant_id:
            raise ValueError(f"Asset {i} not found")
        if kinds and a.kind not in kinds:
            raise ValueError(f"Asset {i} is a {a.kind}; expected one of {kinds}")
        out.append(a)
    if not out:
        raise ValueError("No assets selected")
    return out


def _collection(db: Session, job: Job) -> Collection | None:
    return db.get(Collection, job.collection_id) if job.collection_id else None


# ------------------------------------------------------------------ separate
@register("separate", stage="separate")
def separate(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    sources = _assets(db, job, p["asset_ids"], ("source",))
    created: list[int] = []
    for si, src in enumerate(sources):
        im = svc.load_image(src)
        regions = [Region.from_dict(r) for r in (src.regions or [])]
        if not regions or p.get("redetect"):
            regions, info = detect_regions(
                im,
                p.get("method", "auto"),
                int(p.get("sensitivity", 50)),
                merge_gap=p.get("merge_gap"),
                grid_rows=int(p.get("grid_rows", 0)),
                grid_cols=int(p.get("grid_cols", 0)),
            )
            src.regions = [r.to_dict() for r in regions]
            src.meta = {**(src.meta or {}), "detection": info}
            flag_modified(src, "meta")
            set_stage(db, _collection(db, job), "detect", "completed", f"{len(regions)} regions")
        if not regions:
            raise ValueError(f"No illustrations detected in source {src.id}; adjust sensitivity or add regions")
        coll_id = src.collection_id or job.collection_id
        for ri, r in enumerate(regions):
            piece = extract_region(im, r, int(p.get("padding", 16)), bool(p.get("isolate", True)))
            seq = svc.next_sequence(db, coll_id)
            a = svc.save_image(
                db,
                tenant_id=job.tenant_id,
                kind="illustration",
                im=piece,
                project_id=src.project_id,
                collection_id=coll_id,
                parent=src,
                name=r.label or f"illustration {seq}",
                sequence=seq,
                native=(piece.width, piece.height),
                meta={"region": r.to_dict(), "source_id": src.id},
            )
            created.append(a.id)
            progress((si + (ri + 1) / len(regions)) / len(sources))
        src.status = "completed"
    db.commit()
    return {"created_asset_ids": created, "count": len(created)}


# --------------------------------------------------------------- background
@register("remove_bg", stage="remove_bg")
def remove_bg(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    items = _assets(db, job, p["asset_ids"], ("illustration", "source", "enhanced"))
    created, review = [], []
    opts = {k: v for k, v in p.items() if k not in ("asset_ids", "method")}
    for i, a in enumerate(items):
        im = svc.load_image(a)
        raw, info = bgmod.remove_background(
            im,
            p.get("method", "auto"),
            **{k: v for k, v in opts.items() if k not in ("shift", "feather", "spill", "min_island", "smooth")},
        )
        refine = {k: opts[k] for k in ("shift", "feather", "spill", "min_island", "smooth") if opts.get(k)}
        out = (
            bgmod.refine_edges(raw, spill_color=tuple(info.get("background_color") or (255, 255, 255)), **refine)
            if refine
            else raw
        )
        raw_key = storage.new_key(job.tenant_id, "cutout", "png")
        storage.write_bytes(raw_key, imio.encode(raw, "PNG", dpi=300))
        has_alpha, ratio = imio.alpha_stats(out)
        status = "completed" if 0.01 < ratio < 0.995 else "needs_review"
        c = svc.save_image(
            db,
            tenant_id=job.tenant_id,
            kind="cutout",
            im=out,
            project_id=a.project_id,
            collection_id=a.collection_id,
            parent=a,
            status=status,
            meta={"background": info, "refine": refine, "raw_key": raw_key},
        )
        created.append(c.id)
        if status == "needs_review":
            review.append(c.id)
        progress((i + 1) / len(items))
    if refine_used(p):
        set_stage(db, _collection(db, job), "refine", "completed", "refined during removal")
    db.commit()
    result = {"created_asset_ids": created, "needs_review": review}
    if review:
        raise JobNeedsReview(result, f"{len(review)} cut-out(s) look fully opaque or empty — check them")
    return result


def refine_used(p: dict) -> bool:
    return any(p.get(k) for k in ("shift", "feather", "spill", "min_island", "smooth"))


@register("refine", stage="refine")
def refine(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    items = _assets(db, job, p["asset_ids"], ("cutout",))
    for i, a in enumerate(items):
        raw_key = (a.meta or {}).get("raw_key")
        base = (
            imio.normalize(imio.open_validated(storage.resolve(raw_key).read_bytes())) if raw_key else svc.load_image(a)
        )
        bgc = (a.meta or {}).get("background", {}).get("background_color")
        opts = {k: p[k] for k in ("shift", "feather", "spill", "min_island", "smooth") if k in p}
        out = bgmod.refine_edges(base, spill_color=tuple(p.get("spill_color") or bgc or (255, 255, 255)), **opts)
        svc.replace_image(a, out)
        a.meta = {**(a.meta or {}), "refine": opts}
        flag_modified(a, "meta")
        progress((i + 1) / len(items))
    db.commit()
    return {"updated_asset_ids": [a.id for a in items]}


# ------------------------------------------------------------------ enhance
@register("enhance", stage="enhance")
def enhance_job(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    items = _assets(db, job, p["asset_ids"], ("illustration", "cutout", "enhanced", "source"))
    o = EnhanceOptions(**{k: v for k, v in p.items() if k in EnhanceOptions.__dataclass_fields__})
    created = []
    for i, a in enumerate(items):
        out, info = enhance(svc.load_image(a), o)
        native = (a.native_width or a.width, a.native_height or a.height)
        method = info.get("method") if info.get("upscaled") else ""
        if a.upscaled and not method:
            method = a.upscale_method
        e = svc.save_image(
            db,
            tenant_id=job.tenant_id,
            kind="enhanced",
            im=out,
            project_id=a.project_id,
            collection_id=a.collection_id,
            parent=a,
            native=native,
            upscale_method=method or "",
            meta={"enhance": {k: v for k, v in p.items() if k != "asset_ids"}, "resize": info},
        )
        created.append(e.id)
        progress((i + 1) / len(items))
    db.commit()
    return {"created_asset_ids": created}


# ------------------------------------------------------------------ stickers
@register("sticker")
def sticker_job(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    items = _assets(db, job, p["asset_ids"], ("illustration", "cutout", "enhanced"))
    created = []
    for i, a in enumerate(items):
        im = svc.load_image(a)
        if im.mode != "RGBA" or not imio.alpha_stats(im)[0]:
            raise ValueError(f"Asset {a.id} has no transparency; remove its background first")
        s = stk.make_sticker(
            im,
            int(p.get("outline_px", 24)),
            p.get("outline_color", "#FFFFFF"),
            bool(p.get("shadow", False)),
            tuple(p.get("shadow_offset", (8, 10))),
            float(p.get("shadow_blur", 10)),
            float(p.get("shadow_opacity", 0.35)),
        )
        st = svc.save_image(
            db,
            tenant_id=job.tenant_id,
            kind="sticker",
            im=s,
            project_id=a.project_id,
            collection_id=a.collection_id,
            parent=a,
            meta={"sticker": {k: v for k, v in p.items() if k != "asset_ids"}},
        )
        created.append(st.id)
        progress((i + 1) / len(items) * (0.7 if p.get("make_sheet") else 1))
    db.commit()
    result: dict = {"created_asset_ids": created}
    if p.get("make_sheet"):
        result.update(_sheet(db, job, created, p.get("sheet", {})))
    return result


def _sheet(db: Session, job: Job, sticker_ids: list[int], sp: dict) -> dict:
    stickers = _assets(db, job, sticker_ids, ("sticker",))
    imgs = [svc.load_image(s) for s in stickers]
    dpi = 300
    pages = stk.layout_sheet(
        imgs,
        sp.get("page", "letter"),
        dpi,
        float(sp.get("margin_in", 0.5)),
        float(sp.get("spacing_in", 0.25)),
        float(sp.get("sticker_size_in", 2.0)),
        sp.get("background"),
    )
    first = stickers[0]
    page_ids = []
    for n, pg in enumerate(pages, 1):
        a = svc.save_image(
            db,
            tenant_id=job.tenant_id,
            kind="sticker_sheet",
            im=pg,
            project_id=first.project_id,
            collection_id=first.collection_id,
            name=f"sticker sheet {sp.get('page', 'letter')} p{n}",
            meta={"sheet": sp, "page": n, "sticker_ids": sticker_ids},
        )
        page_ids.append(a.id)
    pdf = stk.pages_to_pdf(pages, dpi)
    pdf_asset = svc.save_file(
        db,
        tenant_id=job.tenant_id,
        kind="sticker_sheet",
        data=pdf,
        ext="pdf",
        mime="application/pdf",
        project_id=first.project_id,
        collection_id=first.collection_id,
        name=f"sticker sheet {sp.get('page', 'letter')} ({len(pages)} pages)",
        meta={"sheet": sp, "pages": len(pages), "sticker_ids": sticker_ids},
    )
    db.commit()
    return {"sheet_page_ids": page_ids, "sheet_pdf_id": pdf_asset.id, "pages": len(pages)}


@register("sticker_sheet")
def sticker_sheet_job(db: Session, job: Job, progress: Progress) -> dict:
    return _sheet(db, job, job.params["asset_ids"], job.params.get("sheet", {}))


# ------------------------------------------------------------------- pattern
@register("pattern")
def pattern_job(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    motifs = _assets(db, job, p["asset_ids"], ("illustration", "cutout", "enhanced", "sticker"))
    imgs = [svc.load_image(m) for m in motifs]
    size = int(p.get("size", 3600))
    tile = patmod.generate_pattern(
        imgs,
        size,
        p.get("layout", "straight"),
        int(p.get("columns", 4)),
        float(p.get("scale", 0.8)),
        int(p.get("spacing", 0)),
        float(p.get("rotation", 0)),
        float(p.get("rotation_jitter", 0)),
        p.get("background", "#F5EEDC"),
        int(p.get("seed", 7)),
        bool(p.get("alternate_flip", False)),
    )
    progress(0.6)
    check = patmod.verify_seamless(tile)
    fmt = "JPEG" if str(p.get("format", "PNG")).upper() in ("JPG", "JPEG") else "PNG"
    if fmt == "JPEG" or p.get("background"):
        tile = tile.convert("RGB")
    first = motifs[0]
    a = svc.save_image(
        db,
        tenant_id=job.tenant_id,
        kind="pattern",
        im=tile,
        fmt=fmt,
        project_id=first.project_id,
        collection_id=job.collection_id or first.collection_id,
        name=p.get("name") or f"{p.get('layout', 'straight')} pattern",
        status="completed" if check["seamless"] else "needs_review",
        meta={
            "pattern": {k: v for k, v in p.items() if k != "asset_ids"},
            "seamless_check": check,
            "motif_ids": [m.id for m in motifs],
        },
    )
    db.commit()
    return {"created_asset_ids": [a.id], "seamless_check": check}


# --------------------------------------------------------------------- paper
@register("paper")
def paper_job(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    coll = _collection(db, job)
    colors = p.get("colors") or (coll.palette if coll else None) or []
    tile_img = None
    if p.get("pattern_asset_id"):
        tile_img = svc.load_image(_assets(db, job, [p["pattern_asset_id"]], ("pattern",))[0])
    styles = p.get("styles") or ["solid", "stripes", "polka", "gingham", "diamond"]
    name = p.get("collection_name") or (coll.name if coll else "digital paper")
    fmt = "JPEG" if str(p.get("format", "JPEG")).upper() in ("JPG", "JPEG") else "PNG"
    created = []
    variants = max(1, min(int(p.get("color_variants", 1)), 6))
    total = len(styles) * variants
    n = 0
    for v in range(variants):
        rot = colors[v:] + colors[:v] if colors else colors  # rotate palette for coordinated variations
        for style in styles:
            im = papermod.generate_paper(
                style,
                int(p.get("width", 3600)),
                int(p.get("height", 3600)),
                rot,
                int(p.get("scale", 8)),
                p.get("texture", "paper"),
                float(p.get("texture_strength", 0.5)),
                tile_img,
                seed=3 + n,
            )
            n += 1
            a = svc.save_image(
                db,
                tenant_id=job.tenant_id,
                kind="paper",
                im=im,
                fmt=fmt,
                project_id=coll.project_id if coll else None,
                collection_id=job.collection_id,
                sequence=n,
                name=f"{name} paper {n:02d} {style.replace('_', ' ')}",
                meta={"paper": {k: v for k, v in p.items()}, "style": style, "colors": rot},
            )
            created.append(a.id)
            progress(n / total)
    db.commit()
    return {"created_asset_ids": created}


# ------------------------------------------------------------------- preview
@register("preview", stage="preview")
def preview_job(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    coll = _collection(db, job)
    if not coll:
        raise ValueError("Previews require a collection")
    project = db.get(Project, coll.project_id)
    items = _assets(db, job, p["asset_ids"]) if p.get("asset_ids") else svc.best_versions(db, coll.id)
    if not items:
        raise ValueError("No processed illustrations available for previews")
    imgs = [svc.load_image(a) for a in items]
    palette = coll.palette or ["#14101C", "#B8963E", "#F5EEDC"]
    title = p.get("title") or (project.name if project else coll.name)
    count_line = f"{len(items)} {p.get('item_noun', 'illustrations')}"
    dims = sorted({f"{a.width}x{a.height}" for a in items})
    formats_line = p.get("formats_line") or f"Transparent PNG • 300 DPI • {', '.join(dims[:2])} px"
    wm = p.get("watermark_text") if p.get("watermark", True) else None
    if p.get("watermark", True) and not wm:
        wm = "PREVIEW • NEXORA CLIPFORGE"
    width, height = int(p.get("width", 3000)), int(p.get("height", 2250))
    colors = {
        "background": p.get("background") or "#14101C",
        "accent": p.get("accent") or "#B8963E",
        "text_color": p.get("text_color") or "#F5EEDC",
    }
    kind = p.get("type", "sheet")
    if kind == "cover":
        im = prev.cover_image(
            imgs,
            title,
            coll.name,
            count_line,
            formats_line,
            width,
            height,
            watermark_text=wm,
            brand=p.get("brand", ""),
            **colors,
        )
    else:
        im = prev.preview_sheet(
            imgs,
            title,
            coll.name,
            [count_line, formats_line],
            width,
            height,
            int(p.get("columns", 0)),
            panel=p.get("panel") or (palette[2] if len(palette) > 2 else "#F5EEDC"),
            watermark_text=wm,
            brand=p.get("brand", ""),
            **colors,
        )
    progress(0.8)
    a = svc.save_image(
        db,
        tenant_id=job.tenant_id,
        kind="preview",
        im=im,
        fmt="JPEG",
        project_id=coll.project_id,
        collection_id=coll.id,
        name=f"{coll.name} {kind}{' (watermarked)' if wm else ''}",
        watermarked=bool(wm),
        meta={"preview": {k: v for k, v in p.items()}, "item_ids": [i.id for i in items]},
    )
    db.commit()
    return {"created_asset_ids": [a.id]}


# ------------------------------------------------------------------- package
@register("package", stage="package")
def package_job(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    coll = _collection(db, job)
    if not coll:
        raise ValueError("Packages require a collection")
    project = db.get(Project, coll.project_id)
    prefix = p.get("file_prefix") or coll.slug
    illos = _assets(db, job, p["asset_ids"]) if p.get("asset_ids") else svc.best_versions(db, coll.id)
    files: list[pkg.PackageFile] = []
    upscaled = 0
    for idx, a in enumerate(sorted(illos, key=lambda x: (x.sequence, x.id)), 1):
        data = svc.read_bytes(a)
        if data is None:
            raise ValueError(f"Asset {a.id} file is missing")
        if a.upscaled:
            upscaled += 1
        seq = idx if p.get("renumber", True) else (a.sequence or idx)
        files.append(
            pkg.PackageFile(
                "illustrations",
                pkg.asset_filename(prefix, seq, a.name, "png"),
                data,
                "illustration",
                watermarked=a.watermarked,
            )
        )
    if not files:
        raise ValueError("No finished transparent illustrations to package")

    def add_kind(kind: str, folder: str, flag: str):
        if not p.get(flag, True):
            return
        ids = p.get(f"{flag}_ids")
        q = select(Asset).where(
            Asset.collection_id == coll.id, Asset.kind == kind, Asset.status.notin_(svc.ACTIVE_STATUSES_EXCLUDE)
        )
        rows = db.scalars(q.order_by(Asset.id)).all()
        if ids:
            rows = [r for r in rows if r.id in set(ids)]
        for n, r in enumerate(rows, 1):
            if r.watermarked:
                continue  # watermarked previews are promotional only, never part of the product
            data = svc.read_bytes(r)
            if data is None:
                files.append(pkg.PackageFile(folder, f"missing-{r.id}.bin", b"", kind, expect_image=True))
                continue
            ext = (r.fmt or "png").lower().replace("jpeg", "jpg")
            files.append(
                pkg.PackageFile(
                    folder,
                    f"{prefix}-{folder}-{n:02d}-{pkg.slugify(r.name)}.{ext}",
                    data,
                    kind,
                    expect_image=ext != "pdf",
                    watermarked=r.watermarked,
                )
            )

    add_kind("sticker", "stickers", "include_stickers")
    add_kind("sticker_sheet", "sticker-sheets", "include_sticker_sheets")
    add_kind("pattern", "patterns", "include_patterns")
    add_kind("paper", "digital-papers", "include_papers")
    add_kind("preview", "previews", "include_previews")
    progress(0.5)
    product = p.get("product_name") or f"{project.name if project else ''} — {coll.name}".strip(" —")
    settings = coll.settings or {}
    result = pkg.build_package(
        files,
        product,
        p.get("seller") or "Nexus Legacy Holdings LLC",
        settings.get("license_text"),
        settings.get("readme_text"),
        {"collection": coll.name, "upscaled_count": upscaled, "ai_generated": True},
    )
    progress(0.9)
    a = svc.save_file(
        db,
        tenant_id=job.tenant_id,
        kind="package",
        data=result.data,
        ext="zip",
        mime="application/zip",
        project_id=coll.project_id,
        collection_id=coll.id,
        name=f"{pkg.slugify(product)}.zip",
        status="needs_review" if result.problems else "completed",
        meta={"manifest": result.manifest, "problems": result.problems, "download_name": f"{pkg.slugify(product)}.zip"},
    )
    db.commit()
    out = {"created_asset_ids": [a.id], "file_count": result.manifest["file_count"], "problems": result.problems}
    if result.problems:
        raise JobNeedsReview(out, f"Package validation reported {len(result.problems)} problem(s)")
    return out


# ------------------------------------------------------------------------ QC
@register("qc", stage="qc")
def qc_job(db: Session, job: Job, progress: Progress) -> dict:
    p = job.params
    s = get_settings()
    if p.get("asset_ids"):
        items = _assets(db, job, p["asset_ids"])
    else:
        items = db.scalars(
            select(Asset).where(
                Asset.collection_id == job.collection_id,
                Asset.kind.in_(("illustration", "cutout", "enhanced", "sticker")),
                Asset.status != "rejected",
            )
        ).all()
    coll = _collection(db, job)
    expected = None
    if coll and (coll.settings or {}).get("target_size"):
        ts = coll.settings["target_size"]
        expected = (int(ts[0]), int(ts[1]))
    summary = {"completed": 0, "needs_review": 0, "failed": 0}
    hashes_by_kind: dict[str, dict[int, str]] = {}
    for a in items:
        hashes_by_kind.setdefault(a.kind, {})[a.id] = a.phash
    for i, a in enumerate(items):
        others = {k: v for k, v in hashes_by_kind.get(a.kind, {}).items() if k != a.id}
        checks = qcmod.check_image(
            svc.read_bytes(a),
            a.kind,
            s.qc_min_side_px,
            s.qc_max_padding_ratio,
            expected if a.kind == "enhanced" else None,
            a.phash,
            others,
            s.duplicate_hash_distance,
        )
        if a.upscaled:
            checks.append(
                {
                    "id": "upscaled",
                    "label": "Native resolution",
                    "status": "warn",
                    "detail": f"Enlarged from {a.native_width}x{a.native_height} by {a.upscale_method}",
                    "heuristic": False,
                }
            )
        result = qcmod.summarize(checks)
        decision = (a.qc or {}).get("decision")
        a.qc = {"checks": checks, "result": result, "decision": decision}
        if a.status not in ("approved", "exported") or result == "failed":
            a.status = result
        summary[result] += 1
        progress((i + 1) / max(1, len(items)))
    db.commit()
    out = {"checked": len(items), **summary}
    if summary["failed"] or summary["needs_review"]:
        raise JobNeedsReview(out, f"{summary['needs_review']} need review, {summary['failed']} failed")
    return out
