"""Clipart-sheet separation: find individual illustrations in a generated sheet.

Strategies
----------
* ``auto``        – alpha mask if the sheet is transparent, otherwise background-colour
                    distance; switches to edge analysis when the background is busy.
* ``contour``     – external contours of the foreground mask.
* ``components``  – connected-component analysis of the foreground mask.
* ``edges``       – Canny edge map + morphological closing (complex/textured backgrounds).
* ``grid``        – fixed rows x columns, each cell tightened to its content.

Nothing assumes evenly spaced objects; nearby fragments of one illustration
(e.g. a doll and its separate ribbon) are joined with a configurable gap, and
every result can be corrected manually (add / delete / move / split / merge).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import cv2
import numpy as np
from PIL import Image

METHODS = ("auto", "contour", "components", "edges", "grid")


@dataclass
class Region:
    x: int
    y: int
    w: int
    h: int
    label: str = ""
    method: str = ""
    score: float = 1.0

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h

    @property
    def area(self) -> int:
        return self.w * self.h

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Region:
        return cls(
            x=int(d["x"]),
            y=int(d["y"]),
            w=int(d["w"]),
            h=int(d["h"]),
            label=str(d.get("label", ""))[:120],
            method=str(d.get("method", "manual")),
            score=float(d.get("score", 1.0)),
        )

    def clamp(self, width: int, height: int) -> Region:
        x = max(0, min(self.x, width - 1))
        y = max(0, min(self.y, height - 1))
        x2 = max(x + 1, min(self.x2, width))
        y2 = max(y + 1, min(self.y2, height))
        return Region(x, y, x2 - x, y2 - y, self.label, self.method, self.score)


# --------------------------------------------------------------------- masks
def _border_pixels(arr: np.ndarray, frac: float = 0.01) -> np.ndarray:
    h, w = arr.shape[:2]
    b = max(2, int(min(h, w) * frac))
    parts = [
        arr[:b].reshape(-1, arr.shape[2]),
        arr[-b:].reshape(-1, arr.shape[2]),
        arr[:, :b].reshape(-1, arr.shape[2]),
        arr[:, -b:].reshape(-1, arr.shape[2]),
    ]
    return np.concatenate(parts, axis=0)


def estimate_background(rgb: np.ndarray) -> tuple[np.ndarray, float]:
    """Return (median border colour, border colour spread). High spread = busy background."""
    border = _border_pixels(rgb).astype(np.float32)
    med = np.median(border, axis=0)
    spread = float(np.median(np.linalg.norm(border - med, axis=1)))
    return med, spread


def _lab_distance(rgb: np.ndarray, color: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    c = cv2.cvtColor(color.reshape(1, 1, 3).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]
    return np.linalg.norm(lab - c, axis=2)


def _edge_mask(rgb: np.ndarray, sensitivity: int) -> np.ndarray:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    med = float(np.median(gray))
    k = 0.66 - (sensitivity - 50) / 250.0  # higher sensitivity → lower thresholds
    lo, hi = int(max(0, (1.0 - k) * med)), int(min(255, (1.0 + k) * med))
    if hi - lo < 20:
        lo, hi = 30, 90
    edges = cv2.Canny(gray, lo, hi)
    edges = cv2.dilate(edges, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=2)
    # fill closed shapes
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(edges)
    cv2.drawContours(filled, contours, -1, 255, thickness=cv2.FILLED)
    return filled > 0


def foreground_mask(im: Image.Image, sensitivity: int = 50, method: str = "auto") -> tuple[np.ndarray, str]:
    """Boolean foreground mask plus the name of the strategy actually used."""
    sensitivity = int(np.clip(sensitivity, 0, 100))
    if im.mode == "RGBA":
        a = np.asarray(im.getchannel("A"))
        if (a < 250).mean() > 0.01 and method != "edges":
            thr = int(np.interp(sensitivity, [0, 100], [128, 4]))
            return a > thr, "alpha"
    rgb = np.asarray(im.convert("RGB"))
    if method == "edges":
        return _edge_mask(rgb, sensitivity), "edges"
    bg, spread = estimate_background(rgb)
    if method == "auto" and spread > 18:
        return _edge_mask(rgb, sensitivity), "edges"
    tol = float(np.interp(sensitivity, [0, 100], [40, 6])) + spread
    return _lab_distance(rgb, bg) > tol, "color"


def _clean(mask: np.ndarray, gap: int) -> np.ndarray:
    m = mask.astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    if gap > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (gap * 2 + 1, gap * 2 + 1))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k)
    return m


# ---------------------------------------------------------------- box helpers
def _expand(r: Region, d: int) -> tuple[int, int, int, int]:
    return r.x - d, r.y - d, r.x2 + d, r.y2 + d


def _overlap(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def merge_overlapping(regions: list[Region], gap: int = 0) -> list[Region]:
    regs = list(regions)
    changed = True
    while changed:
        changed = False
        out: list[Region] = []
        while regs:
            cur = regs.pop()
            i = 0
            while i < len(regs):
                if _overlap(_expand(cur, gap), _expand(regs[i], 0)):
                    o = regs.pop(i)
                    cur = union([cur, o])
                    changed = True
                else:
                    i += 1
            out.append(cur)
        regs = out
    return regs


def union(regions: list[Region]) -> Region:
    x = min(r.x for r in regions)
    y = min(r.y for r in regions)
    x2 = max(r.x2 for r in regions)
    y2 = max(r.y2 for r in regions)
    labels = [r.label for r in regions if r.label]
    return Region(x, y, x2 - x, y2 - y, labels[0] if labels else "", "merged", 1.0)


def reading_order(regions: list[Region]) -> list[Region]:
    """Sort top-to-bottom in row bands, then left-to-right."""
    rs = sorted(regions, key=lambda r: r.y + r.h / 2)
    rows: list[list[Region]] = []
    for r in rs:
        cy = r.y + r.h / 2
        if rows:
            last = rows[-1]
            top = min(o.y for o in last)
            bottom = max(o.y2 for o in last)
            if top <= cy <= bottom:
                last.append(r)
                continue
        rows.append([r])
    out: list[Region] = []
    for row in rows:
        out.extend(sorted(row, key=lambda r: r.x))
    return out


# -------------------------------------------------------------------- detect
def detect_regions(
    im: Image.Image,
    method: str = "auto",
    sensitivity: int = 50,
    min_area_ratio: float | None = None,
    merge_gap: int | None = None,
    grid_rows: int = 0,
    grid_cols: int = 0,
    max_regions: int = 200,
) -> tuple[list[Region], dict]:
    if method not in METHODS:
        raise ValueError(f"Unknown method {method!r}")
    w, h = im.size
    total = w * h
    if min_area_ratio is None:
        min_area_ratio = float(np.interp(sensitivity, [0, 100], [0.006, 0.0004]))
    min_area = max(16, int(total * min_area_ratio))
    if merge_gap is None:
        merge_gap = max(2, int(min(w, h) * 0.012))

    if method == "grid":
        if grid_rows < 1 or grid_cols < 1:
            raise ValueError("grid method needs grid_rows and grid_cols >= 1")
        mask, used = foreground_mask(im, sensitivity, "auto")
        regions = []
        for r in range(grid_rows):
            for c in range(grid_cols):
                x0, x1 = round(c * w / grid_cols), round((c + 1) * w / grid_cols)
                y0, y1 = round(r * h / grid_rows), round((r + 1) * h / grid_rows)
                cell = mask[y0:y1, x0:x1]
                if cell.sum() < max(4, min_area // 4):
                    continue
                ys, xs = np.nonzero(cell)
                regions.append(
                    Region(
                        x0 + int(xs.min()),
                        y0 + int(ys.min()),
                        int(xs.max() - xs.min() + 1),
                        int(ys.max() - ys.min() + 1),
                        method="grid",
                    )
                )
        return reading_order(regions), {"strategy": f"grid+{used}", "min_area": min_area}

    mask_method = "edges" if method == "edges" else "auto"
    mask, used = foreground_mask(im, sensitivity, mask_method)
    m = _clean(mask, merge_gap)

    regions: list[Region] = []
    if method in ("components",):
        n, _, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
        for i in range(1, n):
            x, y, ww, hh, area = (int(v) for v in stats[i])
            if area >= min_area:
                regions.append(Region(x, y, ww, hh, method="components", score=round(area / (ww * hh), 3)))
    else:
        contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            area = cv2.contourArea(c)
            x, y, ww, hh = cv2.boundingRect(c)
            if area >= min_area or (ww * hh >= min_area * 2 and area >= min_area / 3):
                regions.append(
                    Region(
                        x,
                        y,
                        ww,
                        hh,
                        method=method if method != "auto" else used,
                        score=round(float(area) / max(1, ww * hh), 3),
                    )
                )

    regions = merge_overlapping(regions, gap=0)
    # Drop regions that cover essentially the whole sheet when others exist (frame/background).
    if len(regions) > 1:
        regions = [r for r in regions if r.area < total * 0.9]
    regions = reading_order(regions)[:max_regions]
    return regions, {
        "strategy": used,
        "min_area": min_area,
        "merge_gap": merge_gap,
        "foreground_ratio": round(float(mask.mean()), 4),
    }


# ------------------------------------------------------------ manual tools
def split_region(
    im: Image.Image, region: Region, axis: str = "auto", at: int | None = None, sensitivity: int = 60
) -> list[Region]:
    """Split one region. ``axis`` is "x" (vertical cut), "y" (horizontal cut) or "auto"."""
    w, h = im.size
    region = region.clamp(w, h)
    if axis == "auto":
        crop = im.crop((region.x, region.y, region.x2, region.y2))
        sub, _ = detect_regions(crop, "auto", sensitivity=sensitivity, merge_gap=max(1, int(min(crop.size) * 0.004)))
        if len(sub) >= 2:
            return [Region(region.x + s.x, region.y + s.y, s.w, s.h, region.label, "split") for s in sub]
        # Fall back to cutting along the emptiest column/row near the middle.
        mask, _ = foreground_mask(crop, sensitivity)
        axis = "x" if region.w >= region.h else "y"
        prof = mask.sum(axis=0 if axis == "x" else 1).astype(float)
        n = len(prof)
        lo, hi = int(n * 0.2), max(int(n * 0.8), int(n * 0.2) + 1)
        at = lo + int(np.argmin(prof[lo:hi]))
    else:
        if axis not in ("x", "y"):
            raise ValueError("axis must be x, y or auto")
        span = region.w if axis == "x" else region.h
        at = span // 2 if at is None else int(at)
        if not 0 < at < span:
            raise ValueError("split position must be inside the region")
    if axis == "x":
        return [
            Region(region.x, region.y, at, region.h, region.label, "split"),
            Region(region.x + at, region.y, region.w - at, region.h, region.label, "split"),
        ]
    return [
        Region(region.x, region.y, region.w, at, region.label, "split"),
        Region(region.x, region.y + at, region.w, region.h - at, region.label, "split"),
    ]


def extract_region(im: Image.Image, region: Region, padding: int = 0, isolate: bool = True) -> Image.Image:
    """Crop a region with uniform padding. Padding outside the sheet is transparent.

    With ``isolate`` and a transparent source, pixels belonging to neighbouring
    illustrations that fall inside the padding are made transparent.
    """
    src = im.convert("RGBA")
    w, h = src.size
    r = region.clamp(w, h)
    padding = max(0, int(padding))
    out = Image.new("RGBA", (r.w + 2 * padding, r.h + 2 * padding), (0, 0, 0, 0))
    x0, y0 = r.x - padding, r.y - padding
    box = (max(0, x0), max(0, y0), min(w, r.x2 + padding), min(h, r.y2 + padding))
    piece = src.crop(box)
    if isolate and im.mode == "RGBA":
        a = np.array(piece.getchannel("A"))
        keep = np.zeros_like(a, dtype=bool)
        kx0, ky0 = r.x - box[0], r.y - box[1]
        keep[ky0 : ky0 + r.h, kx0 : kx0 + r.w] = True
        a[~keep] = 0
        piece.putalpha(Image.fromarray(a))
    out.paste(piece, (box[0] - x0, box[1] - y0))
    return out


def trim_transparent(im: Image.Image, margin: int = 0, threshold: int = 8) -> Image.Image:
    rgba = im.convert("RGBA")
    a = np.asarray(rgba.getchannel("A"))
    ys, xs = np.nonzero(a > threshold)
    if len(xs) == 0:
        return rgba
    x0, x1 = max(0, xs.min() - margin), min(rgba.width, xs.max() + 1 + margin)
    y0, y1 = max(0, ys.min() - margin), min(rgba.height, ys.max() + 1 + margin)
    return rgba.crop((int(x0), int(y0), int(x1), int(y1)))


def render_overlay(im: Image.Image, regions: list[Region], max_side: int = 1400) -> Image.Image:
    """Bounding-box preview image (used for reports; the UI draws boxes itself)."""
    base = im.convert("RGB")
    scale = min(1.0, max_side / max(base.size))
    if scale < 1:
        base = base.resize((int(base.width * scale), int(base.height * scale)), Image.Resampling.LANCZOS)
    arr = np.array(base)
    for i, r in enumerate(regions):
        p1 = (int(r.x * scale), int(r.y * scale))
        p2 = (int(r.x2 * scale), int(r.y2 * scale))
        cv2.rectangle(arr, p1, p2, (201, 162, 39), 2)
        cv2.putText(arr, str(i + 1), (p1[0] + 4, p1[1] + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (90, 30, 120), 2)
    return Image.fromarray(arr)
