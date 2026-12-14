"""Coordinated digital paper generation (procedural, seamless where possible)."""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .io import ensure_output_size
from .sticker import parse_color

STYLES = ("solid", "stripes", "polka", "gingham", "diamond", "damask_pattern")
TEXTURES = ("none", "paper", "linen", "watercolor")


def _wrap_noise(h: int, w: int, sigma: float, rng: np.random.Generator) -> np.ndarray:
    n = rng.standard_normal((h, w)).astype(np.float32)
    if sigma > 0:  # blur on a wrap-padded copy so the texture tiles seamlessly
        pad = int(min(max(1, sigma * 3), h - 1, w - 1)) if min(h, w) > 1 else 0
        padded = np.pad(n, ((pad, pad), (pad, pad)), mode="wrap") if pad else n
        blurred = cv2.GaussianBlur(padded, (0, 0), sigma)
        n = blurred[pad : pad + h, pad : pad + w] if pad else blurred
    n -= n.mean()
    n /= n.std() + 1e-6
    return n


def apply_texture(im: Image.Image, texture: str = "paper", strength: float = 0.5, seed: int = 3) -> Image.Image:
    if texture == "none" or strength <= 0:
        return im
    if texture not in TEXTURES:
        raise ValueError(f"texture must be one of {TEXTURES}")
    rng = np.random.default_rng(seed)
    arr = np.asarray(im.convert("RGB")).astype(np.float32)
    h, w = arr.shape[:2]
    if texture == "paper":
        n = _wrap_noise(h, w, 0.8, rng) * 6 + _wrap_noise(h, w, 6, rng) * 4
    elif texture == "linen":
        hx = _wrap_noise(h, 1, 0, rng).repeat(w, axis=1)
        vy = _wrap_noise(1, w, 0, rng).repeat(h, axis=0)
        n = (hx + vy) * 4 + _wrap_noise(h, w, 0.6, rng) * 3
    else:  # watercolor blooms
        n = _wrap_noise(h, w, max(h, w) / 60, rng) * 14 + _wrap_noise(h, w, 2, rng) * 3
    arr = np.clip(arr + n[..., None] * strength, 0, 255)
    return Image.fromarray(arr.astype(np.uint8))


def generate_paper(
    style: str,
    width: int,
    height: int,
    colors: list[str],
    scale: int = 8,
    texture: str = "paper",
    texture_strength: float = 0.5,
    motif_tile: Image.Image | None = None,
    seed: int = 3,
) -> Image.Image:
    if style not in STYLES:
        raise ValueError(f"style must be one of {STYLES}")
    ensure_output_size(width, height)
    cols = [parse_color(c) for c in (colors or ["#F5EEDC", "#7A1F2B", "#B8963E", "#1F5135"])]
    while len(cols) < 3:
        cols.append(cols[-1])
    base, c2, c3 = cols[0], cols[1], cols[2]
    im = Image.new("RGB", (width, height), base)
    d = ImageDraw.Draw(im)
    unit = max(8, int(min(width, height) / max(1, scale)))

    if style == "stripes":
        sw = unit // 2
        for x in range(0, width + unit, unit):
            d.rectangle([x, 0, x + sw // 2, height], fill=c2)
            d.rectangle([x + sw, 0, x + sw + max(1, sw // 6), height], fill=c3)
    elif style == "polka":
        r = unit // 6
        for j, y in enumerate(range(0, height + unit, unit // 2)):
            off = unit // 2 if j % 2 else 0
            for x in range(-unit, width + unit, unit):
                cx = x + off
                d.ellipse([cx - r, y - r, cx + r, y + r], fill=c2)
    elif style == "gingham":
        arr = np.asarray(im).astype(np.float32)
        band = (np.arange(width) // (unit // 2)) % 2 == 0
        bandy = (np.arange(height) // (unit // 2)) % 2 == 0
        col = np.array(c2, np.float32)
        a = 0.45 * band[None, :].astype(np.float32) + 0.45 * bandy[:, None].astype(np.float32)
        arr = arr * (1 - a[..., None]) + col * a[..., None]
        im = Image.fromarray(arr.astype(np.uint8))
        d = ImageDraw.Draw(im)
    elif style == "diamond":
        half = unit // 2
        for j, y in enumerate(range(-unit, height + unit, half)):
            for x in range(-unit, width + unit, unit):
                cx = x + (half if j % 2 else 0)
                d.polygon(
                    [(cx, y - half // 2), (cx + half // 2, y), (cx, y + half // 2), (cx - half // 2, y)],
                    outline=c3,
                    fill=c2 if (j % 4 == 0) else None,
                )
    elif style == "damask_pattern":
        if motif_tile is None:
            raise ValueError("damask_pattern style needs a pattern tile")
        t = motif_tile.convert("RGBA")
        k = unit * 4 / max(t.size)
        t = t.resize((max(1, int(t.width * k)), max(1, int(t.height * k))), Image.Resampling.LANCZOS)
        layer = Image.new("RGBA", (width, height), base + (255,))
        for y in range(0, height, t.height):
            for x in range(0, width, t.width):
                layer.alpha_composite(t, (x, y))
        im = layer.convert("RGB")
    return apply_texture(im, texture, texture_strength, seed)
