"""Synthetic test artwork (no copyrighted images needed).

Generates clipart-sheet-like images: several distinct "illustrations" (stars,
ornaments, gift boxes, trees) laid out irregularly on solid, transparent or
textured backgrounds.
"""

from __future__ import annotations

import io
import math
import random

from PIL import Image, ImageDraw, ImageFilter

GOLD = (184, 150, 62)
BURGUNDY = (122, 31, 43)
EMERALD = (31, 81, 53)
IVORY = (245, 238, 220)


def _star(d: ImageDraw.ImageDraw, cx, cy, r, fill):
    pts = []
    for i in range(10):
        ang = math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(ang), cy - rr * math.sin(ang)))
    d.polygon(pts, fill=fill, outline=(60, 40, 10))


def _ornament(d, cx, cy, r, fill):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=(40, 20, 20), width=3)
    d.rectangle([cx - r * 0.25, cy - r * 1.25, cx + r * 0.25, cy - r * 0.9], fill=GOLD)
    d.arc([cx - r * 0.7, cy - r * 0.4, cx + r * 0.7, cy + r * 0.4], 0, 180, fill=GOLD, width=4)


def _gift(d, cx, cy, r, fill):
    d.rectangle([cx - r, cy - r * 0.8, cx + r, cy + r], fill=fill, outline=(30, 30, 30), width=3)
    d.rectangle([cx - r * 0.15, cy - r * 0.8, cx + r * 0.15, cy + r], fill=GOLD)
    d.ellipse([cx - r * 0.6, cy - r * 1.3, cx, cy - r * 0.8], outline=GOLD, width=6)
    d.ellipse([cx, cy - r * 1.3, cx + r * 0.6, cy - r * 0.8], outline=GOLD, width=6)


def _tree(d, cx, cy, r, fill):
    d.polygon([(cx, cy - r * 1.2), (cx - r, cy + r * 0.6), (cx + r, cy + r * 0.6)], fill=fill)
    d.rectangle([cx - r * 0.15, cy + r * 0.6, cx + r * 0.15, cy + r], fill=(90, 60, 30))
    for k in range(5):
        d.ellipse(
            [cx - 6 + (k - 2) * r * 0.3, cy - 6 + k * r * 0.2, cx + 6 + (k - 2) * r * 0.3, cy + 6 + k * r * 0.2],
            fill=GOLD,
        )


SHAPES = [
    (_star, GOLD),
    (_ornament, BURGUNDY),
    (_gift, EMERALD),
    (_tree, EMERALD),
    (_ornament, GOLD),
    (_gift, BURGUNDY),
]


def clipart_sheet(
    n: int = 6, size: tuple[int, int] = (1600, 1100), background: str = "solid", seed: int = 1, irregular: bool = True
) -> tuple[Image.Image, list[tuple[int, int, int, int]]]:
    """Return (image, ground-truth boxes). background: solid | transparent | textured."""
    rng = random.Random(seed)
    w, h = size
    if background == "transparent":
        im = Image.new("RGBA", size, (0, 0, 0, 0))
    elif background == "textured":
        im = Image.new("RGB", size, IVORY)
        dd = ImageDraw.Draw(im)
        for _ in range(4000):
            x, y = rng.randrange(w), rng.randrange(h)
            c = rng.randint(200, 240)
            dd.point((x, y), fill=(c, c - 8, c - 30))
        im = im.filter(ImageFilter.GaussianBlur(1.2))
    else:
        im = Image.new("RGB", size, (255, 255, 255))
    d = ImageDraw.Draw(im)
    cols = 3
    rows = math.ceil(n / cols)
    boxes = []
    for i in range(n):
        r_, c_ = divmod(i, cols)
        cw, ch = w / cols, h / rows
        r = int(min(cw, ch) * (0.28 if not irregular else rng.uniform(0.22, 0.32)))
        cx = int(cw * (c_ + 0.5) + (rng.uniform(-0.12, 0.12) * cw if irregular else 0))
        cy = int(ch * (r_ + 0.5) + (rng.uniform(-0.1, 0.1) * ch if irregular else 0))
        fn, color = SHAPES[i % len(SHAPES)]
        fn(d, cx, cy, r, color + ((255,) if im.mode == "RGBA" else ()))
        boxes.append((cx - int(r * 1.05), cy - int(r * 1.35), cx + int(r * 1.05), cy + int(r * 1.05)))
    return im, boxes


def single_illustration(size: int = 600, transparent: bool = True) -> Image.Image:
    im = Image.new("RGBA" if transparent else "RGB", (size, size), (0, 0, 0, 0) if transparent else (255, 255, 255))
    d = ImageDraw.Draw(im)
    _ornament(d, size / 2, size / 2 + size * 0.05, size * 0.3, BURGUNDY + ((255,) if transparent else ()))
    return im


def to_bytes(im: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    if fmt == "JPEG" and im.mode == "RGBA":
        im = im.convert("RGB")
    im.save(buf, format=fmt)
    return buf.getvalue()


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua else 0.0
