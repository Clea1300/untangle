"""Seamless repeating pattern generation and edge-continuity verification."""

from __future__ import annotations

import random

import numpy as np
from PIL import Image

from .io import ensure_output_size
from .separation import trim_transparent
from .sticker import parse_color

LAYOUTS = ("straight", "half_drop", "brick", "scatter", "mirror")
SIZE_PRESETS = {"3600": 3600, "6000": 6000}


def _prep_motifs(motifs: list[Image.Image], cell: float, scale: float, spacing: int) -> list[Image.Image]:
    out = []
    box = max(4, int(cell * scale) - spacing)
    for m in motifs:
        t = trim_transparent(m.convert("RGBA"))
        k = box / max(t.size)
        out.append(t.resize((max(1, int(t.width * k)), max(1, int(t.height * k))), Image.Resampling.LANCZOS))
    return out


def _paste_wrapped(tile: Image.Image, m: Image.Image, cx: float, cy: float) -> None:
    tile_w, tile_h = tile.size
    x0, y0 = int(round(cx - m.width / 2)), int(round(cy - m.height / 2))
    for dx in (-tile_w, 0, tile_w):
        for dy in (-tile_h, 0, tile_h):
            x, y = x0 + dx, y0 + dy
            if x < tile_w and y < tile_h and x + m.width > 0 and y + m.height > 0:
                tile.alpha_composite(
                    m,
                    (max(0, x), max(0, y)),
                    (max(0, -x), max(0, -y), min(m.width, tile_w - x), min(m.height, tile_h - y)),
                )


def _rotate(m: Image.Image, deg: float) -> Image.Image:
    return m if not deg else m.rotate(deg, resample=Image.Resampling.BICUBIC, expand=True)


def generate_pattern(
    motifs: list[Image.Image],
    size: int = 3600,
    layout: str = "straight",
    columns: int = 4,
    scale: float = 0.8,
    spacing: int = 0,
    rotation: float = 0.0,
    rotation_jitter: float = 0.0,
    background: str | None = "#F5EEDC",
    seed: int = 7,
    alternate_flip: bool = False,
) -> Image.Image:
    if layout not in LAYOUTS:
        raise ValueError(f"layout must be one of {LAYOUTS}")
    if not motifs:
        raise ValueError("At least one motif is required")
    size = int(size)
    ensure_output_size(size, size)
    columns = int(np.clip(columns, 1, 40))
    rng = random.Random(seed)
    bg = (parse_color(background) + (255,)) if background else (0, 0, 0, 0)

    if layout == "mirror":
        half = size // 2
        q = generate_pattern(
            motifs,
            half,
            "straight",
            max(1, columns // 2),
            scale,
            spacing,
            rotation,
            rotation_jitter,
            background,
            seed,
            alternate_flip,
        )
        tile = Image.new("RGBA", (half * 2, half * 2), bg)
        tile.paste(q, (0, 0))
        tile.paste(q.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (half, 0))
        tile.paste(q.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (0, half))
        tile.paste(q.transpose(Image.Transpose.ROTATE_180), (half, half))
        return tile if tile.size == (size, size) else tile.resize((size, size), Image.Resampling.LANCZOS)

    tile = Image.new("RGBA", (size, size), bg)
    cell = size / columns
    prepared = _prep_motifs(motifs, cell, scale, spacing)
    positions: list[tuple[float, float]] = []
    if layout == "scatter":
        n = columns * columns
        min_d = cell * 0.75
        tries = 0
        while len(positions) < n and tries < n * 200:
            tries += 1
            p = (rng.random() * size, rng.random() * size)
            ok = True
            for q in positions:
                dx = min(abs(p[0] - q[0]), size - abs(p[0] - q[0]))
                dy = min(abs(p[1] - q[1]), size - abs(p[1] - q[1]))
                if dx * dx + dy * dy < min_d * min_d:
                    ok = False
                    break
            if ok:
                positions.append(p)
    else:
        for j in range(columns):
            for i in range(columns):
                cx, cy = (i + 0.5) * cell, (j + 0.5) * cell
                if layout == "half_drop" and i % 2:
                    cy += cell / 2
                if layout == "brick" and j % 2:
                    cx += cell / 2
                positions.append((cx % size, cy % size))

    for idx, (cx, cy) in enumerate(positions):
        m = prepared[idx % len(prepared)] if layout != "scatter" else prepared[rng.randrange(len(prepared))]
        if alternate_flip and idx % 2:
            m = m.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        deg = rotation + (rng.uniform(-rotation_jitter, rotation_jitter) if rotation_jitter else 0)
        _paste_wrapped(tile, _rotate(m, deg), cx, cy)
    return tile


def verify_seamless(tile: Image.Image, tolerance: float = 1.6) -> dict:
    """Heuristic edge-continuity check.

    Compares the pixel difference across the wrap-around seam (last column →
    first column, last row → first row) with the typical difference between
    neighbouring columns/rows inside the tile. A seamless tile has seam
    differences in the same range as interior differences.
    """
    a = np.asarray(tile.convert("RGBA")).astype(np.float32)
    rgb = a[..., :3] * (a[..., 3:4] / 255.0)
    col_diffs = np.abs(np.diff(rgb, axis=1)).mean(axis=(0, 2))
    row_diffs = np.abs(np.diff(rgb, axis=0)).mean(axis=(1, 2))
    seam_x = float(np.abs(rgb[:, 0] - rgb[:, -1]).mean())
    seam_y = float(np.abs(rgb[0] - rgb[-1]).mean())
    ref_x = float(np.percentile(col_diffs, 95)) + 1.0
    ref_y = float(np.percentile(row_diffs, 95)) + 1.0
    ok = seam_x <= ref_x * tolerance and seam_y <= ref_y * tolerance
    return {
        "seamless": bool(ok),
        "seam_x": round(seam_x, 3),
        "seam_y": round(seam_y, 3),
        "interior_p95_x": round(ref_x - 1, 3),
        "interior_p95_y": round(ref_y - 1, 3),
        "heuristic": True,
        "note": "Statistical edge comparison; verify visually in the tiled preview.",
    }
