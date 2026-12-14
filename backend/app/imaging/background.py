"""Background removal, edge refinement and manual mask brushes."""

from __future__ import annotations

import logging
import threading

import cv2
import numpy as np
from PIL import Image

from ..config import get_settings
from .separation import estimate_background

log = logging.getLogger("clipforge.background")

METHODS = ("auto", "solid", "ai", "keep")

_session_lock = threading.Lock()
_sessions: dict[str, object] = {}


class BackgroundRemovalUnavailable(RuntimeError):
    pass


def _rembg_session(model: str):
    with _session_lock:
        if model not in _sessions:
            try:
                from rembg import new_session  # heavy import, done lazily
            except Exception as e:  # noqa: BLE001
                raise BackgroundRemovalUnavailable(f"rembg is not installed: {e}") from e
            log.info("loading rembg model %s (first use downloads it)", model)
            _sessions[model] = new_session(model)
        return _sessions[model]


def ai_available() -> bool:
    s = get_settings()
    if not s.rembg_enabled:
        return False
    try:
        import rembg  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def remove_ai(im: Image.Image, model: str | None = None, alpha_matting: bool = False) -> Image.Image:
    if not get_settings().rembg_enabled:
        raise BackgroundRemovalUnavailable("AI background removal is disabled by configuration")
    from rembg import remove

    session = _rembg_session(model or get_settings().rembg_model)
    kwargs = {}
    if alpha_matting:  # better hair / lace / fur edges, slower
        kwargs.update(
            alpha_matting=True,
            alpha_matting_foreground_threshold=240,
            alpha_matting_background_threshold=10,
            alpha_matting_erode_size=8,
        )
    out = remove(im.convert("RGB"), session=session, **kwargs)
    out = out.convert("RGBA")
    # Keep the original colour data; only take the predicted alpha.
    rgb = im.convert("RGBA")
    rgb.putalpha(out.getchannel("A"))
    return rgb


def remove_solid(
    im: Image.Image,
    color: tuple[int, int, int] | None = None,
    tolerance: float = 20.0,
    softness: float = 12.0,
    contiguous: bool = True,
) -> tuple[Image.Image, tuple[int, int, int]]:
    """Remove a flat background colour.

    With ``contiguous`` only background-coloured pixels connected to the image
    border are removed, so interior details of the same colour (white lace,
    ivory highlights) are preserved. Alpha ramps over ``softness`` for
    anti-aliased edges.
    """
    rgba = im.convert("RGBA")
    rgb = np.asarray(rgba.convert("RGB"))
    if color is None:
        bg, _ = estimate_background(rgb)
        color = tuple(int(v) for v in bg)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    c = cv2.cvtColor(np.uint8([[color]]), cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]
    dist = np.linalg.norm(lab - c, axis=2)

    soft_edge = tolerance + max(0.0, softness)
    candidate = (dist <= soft_edge).astype(np.uint8)
    if contiguous:
        n, labels = cv2.connectedComponents(candidate, connectivity=4)
        border_labels = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])))
        border_labels.discard(0)
        region = np.isin(labels, list(border_labels)) if border_labels else np.zeros_like(candidate, bool)
    else:
        region = candidate.astype(bool)

    alpha = np.full(dist.shape, 255.0, dtype=np.float32)
    ramp = np.clip((dist - tolerance) / max(softness, 1e-3), 0, 1) * 255.0
    alpha[region] = ramp[region]
    old_a = np.asarray(rgba.getchannel("A"), dtype=np.float32)
    alpha = np.minimum(alpha, old_a)
    rgba.putalpha(Image.fromarray(alpha.astype(np.uint8)))
    return rgba, color  # type: ignore[return-value]


def choose_method(im: Image.Image) -> str:
    if im.mode == "RGBA" and (np.asarray(im.getchannel("A")) < 250).mean() > 0.02:
        return "keep"
    _, spread = estimate_background(np.asarray(im.convert("RGB")))
    if spread <= 10:
        return "solid"
    return "ai" if ai_available() else "solid"


