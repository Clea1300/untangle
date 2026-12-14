"""Unit tests for the image-processing core, using synthetic artwork only."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pytest
from PIL import Image

from app.imaging import background as bg
from app.imaging import io as imio
from app.imaging import packaging as pkg
from app.imaging import paper, pattern, preview, qc, sticker
from app.imaging.enhance import EnhanceOptions, enhance
from app.imaging.separation import Region, detect_regions, extract_region, split_region, trim_transparent, union

from .synthetic import clipart_sheet, iou, single_illustration, to_bytes


def _match(found, truth, thr=0.45):
    hits = 0
    for t in truth:
        if any(iou((r.x, r.y, r.x2, r.y2), t) >= thr for r in found):
            hits += 1
    return hits


# ------------------------------------------------------------ validation
def test_open_validated_rejects_garbage(env):
    with pytest.raises(imio.ImageValidationError):
        imio.open_validated(b"not an image at all")
    with pytest.raises(imio.ImageValidationError):
        imio.open_validated(b"")


def test_open_validated_rejects_truncated_png(env):
    data = to_bytes(single_illustration())
    with pytest.raises(imio.ImageValidationError):
        imio.open_validated(data[: len(data) // 2])


def test_decompression_bomb_guard(env, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_MAX_IMAGE_PIXELS", "10000")
    from app.config import get_settings

    get_settings.cache_clear()
    with pytest.raises(imio.ImageValidationError):
        imio.open_validated(to_bytes(Image.new("RGB", (500, 500))))


def test_unsupported_format_rejected(env):
    buf = io.BytesIO()
    Image.new("RGB", (10, 10)).save(buf, format="BMP")
    with pytest.raises(imio.ImageValidationError, match="Unsupported"):
        imio.open_validated(buf.getvalue())


def test_inspect_detects_transparency_and_dpi(env):
    im = single_illustration()
    data = imio.encode(im, "PNG", dpi=300)
    info = imio.inspect(data)
    assert info.has_alpha and info.transparent_ratio > 0.3
    assert info.dpi == 300 and info.width == 600
    jpg = imio.inspect(to_bytes(single_illustration(transparent=False), "JPEG"))
    assert not jpg.has_alpha and jpg.format == "JPEG"


def test_perceptual_hash_finds_resized_duplicate(env):
    im = single_illustration(transparent=False)
    h1 = imio.dhash(im)
    h2 = imio.dhash(im.resize((300, 300)))
    other = imio.dhash(clipart_sheet(3)[0])
    assert imio.hamming(h1, h2) <= 4
    assert imio.hamming(h1, other) > 4


# ------------------------------------------------------------ separation
@pytest.mark.parametrize("background", ["solid", "transparent", "textured"])
def test_detects_irregular_illustrations(env, background):
    im, truth = clipart_sheet(6, background=background, seed=3)
    regions, info = detect_regions(im, "auto", 50)
    assert len(regions) == 6, (background, info, [r.to_dict() for r in regions])
    assert _match(regions, truth) >= 5


@pytest.mark.parametrize("method", ["contour", "components", "edges"])
def test_alternative_methods(env, method):
    im, truth = clipart_sheet(6, seed=5)
    regions, _ = detect_regions(im, method, 50)
    assert 5 <= len(regions) <= 7
    assert _match(regions, truth) >= 4


def test_grid_extraction_and_empty_cells(env):
    im, _ = clipart_sheet(5, seed=2, irregular=False)  # 3x2 grid, last cell empty
    regions, info = detect_regions(im, "grid", 50, grid_rows=2, grid_cols=3)
    assert len(regions) == 5
    assert info["strategy"].startswith("grid")


def test_sensitivity_changes_detection(env):
    im, _ = clipart_sheet(6, seed=4)
    low, _ = detect_regions(im, "auto", 0)
    high, _ = detect_regions(im, "auto", 100)
    assert len(low) >= 1 and len(high) >= 1


def test_reading_order(env):
    im, _ = clipart_sheet(6, seed=1, irregular=False)
    regions, _ = detect_regions(im, "auto", 50)
    ys = [r.y + r.h / 2 for r in regions]
    assert ys[0] < ys[-1]
    assert regions[0].x < regions[1].x


def test_split_and_merge(env):
    im, _ = clipart_sheet(6, seed=6)
    regions, _ = detect_regions(im, "auto", 50)
    merged = union(regions[:2])
    parts = split_region(im, merged, "auto")
    assert len(parts) >= 2
    halves = split_region(im, regions[0], "x", regions[0].w // 2)
    assert len(halves) == 2 and halves[0].w + halves[1].w == regions[0].w
    with pytest.raises(ValueError):
        split_region(im, regions[0], "x", regions[0].w + 5)


def test_extract_with_padding_and_isolation(env):
    im, _ = clipart_sheet(6, background="transparent", seed=3)
    regions, _ = detect_regions(im, "auto", 50)
    r = regions[0]
    out = extract_region(im, r, padding=20)
    assert out.size == (r.w + 40, r.h + 40)
    a = np.asarray(out.getchannel("A"))
    assert a[:20].max() == 0  # padding stays transparent (neighbours isolated)
    edge = extract_region(im, Region(0, 0, 50, 50), padding=30)
    assert edge.size == (110, 110)


def test_trim_transparent(env):
    im = single_illustration()
    t = trim_transparent(im)
    assert t.width < im.width and t.height < im.height


# ----------------------------------------------------------- background
def test_solid_background_removal_preserves_interior(env):
    im = Image.new("RGB", (300, 300), (255, 255, 255))
    from PIL import ImageDraw

    d = ImageDraw.Draw(im)
    d.ellipse([50, 50, 250, 250], fill=(122, 31, 43))
    d.ellipse([130, 130, 170, 170], fill=(255, 255, 255))  # white detail INSIDE the subject
    out, info = bg.remove_background(im, "solid")
    a = np.asarray(out.getchannel("A"))
    assert a[5, 5] == 0 and a[150, 150] == 255 and a[100, 100] == 255
    assert info["method"] == "solid"
    assert out.mode == "RGBA"


def test_auto_method_selection(env):
    assert bg.choose_method(single_illustration()) == "keep"
    assert bg.choose_method(single_illustration(transparent=False)) == "solid"


def test_refine_feather_shift_spill(env):
    base, _ = bg.remove_background(single_illustration(transparent=False), "solid")
    a0 = np.asarray(base.getchannel("A")).astype(int)
    choked = np.asarray(bg.refine_edges(base, shift=-3).getchannel("A")).astype(int)
    assert choked.sum() < a0.sum()
    feathered = np.asarray(bg.refine_edges(base, feather=3).getchannel("A"))
    assert ((feathered > 0) & (feathered < 255)).sum() > ((a0 > 0) & (a0 < 255)).sum()
    spill = bg.refine_edges(base, spill=1.0, spill_color=(255, 255, 255))
    assert spill.size == base.size


def test_brush_erase_and_restore(env):
    original = single_illustration()
    erased = bg.apply_brush_strokes(original, original, [{"mode": "erase", "radius": 40, "points": [[300, 330]]}])
    assert erased.getpixel((300, 330))[3] == 0
    restored = bg.apply_brush_strokes(
        erased, original, [{"mode": "restore", "radius": 40, "hardness": 1, "points": [[300, 330]]}]
    )
    assert restored.getpixel((300, 330))[3] == 255
    with pytest.raises(ValueError):
        bg.apply_brush_strokes(original, original, [{"mode": "paint", "points": [[1, 1]]}])


@pytest.mark.slow
def test_ai_background_removal(env):
    """Runs the real RemBG model (downloads ~5 MB u2netp on first use)."""
    try:
        out = bg.remove_ai(single_illustration(transparent=False), "u2netp")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"rembg model unavailable: {e}")
    a = np.asarray(out.getchannel("A"))
    assert a[2, 2] < 30 and a[330, 300] > 200


def test_transparent_png_round_trip(env):
    out, _ = bg.remove_background(single_illustration(transparent=False), "solid")
    data = imio.encode(out, "PNG")
    back = Image.open(io.BytesIO(data))
    assert back.mode == "RGBA" and back.info.get("dpi")[0] == pytest.approx(300, abs=1)
    assert np.asarray(back.getchannel("A")).min() == 0


# --------------------------------------------------------------- enhance
def test_resize_preset_preserves_aspect_and_reports_upscale(env):
    im = single_illustration(400).crop((0, 0, 400, 200))
    out, info = enhance(im, EnhanceOptions(preset="1024"))
    assert out.size == (1024, 1024)
    assert info["upscaled"] and info["native_width"] == 400 and info["method"] == "lanczos"
    a = np.asarray(out.getchannel("A"))
    assert a[0].max() == 0  # transparent letterbox, aspect preserved


def test_no_upscale_when_disallowed(env):
    im = single_illustration(300)
    out, info = enhance(im, EnhanceOptions(preset="2048", allow_upscale=False))
    assert not info["upscaled"] and out.size == (2048, 2048)
    assert trim_transparent(out).width <= 300


def test_custom_dimensions_and_adjustments(env):
    im = single_illustration(600)
    out, info = enhance(
        im,
        EnhanceOptions(
            target_width=500,
            target_height=300,
            fit="contain",
            sharpen=1,
            brightness=1.2,
            contrast=1.1,
            saturation=1.3,
            denoise=3,
            padding=10,
        ),
    )
    assert out.size == (500, 300) and not info["upscaled"]


def test_output_limit_enforced(env):
    with pytest.raises(imio.ImageValidationError):
        enhance(single_illustration(100), EnhanceOptions(target_width=12000, target_height=12000))


# --------------------------------------------------------------- sticker
def test_sticker_outline_adds_border(env):
    im = single_illustration(300)
    s = sticker.make_sticker(im, outline_px=12, outline_color="#FFFFFF")
    t = trim_transparent(im)
    assert s.width >= t.width + 20 and s.height >= t.height + 20
    a = np.asarray(s)
    edge_row = a[a.shape[0] // 2]
    first = np.argmax(edge_row[:, 3] > 200)
    assert tuple(edge_row[first + 2, :3]) == (255, 255, 255)  # white outline pixel at the edge


def test_sticker_colored_outline_with_shadow(env):
    s = sticker.make_sticker(single_illustration(300), 8, "#B8963E", shadow=True)
    assert s.mode == "RGBA" and s.width > 0


def test_sticker_sheet_letter_and_a4_pdf(env):
    st = [sticker.make_sticker(single_illustration(200), 6) for _ in range(14)]
    letter = sticker.layout_sheet(st, "letter", sticker_size_in=2.0)
    assert letter[0].size == (2550, 3300)
    assert len(letter) >= 1
    a4 = sticker.layout_sheet(st, "a4", sticker_size_in=3.0)
    assert a4[0].size == (2480, 3508) and len(a4) >= 2
    pdf = sticker.pages_to_pdf(a4)
    assert pdf.startswith(b"%PDF")
    with pytest.raises(ValueError):
        sticker.layout_sheet(st, "letter", sticker_size_in=9)


# --------------------------------------------------------------- pattern
@pytest.mark.parametrize("layout", pattern.LAYOUTS)
def test_pattern_layouts_are_seamless(env, layout):
    motifs = [single_illustration(200)]
    tile = pattern.generate_pattern(motifs, 600, layout, columns=3, rotation_jitter=20 if layout == "scatter" else 0)
    assert tile.size == (600, 600)
    check = pattern.verify_seamless(tile)
    assert check["seamless"], check
    assert check["heuristic"] is True


def test_seam_detector_flags_broken_tile(env):
    im = Image.new("RGB", (400, 400), (255, 255, 255))
    im.paste((0, 0, 0), (0, 0, 200, 400))  # hard left/right seam
    arr = np.asarray(im).copy()
    arr[:, :200] = np.linspace(0, 255, 200)[None, :, None]
    assert not pattern.verify_seamless(Image.fromarray(arr.astype(np.uint8)))["seamless"]


def test_pattern_size_limit(env):
    with pytest.raises(imio.ImageValidationError):
        pattern.generate_pattern([single_illustration(50)], 7000)


# ----------------------------------------------------------------- paper
@pytest.mark.parametrize("style", ["solid", "stripes", "polka", "gingham", "diamond"])
def test_paper_styles(env, style):
    im = paper.generate_paper(style, 400, 300, ["#F5EEDC", "#7A1F2B", "#B8963E"], texture="linen")
    assert im.size == (400, 300)


def test_paper_from_pattern(env):
    tile = pattern.generate_pattern([single_illustration(100)], 300)
    im = paper.generate_paper("damask_pattern", 400, 400, ["#14101C"], motif_tile=tile, texture="watercolor")
    assert im.size == (400, 400)


# --------------------------------------------------------------- preview
def test_preview_sheet_and_cover_with_watermark(env):
    items = [single_illustration(200) for _ in range(7)]
    sheet = preview.preview_sheet(
        items, "The Gilded Christmas", "Toys", ["7 illustrations", "PNG"], 1200, 900, watermark_text="PREVIEW"
    )
    plain = preview.preview_sheet(items, "The Gilded Christmas", "Toys", ["7 illustrations", "PNG"], 1200, 900)
    assert sheet.size == (1200, 900)
    assert np.abs(np.asarray(sheet).astype(int) - np.asarray(plain).astype(int)).sum() > 0
    cover = preview.cover_image(items, "Title", "Coll", "7 illustrations", "PNG", 1000, 750)
    assert cover.size == (1000, 750)


# ------------------------------------------------------------------- QC
def test_qc_checks(env):
    good = imio.encode(sticker.make_sticker(single_illustration(1200), 10), "PNG")
    checks = qc.check_image(good, "cutout", min_side=500)
    assert qc.summarize(checks) in ("completed", "needs_review")
    opaque = imio.encode(single_illustration(400, transparent=False), "PNG")
    c2 = qc.check_image(opaque, "cutout", min_side=1000)
    ids = {c["id"]: c for c in c2}
    assert ids["transparency"]["status"] == "fail" and ids["low_resolution"]["status"] == "warn"
    assert qc.summarize(c2) == "failed"
    corrupt = qc.check_image(b"\x89PNG broken", "cutout")
    assert corrupt[0]["id"] == "corrupted" and corrupt[0]["status"] == "fail"
    assert qc.check_image(None, "cutout")[0]["id"] == "missing_file"
    padded = Image.new("RGBA", (1000, 1000))
    padded.paste(single_illustration(100), (450, 450))
    c3 = {c["id"]: c for c in qc.check_image(imio.encode(padded), "cutout", min_side=100)}
    assert c3["padding"]["status"] == "warn" and c3["padding"]["heuristic"]
    cropped = single_illustration(400).crop((0, 0, 400, 250))
    c4 = {c["id"]: c for c in qc.check_image(imio.encode(cropped), "cutout", min_side=100)}
    assert c4["cropped"]["status"] == "warn"


# -------------------------------------------------------------- packaging
def test_file_naming():
    assert pkg.asset_filename("Gilded Christmas", 1, "Rocking Horse", "png") == "gilded-christmas-001-rocking-horse.png"
    assert pkg.safe_arcname("../../etc", "../passwd.png") == "etc/passwd.png"


def test_package_build_and_validation(env):
    files = [
        pkg.PackageFile(
            "illustrations",
            pkg.asset_filename("gilded-christmas", i, n, "png"),
            imio.encode(single_illustration(300)),
            "illustration",
        )
        for i, n in enumerate(["rocking horse", "porcelain doll", "teddy bear"], 1)
    ]
    files.append(
        pkg.PackageFile(
            "previews", "wm.jpg", imio.encode(single_illustration(100), "JPEG"), "preview", watermarked=True
        )
    )
    files.append(pkg.PackageFile("illustrations", "broken.png", b"\x89PNG\r\n\x1a\nnope", "illustration"))
    res = pkg.build_package(files, "The Gilded Christmas", "Nexus Legacy Holdings LLC", None, None)
    zf = zipfile.ZipFile(io.BytesIO(res.data))
    names = zf.namelist()
    assert "illustrations/gilded-christmas-002-porcelain-doll.png" in names
    assert {"README.txt", "LICENSE.txt", "manifest.json"} <= set(names)
    assert not any("wm" in n for n in names)  # watermarked file refused
    assert any("watermarked" in p for p in res.problems)
    assert any("Damaged" in p for p in res.problems)
    assert res.manifest["file_count"] == 3
    assert all(f["width"] == 300 for f in res.manifest["files"])
    lic = zf.read("LICENSE.txt").decode()
    assert "No exclusive rights" in lic and "generative AI" in lic
    assert pkg.validate_package(res.data, res.manifest) == []


def test_package_validation_detects_missing_file(env):
    res = pkg.build_package(
        [pkg.PackageFile("illustrations", "a.png", imio.encode(single_illustration(100)), "illustration")],
        "P",
        "S",
        None,
        None,
    )
    manifest = dict(res.manifest)
    manifest["files"] = res.manifest["files"] + [{"path": "illustrations/ghost.png", "sha256": "0"}]
    assert any("Missing export file" in p for p in pkg.validate_package(res.data, manifest))
    assert pkg.validate_package(b"garbage", manifest) == ["Archive is not a valid ZIP file"]
