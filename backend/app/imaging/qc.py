"""Automated quality checks.

Each check returns ``{"id", "label", "status": pass|warn|fail, "detail", "heuristic"}``.
``heuristic=True`` means the check is a statistical estimate that can be wrong
in either direction and must be confirmed by a human; ``False`` means it is a
deterministic fact (e.g. the file cannot be decoded).
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from .io import ImageValidationError, hamming, open_validated

TRANSPARENT_KINDS = {"cutout", "enhanced", "sticker", "illustration"}


def _c(cid: str, label: str, status: str, detail: str, heuristic: bool) -> dict:
    return {"id": cid, "label": label, "status": status, "detail": detail, "heuristic": heuristic}


def check_image(
    data: bytes | None,
    kind: str,
    min_side: int = 1000,
    max_padding_ratio: float = 0.35,
    expected_size: tuple[int, int] | None = None,
    phash: str = "",
    other_hashes: dict[int, str] | None = None,
    distance: int = 4,
) -> list[dict]:
    checks: list[dict] = []
    if data is None:
        return [_c("missing_file", "File present", "fail", "Stored file is missing", False)]
    try:
        im = open_validated(data)
    except ImageValidationError as e:
        return [_c("corrupted", "File decodes", "fail", str(e), False)]
    checks.append(_c("corrupted", "File decodes", "pass", f"{im.format} {im.width}x{im.height}", False))

    w, h = im.size
    if min(w, h) < min_side:
        checks.append(
            _c("low_resolution", "Resolution", "warn", f"Shortest side {min(w, h)}px is below {min_side}px", False)
        )
    else:
        checks.append(_c("low_resolution", "Resolution", "pass", f"{w}x{h}", False))

    if expected_size:
        ok = (w, h) == tuple(expected_size)
        checks.append(
            _c(
                "dimensions",
                "Expected dimensions",
                "pass" if ok else "warn",
                f"{w}x{h} (expected {expected_size[0]}x{expected_size[1]})",
                False,
            )
        )

    wants_alpha = kind in TRANSPARENT_KINDS - {"illustration"}
    rgba = im.convert("RGBA")
    a = np.asarray(rgba.getchannel("A"))
    has_transparency = bool((a < 250).any())
    if wants_alpha:
        checks.append(
            _c(
                "transparency",
                "Has transparency",
                "pass" if has_transparency else "fail",
                "Alpha channel present" if has_transparency else "Image is fully opaque",
                False,
            )
        )
    if has_transparency:
        b = max(1, min(w, h) // 100)
        ring = np.concatenate([a[:b].ravel(), a[-b:].ravel(), a[:, :b].ravel(), a[:, -b:].ravel()])
        opaque_border = float((ring > 200).mean())
        if opaque_border > 0.5:
            checks.append(
                _c(
                    "background",
                    "No leftover background",
                    "warn",
                    f"{opaque_border:.0%} of the border is opaque — background may remain",
                    True,
                )
            )
        elif opaque_border > 0.02:
            checks.append(
                _c(
                    "cropped",
                    "Not cropped at edges",
                    "warn",
                    f"Opaque pixels touch {opaque_border:.0%} of the border — illustration may be cut off",
                    True,
                )
            )
        else:
            checks.append(_c("background", "No leftover background", "pass", "Border is transparent", True))
            checks.append(_c("cropped", "Not cropped at edges", "pass", "Subject does not touch the edges", True))
        ys, xs = np.nonzero(a > 8)
        if len(xs):
            bw = (xs.max() - xs.min() + 1) / w
            bh = (ys.max() - ys.min() + 1) / h
            pad_ratio = 1 - max(bw, bh)
            st = "warn" if pad_ratio > max_padding_ratio else "pass"
            checks.append(
                _c("padding", "Transparent padding", st, f"Subject fills {bw:.0%} × {bh:.0%} of the canvas", True)
            )
        else:
            checks.append(_c("empty", "Has visible content", "fail", "Image is fully transparent", False))
    elif kind in ("cutout", "enhanced", "sticker"):
        checks.append(_c("background", "No leftover background", "fail", "No transparent background", True))

    if phash and other_hashes:
        dups = [aid for aid, hsh in other_hashes.items() if hsh and hamming(phash, hsh) <= distance]
        checks.append(
            _c(
                "duplicate",
                "Not a duplicate",
                "warn" if dups else "pass",
                f"Visually similar to asset(s) {dups}" if dups else "No near-duplicates",
                True,
            )
        )
    return checks


def summarize(checks: list[dict]) -> str:
    if any(c["status"] == "fail" for c in checks):
        return "failed"
    if any(c["status"] == "warn" for c in checks):
        return "needs_review"
    return "completed"


def quick_image_from(data: bytes) -> Image.Image:
    return open_validated(data)