# ------------------------------------------------------------- refinements
def refine_edges(
    im: Image.Image,
    shift: int = 0,
    feather: float = 0.0,
    spill: float = 0.0,
    spill_color: tuple[int, int, int] | None = None,
    min_island: int = 0,
    smooth: int = 0,
) -> Image.Image:
    """Post-process an RGBA cut-out.

    * ``shift``: negative erodes (choke) the matte, positive dilates it (px).
    * ``feather``: Gaussian blur radius applied to the alpha edge.
    * ``spill``: 0..1, removes background colour contamination from semi-transparent
      edge pixels (colour decontamination).
    * ``min_island``: remove isolated opaque specks smaller than this many pixels.
    * ``smooth``: median filter size for jagged alpha edges.
    """
    rgba = im.convert("RGBA")
    arr = np.array(rgba).astype(np.float32)
    a = arr[..., 3].copy()

    if min_island > 0:
        n, labels, stats, _ = cv2.connectedComponentsWithStats((a > 16).astype(np.uint8), connectivity=8)
        for i in range(1, n):
            if stats[i, cv2.CC_STAT_AREA] < min_island:
                a[labels == i] = 0
    if shift:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (abs(shift) * 2 + 1, abs(shift) * 2 + 1))
        a = (cv2.erode(a, k) if shift < 0 else cv2.dilate(a, k)).astype(np.float32)
    if smooth and smooth >= 3:
        s = smooth if smooth % 2 else smooth + 1
        a = cv2.medianBlur(a.astype(np.uint8), min(s, 15)).astype(np.float32)
    if feather and feather > 0:
        blurred = cv2.GaussianBlur(a, (0, 0), sigmaX=float(feather))
        # feather only the edges: never make fully interior pixels transparent
        interior = cv2.erode((a > 250).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=max(1, int(feather * 2)))
        a = np.where(interior > 0, a, np.minimum(a, blurred) if shift <= 0 else blurred)

    if spill and spill > 0:
        if spill_color is None:
            spill_color = (255, 255, 255)
        bg = np.array(spill_color, dtype=np.float32)
        alpha01 = np.clip(a / 255.0, 0, 1)[..., None]
        edge = (alpha01 > 0.02) & (alpha01 < 0.98)
        safe = np.maximum(alpha01, 0.05)
        decont = (arr[..., :3] - (1 - alpha01) * bg) / safe
        decont = np.clip(decont, 0, 255)
        mixed = arr[..., :3] * (1 - spill) + decont * spill
        arr[..., :3] = np.where(edge, mixed, arr[..., :3])

    arr[..., 3] = np.clip(a, 0, 255)
    # zero colour under fully transparent pixels (smaller files, no halo on resample)
    arr[arr[..., 3] == 0, :3] = 0
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def apply_brush_strokes(result: Image.Image, original: Image.Image, strokes: list[dict]) -> Image.Image:
    """Manual erase/restore brushes.

    Each stroke: ``{"mode": "erase"|"restore", "radius": px, "points": [[x, y], ...],
    "hardness": 0..1}`` in result-image pixel coordinates. Restore brings back the
    original pixels (colour and alpha) from ``original``.
    """
    res = np.array(result.convert("RGBA"))
    orig = np.array(original.convert("RGBA").resize(result.size))
    h, w = res.shape[:2]
    for st in strokes[:500]:
        mode = st.get("mode")
        if mode not in ("erase", "restore"):
            raise ValueError("stroke mode must be erase or restore")
        radius = int(np.clip(st.get("radius", 10), 1, 500))
        hardness = float(np.clip(st.get("hardness", 0.8), 0, 1))
        pts = st.get("points") or []
        mask = np.zeros((h, w), np.uint8)
        poly = [(int(np.clip(p[0], 0, w - 1)), int(np.clip(p[1], 0, h - 1))) for p in pts[:5000]]
        if not poly:
            continue
        if len(poly) == 1:
            cv2.circle(mask, poly[0], radius, 255, -1)
        else:
            cv2.polylines(mask, [np.array(poly, np.int32)], False, 255, thickness=radius * 2)
            for p in (poly[0], poly[-1]):
                cv2.circle(mask, p, radius, 255, -1)
        m = mask.astype(np.float32) / 255.0
        if hardness < 1:
            sigma = max(0.5, radius * (1 - hardness) * 0.5)
            m = np.clip(cv2.GaussianBlur(m, (0, 0), sigma), 0, 1)
        m = m[..., None]
        if mode == "erase":
            res[..., 3:4] = (res[..., 3:4] * (1 - m)).astype(np.uint8)
        else:
            res = (res * (1 - m) + orig * m).astype(np.uint8)
    return Image.fromarray(res, "RGBA")


def remove_background(im: Image.Image, method: str = "auto", **opts) -> tuple[Image.Image, dict]:
    if method not in METHODS:
        raise ValueError(f"Unknown method {method!r}")
    used = choose_method(im) if method == "auto" else method
    info: dict = {"method": used}
    if used == "keep":
        out = im.convert("RGBA")
    elif used == "solid":
        color = opts.get("color")
        out, c = remove_solid(
            im,
            tuple(color) if color else None,
            float(opts.get("tolerance", 20)),
            float(opts.get("softness", 12)),
            bool(opts.get("contiguous", True)),
        )
        info["background_color"] = list(c)
        opts.setdefault("spill_color", c)
    else:
        out = remove_ai(im, opts.get("model"), bool(opts.get("alpha_matting", False)))
        info["model"] = opts.get("model") or get_settings().rembg_model
        if opts.get("spill_color") is None:
            bg, _ = estimate_background(np.asarray(im.convert("RGB")))
            opts["spill_color"] = tuple(int(v) for v in bg)
    refine = {k: opts.get(k) for k in ("shift", "feather", "spill", "min_island", "smooth") if opts.get(k)}
    if refine:
        out = refine_edges(out, spill_color=opts.get("spill_color"), **refine)
        info["refine"] = refine
    return out, info
