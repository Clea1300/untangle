"""Image enhancement: resizing, tonal adjustment, sharpening, denoise, canvas padding
and an optional, modular upscaling provider.

Important: resizing to a larger size is *interpolation*. It does not create new
original detail. Every output records its native (pre-upscale) resolution and
the method used so the UI and manifests can report it honestly.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from ..config import get_settings
from .io import ensure_output_size

PRESETS = {"1024": 1024, "2048": 2048, "3000": 3000, "4096": 4096}


@dataclass
class EnhanceOptions:
    target_width: int | None = None
    target_height: int | None = None
    preset: str | None = None  # "1024" | "2048" | "3000" | "4096" | "custom"
    fit: str = "contain"  # contain (preserve aspect, pad) | width | height | exact
    padding: int = 0  # transparent padding (px) inside the target canvas
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    sharpen: float = 0.0  # 0..3 unsharp-mask amount
    denoise: float = 0.0  # 0..20 strength
    allow_upscale: bool = True
    upscale_provider: str | None = None
    trim: bool = False


class UpscaleProvider:
    name = "base"
    interpolated = True

    def upscale(self, im: Image.Image, width: int, height: int) -> Image.Image:
        raise NotImplementedError


class LanczosProvider(UpscaleProvider):
    """Classical Lanczos interpolation. CPU-cheap, honest: adds no new detail."""

    name = "lanczos"

    def upscale(self, im: Image.Image, width: int, height: int) -> Image.Image:
        if im.mode == "RGBA":
            # resize premultiplied to avoid dark/white fringes on transparent edges
            arr = np.asarray(im).astype(np.float32) / 255.0
            pm = arr.copy()
            pm[..., :3] *= pm[..., 3:4]
            out = cv2.resize(pm, (width, height), interpolation=cv2.INTER_LANCZOS4)
            out = np.clip(out, 0, 1)
            a = out[..., 3:4]
            out[..., :3] = np.where(a > 1e-4, out[..., :3] / np.maximum(a, 1e-4), 0)
            return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGBA")
        return im.resize((width, height), Image.Resampling.LANCZOS)


class OnnxSuperResolutionProvider(UpscaleProvider):
    """Optional AI upscaler: any 4x ESRGAN-style ONNX model (e.g. Real-ESRGAN x4plus).

    The model is NOT bundled; set CLIPFORGE_UPSCALE_ONNX_MODEL_PATH to enable.
    Runs on CPU via ONNX Runtime (slow on large images); GPU is optional.
    The output is still a model's *estimate* of detail, not recovered original detail.
    """

    name = "onnx"
    interpolated = False

    def __init__(self, path: str):
        import onnxruntime as ort

        self.sess = ort.InferenceSession(path, providers=ort.get_available_providers())
        self.inp = self.sess.get_inputs()[0].name

    def upscale(self, im: Image.Image, width: int, height: int) -> Image.Image:
        alpha = im.getchannel("A") if im.mode == "RGBA" else None
        x = np.asarray(im.convert("RGB")).astype(np.float32).transpose(2, 0, 1)[None] / 255.0
        y = self.sess.run(None, {self.inp: x})[0][0]
        out = Image.fromarray((np.clip(y.transpose(1, 2, 0), 0, 1) * 255).astype(np.uint8))
        out = out.resize((width, height), Image.Resampling.LANCZOS)
        if alpha is not None:
            out = out.convert("RGBA")
            out.putalpha(alpha.resize((width, height), Image.Resampling.LANCZOS))
        return out


def get_provider(name: str | None = None) -> UpscaleProvider:
    s = get_settings()
    name = name or s.upscale_provider
    if name == "onnx":
        if not s.upscale_onnx_model_path:
            raise ValueError("ONNX upscaler selected but CLIPFORGE_UPSCALE_ONNX_MODEL_PATH is not set")
        return OnnxSuperResolutionProvider(s.upscale_onnx_model_path)
    return LanczosProvider()


def adjust(im: Image.Image, o: EnhanceOptions) -> Image.Image:
    alpha = im.getchannel("A") if im.mode == "RGBA" else None
    rgb = im.convert("RGB")
    if o.denoise and o.denoise > 0:
        h = float(np.clip(o.denoise, 0, 20))
        arr = cv2.fastNlMeansDenoisingColored(np.asarray(rgb), None, h, h, 7, 21)
        rgb = Image.fromarray(arr)
    if o.brightness != 1.0:
        rgb = ImageEnhance.Brightness(rgb).enhance(o.brightness)
    if o.contrast != 1.0:
        rgb = ImageEnhance.Contrast(rgb).enhance(o.contrast)
    if o.saturation != 1.0:
        rgb = ImageEnhance.Color(rgb).enhance(o.saturation)
    if o.sharpen and o.sharpen > 0:
        rgb = rgb.filter(ImageFilter.UnsharpMask(radius=2, percent=int(o.sharpen * 100), threshold=2))
    if alpha is not None:
        rgb = rgb.convert("RGBA")
        rgb.putalpha(alpha)
    return rgb


def _target(o: EnhanceOptions) -> tuple[int | None, int | None]:
    if o.preset and o.preset in PRESETS:
        side = PRESETS[o.preset]
        return side, side
    return o.target_width, o.target_height


def enhance(im: Image.Image, o: EnhanceOptions) -> tuple[Image.Image, dict]:
    from .separation import trim_transparent

    src = im.convert("RGBA")
    if o.trim and src.mode == "RGBA":
        src = trim_transparent(src)
    native_w, native_h = src.size
    out = adjust(src, o)
    tw, th = _target(o)
    info: dict = {"native_width": native_w, "native_height": native_h, "upscaled": False, "method": "none"}
    if tw or th:
        tw = tw or int(round(native_w * (th / native_h)))
        th = th or int(round(native_h * (tw / native_w)))
        ensure_output_size(tw, th)
        pad = max(0, int(o.padding))
        inner_w, inner_h = max(1, tw - 2 * pad), max(1, th - 2 * pad)
        if o.fit == "exact":
            new_w, new_h = inner_w, inner_h
        elif o.fit == "width":
            new_w, new_h = inner_w, max(1, round(native_h * inner_w / native_w))
        elif o.fit == "height":
            new_w, new_h = max(1, round(native_w * inner_h / native_h)), inner_h
        else:
            scale = min(inner_w / native_w, inner_h / native_h)
            new_w, new_h = max(1, round(native_w * scale)), max(1, round(native_h * scale))
        if new_w > native_w or new_h > native_h:
            if not o.allow_upscale:
                scale = min(1.0, native_w / new_w, native_h / new_h)
                new_w, new_h = max(1, int(new_w * scale)), max(1, int(new_h * scale))
            else:
                provider = get_provider(o.upscale_provider)
                out = provider.upscale(out, new_w, new_h)
                info.update(
                    upscaled=True,
                    method=provider.name,
                    interpolated=provider.interpolated,
                    scale=round(new_w / native_w, 3),
                )
        if not info["upscaled"] and (new_w, new_h) != out.size:
            out = out.resize((new_w, new_h), Image.Resampling.LANCZOS)
            info["method"] = "downscale" if new_w < native_w else "none"
        if o.fit == "contain":
            cw, ch = tw, th  # always deliver the exact canvas that was asked for
        elif pad:
            cw, ch = new_w + 2 * pad, new_h + 2 * pad
        else:
            cw, ch = 0, 0
        if cw:
            rgba = out.convert("RGBA")
            canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            canvas.paste(rgba, ((cw - new_w) // 2, (ch - new_h) // 2), rgba)
            out = canvas
    elif o.padding:
        pad = int(o.padding)
        ensure_output_size(native_w + 2 * pad, native_h + 2 * pad)
        canvas = Image.new("RGBA", (native_w + 2 * pad, native_h + 2 * pad), (0, 0, 0, 0))
        rgba = out.convert("RGBA")
        canvas.paste(rgba, (pad, pad), rgba)
        out = canvas
    info["width"], info["height"] = out.size
    return out, info
