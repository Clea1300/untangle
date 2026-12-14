"""Sticker creation: outlines, drop shadows and printable sticker sheets."""

from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image, ImageColor

from .io import ensure_output_size
from .separation import trim_transparent

PAGE_SIZES_IN = {"letter": (8.5, 11.0), "a4": (8.2677, 11.6929)}


def parse_color(c: str | tuple | list | None, default: str = "#FFFFFF") -> tuple[int, int, int]:
    if c is None or c == "":
        c = default
    if isinstance(c, (tuple, list)):
        return tuple(int(v) for v in c[:3])  # type: ignore[return-value]
    return ImageColor.getrgb(str(c))[:3]


def make_sticker(
    im: Image.Image,
    outline_px: int = 24,
    outline_color="#FFFFFF",
    shadow: bool = False,
    shadow_offset: tuple[int, int] = (8, 10),
    shadow_blur: float = 10.0,
    shadow_opacity: float = 0.35,
    smooth: bool = True,
) -> Image.Image:
    src = trim_transparent(im.convert("RGBA"))
    outline_px = int(np.clip(outline_px, 0, 400))
    pad = outline_px + (int(max(abs(shadow_offset[0]), abs(shadow_offset[1])) + shadow_blur * 3) if shadow else 0) + 4
    w, h = src.width + 2 * pad, src.height + 2 * pad
    ensure_output_size(w, h)
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    base.paste(src, (pad, pad))
    a = np.asarray(base.getchannel("A"))
    solid = (a > 24).astype(np.uint8)

    if outline_px > 0:
        # distance transform gives a smooth, evenly thick outline (better than square dilation)
        dist = cv2.distanceTransform((1 - solid).astype(np.uint8), cv2.DIST_L2, 5)
        outline = np.clip((outline_px + 1.0 - dist), 0, 1)
        if smooth:
            outline = cv2.GaussianBlur(outline.astype(np.float32), (0, 0), 0.8)
        # fill interior holes inside the outline so the sticker is one die-cut shape
        filled = (outline > 0.5).astype(np.uint8) * 255
        cnts, _ = cv2.findContours(filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        hull = np.zeros_like(filled)
        cv2.drawContours(hull, cnts, -1, 255, cv2.FILLED)
        outline = np.maximum(outline, hull.astype(np.float32) / 255.0)
    else:
        outline = solid.astype(np.float32)

    color = parse_color(outline_color)
    layer = np.zeros((h, w, 4), np.uint8)
    layer[..., :3] = color
    layer[..., 3] = (np.clip(outline, 0, 1) * 255).astype(np.uint8)
    sticker = Image.fromarray(layer, "RGBA")
    sticker = Image.alpha_composite(sticker, base)

    if shadow:
        sa = cv2.GaussianBlur(np.asarray(sticker.getchannel("A")).astype(np.float32), (0, 0), max(0.1, shadow_blur))
        sa = np.roll(sa, (int(shadow_offset[1]), int(shadow_offset[0])), axis=(0, 1))
        sh = np.zeros((h, w, 4), np.uint8)
        sh[..., 3] = np.clip(sa * float(shadow_opacity), 0, 255).astype(np.uint8)
        sticker = Image.alpha_composite(Image.fromarray(sh, "RGBA"), sticker)
    return trim_transparent(sticker, margin=2)


def layout_sheet(
    stickers: list[Image.Image],
    page: str = "letter",
    dpi: int = 300,
    margin_in: float = 0.5,
    spacing_in: float = 0.25,
    sticker_size_in: float = 2.0,
    background: str | None = None,
) -> list[Image.Image]:
    """Shelf-pack stickers onto one or more pages. Returns a list of page images."""
    if page not in PAGE_SIZES_IN:
        raise ValueError("page must be 'letter' or 'a4'")
    pw, ph = (int(round(v * dpi)) for v in PAGE_SIZES_IN[page])
    ensure_output_size(pw, ph)
    margin = int(margin_in * dpi)
    spacing = int(spacing_in * dpi)
    target = int(sticker_size_in * dpi)
    usable_w = pw - 2 * margin
    if target > usable_w or target <= 0:
        raise ValueError("Sticker size does not fit the printable area")

    scaled = []
    for s in stickers:
        k = target / max(s.size)
        scaled.append(s.resize((max(1, int(s.width * k)), max(1, int(s.height * k))), Image.Resampling.LANCZOS))

    def new_page() -> Image.Image:
        if background:
            return Image.new("RGBA", (pw, ph), parse_color(background) + (255,))
        return Image.new("RGBA", (pw, ph), (0, 0, 0, 0))

    pages = [new_page()]
    x, y, row_h = margin, margin, 0
    for s in scaled:
        if x + s.width > pw - margin:
            x, y = margin, y + row_h + spacing
            row_h = 0
        if y + s.height > ph - margin:
            pages.append(new_page())
            x, y, row_h = margin, margin, 0
        pages[-1].alpha_composite(s, (x, y))
        x += s.width + spacing
        row_h = max(row_h, s.height)
    return pages


def pages_to_pdf(pages: list[Image.Image], dpi: int = 300) -> bytes:
    rgb = []
    for p in pages:
        bg = Image.new("RGB", p.size, (255, 255, 255))
        bg.paste(p, mask=p.getchannel("A") if p.mode == "RGBA" else None)
        rgb.append(bg)
    buf = io.BytesIO()
    rgb[0].save(buf, format="PDF", resolution=float(dpi), save_all=True, append_images=rgb[1:])
    return buf.getvalue()
