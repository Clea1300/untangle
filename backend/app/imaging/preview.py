"""Marketplace preview graphics: collection preview sheets and cover images.

Watermarks are applied to promotional previews only. Purchased artwork is never
watermarked (see packaging, which refuses watermarked files).
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..config import get_settings
from .io import ensure_output_size
from .separation import trim_transparent
from .sticker import parse_color

SERIF_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSerif.ttf",
    "/Library/Fonts/Georgia.ttf",
    "C:/Windows/Fonts/georgia.ttf",
]
SANS_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


@lru_cache(maxsize=64)
def font(kind: str, size: int):
    s = get_settings()
    custom = s.font_serif if kind == "serif" else s.font_sans
    for path in ([custom] if custom else []) + (SERIF_CANDIDATES if kind == "serif" else SANS_CANDIDATES):
        if path and Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _text_w(d: ImageDraw.ImageDraw, text: str, f) -> int:
    b = d.textbbox((0, 0), text, font=f)
    return b[2] - b[0]


def _fit_font(d: ImageDraw.ImageDraw, text: str, kind: str, max_w: int, start: int) -> ImageFont.FreeTypeFont:
    size = start
    while size > 12:
        f = font(kind, size)
        if _text_w(d, text, f) <= max_w:
            return f
        size = int(size * 0.92)
    return font(kind, 12)


def watermark(im: Image.Image, text: str, opacity: float = 0.18, color="#FFFFFF") -> Image.Image:
    base = im.convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    size = max(18, base.width // 22)
    f = font("serif", size)
    tw = _text_w(d, text, f) + size * 3
    rgb = parse_color(color)
    a = int(255 * max(0.0, min(1.0, opacity)))
    step_y = size * 4
    for row, y in enumerate(range(-base.height, base.height * 2, step_y)):
        for x in range(-base.width, base.width * 2, tw):
            d.text((x + (tw // 2 if row % 2 else 0), y), text, font=f, fill=rgb + (a,))
    layer = layer.rotate(30, resample=Image.Resampling.BICUBIC, center=(base.width / 2, base.height / 2))
    return Image.alpha_composite(base, layer)


def _checker_or_bg(size: tuple[int, int], bg) -> Image.Image:
    return Image.new("RGBA", size, parse_color(bg) + (255,))


def preview_sheet(
    items: list[Image.Image],
    title: str,
    collection: str,
    subtitle_lines: list[str],
    width: int = 3000,
    height: int = 2250,
    columns: int = 0,
    background="#14101C",
    panel="#F5EEDC",
    accent="#B8963E",
    text_color="#F5EEDC",
    watermark_text: str | None = None,
    brand: str = "",
) -> Image.Image:
    ensure_output_size(width, height)
    canvas = _checker_or_bg((width, height), background)
    d = ImageDraw.Draw(canvas)
    pad = int(width * 0.04)
    header_h = int(height * 0.2)
    accent_rgb = parse_color(accent)
    tf = _fit_font(d, title, "serif", width - 2 * pad, int(height * 0.075))
    d.text((pad, pad), title, font=tf, fill=parse_color(text_color))
    sub = f"{collection}" if collection else ""
    sf = font("sans", max(14, int(height * 0.028)))
    y = pad + tf.size + int(height * 0.015)
    if sub:
        d.text((pad, y), sub.upper(), font=sf, fill=accent_rgb)
    d.line(
        [(pad, header_h - pad // 3), (width - pad, header_h - pad // 3)], fill=accent_rgb, width=max(2, width // 800)
    )

    footer_h = int(height * 0.1)
    grid_top, grid_bottom = header_h, height - footer_h
    n = max(1, len(items))
    if columns <= 0:
        aspect = (width - 2 * pad) / max(1, grid_bottom - grid_top)
        columns = max(1, round(math.sqrt(n * aspect)))
    rows = math.ceil(n / columns)
    cw = (width - 2 * pad) / columns
    ch = (grid_bottom - grid_top) / max(1, rows)
    gap = int(min(cw, ch) * 0.06)
    panel_rgb = parse_color(panel)
    for i, it in enumerate(items):
        r, c = divmod(i, columns)
        x0 = int(pad + c * cw + gap / 2)
        y0 = int(grid_top + r * ch + gap / 2)
        w, h = int(cw - gap), int(ch - gap)
        d.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=max(4, gap // 2), fill=panel_rgb + (255,))
        t = trim_transparent(it)
        k = min((w * 0.86) / t.width, (h * 0.86) / t.height)
        t = t.resize((max(1, int(t.width * k)), max(1, int(t.height * k))), Image.Resampling.LANCZOS)
        canvas.alpha_composite(t, (x0 + (w - t.width) // 2, y0 + (h - t.height) // 2))

    ff = font("sans", max(14, int(height * 0.024)))
    info = "   •   ".join(subtitle_lines)
    d.text((pad, height - footer_h + footer_h // 3), info, font=ff, fill=parse_color(text_color))
    if brand:
        bw = _text_w(d, brand, ff)
        d.text((width - pad - bw, height - footer_h + footer_h // 3), brand, font=ff, fill=accent_rgb)
    if watermark_text:
        canvas = watermark(canvas, watermark_text)
    return canvas.convert("RGB")


def cover_image(
    items: list[Image.Image],
    title: str,
    collection: str,
    count_line: str,
    formats_line: str,
    width: int = 3000,
    height: int = 2250,
    background="#14101C",
    accent="#B8963E",
    text_color="#F5EEDC",
    watermark_text: str | None = None,
    brand: str = "",
) -> Image.Image:
    ensure_output_size(width, height)
    canvas = _checker_or_bg((width, height), background)
    d = ImageDraw.Draw(canvas)
    accent_rgb = parse_color(accent)
    border = max(6, width // 120)
    d.rectangle([border, border, width - border, height - border], outline=accent_rgb, width=max(2, border // 3))
    # hero arrangement: up to 5 illustrations in an arc across the lower half
    hero = [trim_transparent(i) for i in items[:5]]
    if hero:
        slot = width * 0.82 / len(hero)
        for idx, t in enumerate(hero):
            k = min(slot * 1.1 / t.width, height * 0.42 / t.height)
            t = t.resize((max(1, int(t.width * k)), max(1, int(t.height * k))), Image.Resampling.LANCZOS)
            cx = width * 0.09 + slot * (idx + 0.5)
            lift = abs(idx - (len(hero) - 1) / 2) * height * 0.03
            canvas.alpha_composite(t, (int(cx - t.width / 2), int(height * 0.93 - t.height + lift)))
    pad = int(width * 0.06)
    tf = _fit_font(d, title, "serif", width - 2 * pad, int(height * 0.095))
    tw = _text_w(d, title, tf)
    d.text(((width - tw) // 2, int(height * 0.1)), title, font=tf, fill=parse_color(text_color))
    sf = font("sans", int(height * 0.034))
    for i, line in enumerate([collection.upper(), count_line, formats_line]):
        if not line:
            continue
        lw = _text_w(d, line, sf)
        d.text(
            ((width - lw) // 2, int(height * 0.1) + tf.size + int(height * 0.03) + i * int(sf.size * 1.6)),
            line,
            font=sf,
            fill=accent_rgb if i == 0 else parse_color(text_color),
        )
    if brand:
        bf = font("sans", int(height * 0.022))
        d.text((pad, height - pad), brand, font=bf, fill=accent_rgb)
    if watermark_text:
        canvas = watermark(canvas, watermark_text)
    return canvas.convert("RGB")
