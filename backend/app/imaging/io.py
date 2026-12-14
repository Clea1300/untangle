"""Safe image decoding, inspection and encoding helpers."""

from __future__ import annotations

import hashlib
import io
import warnings
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

from ..config import get_settings

ALLOWED_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


class ImageValidationError(ValueError):
    pass


def configure_pillow() -> None:
    Image.MAX_IMAGE_PIXELS = get_settings().max_image_pixels
    warnings.simplefilter("error", Image.DecompressionBombWarning)


@dataclass
class ImageInfo:
    format: str
    mime: str
    width: int
    height: int
    has_alpha: bool
    transparent_ratio: float
    dpi: int | None
    sha256: str
    phash: str
    size_bytes: int


def open_validated(data: bytes) -> Image.Image:
    """Decode bytes into a fully loaded image, rejecting unsupported or hostile files."""
    configure_pillow()
    if not data:
        raise ImageValidationError("Empty file")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            if fmt not in ALLOWED_FORMATS:
                raise ImageValidationError(f"Unsupported image format: {fmt}")
            w, h = probe.size
            if w * h > get_settings().max_image_pixels:
                raise ImageValidationError(f"Image too large ({w}x{h} pixels)")
            probe.verify()
        im = Image.open(io.BytesIO(data))
        im.load()
    except ImageValidationError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
        raise ImageValidationError("Image exceeds decompression limits") from e
    except Exception as e:  # noqa: BLE001 - Pillow raises many types for corrupt input
        raise ImageValidationError(f"Corrupted or unreadable image: {e.__class__.__name__}") from e
    im.format_hint = fmt  # type: ignore[attr-defined]
    return im


def normalize(im: Image.Image) -> Image.Image:
    """Apply EXIF orientation and convert to RGB or RGBA."""
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:  # noqa: BLE001, S110 - malformed EXIF must not block an otherwise valid image
        pass
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        return im.convert("RGBA")
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def alpha_stats(im: Image.Image) -> tuple[bool, float]:
    if im.mode != "RGBA":
        return False, 0.0
    a = np.asarray(im.getchannel("A"))
    ratio = float((a < 250).mean())
    return ratio > 0.0, ratio


def dhash(im: Image.Image, size: int = 8) -> str:
    """Perceptual difference hash (64-bit, hex). Robust to resizing and recompression."""
    g = im.convert("L")
    if im.mode == "RGBA":  # composite on white so transparency does not dominate
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        g = Image.alpha_composite(bg, im).convert("L")
    g = g.resize((size + 1, size), Image.Resampling.LANCZOS)
    a = np.asarray(g, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return f"{val:016x}"


def hamming(a: str, b: str) -> int:
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def inspect(data: bytes, im: Image.Image | None = None) -> ImageInfo:
    im = im or open_validated(data)
    fmt = getattr(im, "format_hint", None) or im.format or "PNG"
    dpi = im.info.get("dpi")
    dpi_val = int(round(dpi[0])) if dpi and dpi[0] else None
    norm = normalize(im)
    has_alpha, ratio = alpha_stats(norm)
    return ImageInfo(
        format=fmt,
        mime=ALLOWED_FORMATS.get(fmt, "application/octet-stream"),
        width=norm.width,
        height=norm.height,
        has_alpha=has_alpha,
        transparent_ratio=round(ratio, 4),
        dpi=dpi_val,
        sha256=hashlib.sha256(data).hexdigest(),
        phash=dhash(norm),
        size_bytes=len(data),
    )


def encode(im: Image.Image, fmt: str = "PNG", dpi: int | None = 300, quality: int = 95) -> bytes:
    buf = io.BytesIO()
    kwargs: dict = {}
    if dpi:
        kwargs["dpi"] = (dpi, dpi)
    fmt = fmt.upper()
    if fmt == "JPEG":
        if im.mode == "RGBA":
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        kwargs.update(quality=quality, optimize=True, subsampling=0)
    elif fmt == "PNG":
        kwargs["optimize"] = False
        kwargs["compress_level"] = 6
    elif fmt == "WEBP":
        kwargs["quality"] = quality
    im.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


def to_rgba(im: Image.Image) -> Image.Image:
    return im if im.mode == "RGBA" else im.convert("RGBA")


def thumbnail_bytes(im: Image.Image, max_side: int = 512) -> bytes:
    t = to_rgba(im).copy()
    t.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    t.save(buf, format="WEBP", quality=82)
    return buf.getvalue()


def ensure_output_size(width: int, height: int) -> None:
    limit = get_settings().max_output_pixels
    if width <= 0 or height <= 0:
        raise ImageValidationError("Dimensions must be positive")
    if width * height > limit:
        raise ImageValidationError(
            f"Requested canvas {width}x{height} exceeds the configured limit of {limit:,} pixels"
        )
