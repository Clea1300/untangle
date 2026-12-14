"""Digital product ZIP packaging with manifest, README, license and validation."""

from __future__ import annotations

import hashlib
import io
import json
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .io import ImageValidationError, open_validated

MAX_PACKAGE_BYTES = 4 * 1024**3


def slugify(text: str, max_len: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:max_len].strip("-") or "item"


def asset_filename(prefix: str, seq: int, name: str, ext: str) -> str:
    """e.g. gilded-christmas-001-rocking-horse.png"""
    return f"{slugify(prefix)}-{seq:03d}-{slugify(name or 'illustration')}.{ext.lower().lstrip('.')}"


def safe_arcname(folder: str, filename: str) -> str:
    folder = slugify(folder, 40) if folder else ""
    base, _, ext = filename.rpartition(".")
    clean = f"{slugify(base, 100)}.{re.sub(r'[^a-z0-9]', '', ext.lower())[:5]}"
    return f"{folder}/{clean}" if folder else clean


@dataclass
class PackageFile:
    folder: str
    filename: str
    data: bytes
    kind: str
    expect_image: bool = True
    watermarked: bool = False


@dataclass
class PackageResult:
    data: bytes
    manifest: dict
    problems: list[str] = field(default_factory=list)


DEFAULT_LICENSE = """COMMERCIAL USE LICENSE — {product}
Seller: {seller}
Effective: {date}

THIS IS AN EDITABLE TEMPLATE. Review and adapt it before selling. It is not legal advice.

1. Grant. On purchase, you (the buyer) receive a non-exclusive, non-transferable
   license to use the included files in personal and commercial projects, including
   products for sale (e.g. printed goods, cards, invitations, digital designs), to the
   extent the seller holds such rights.

2. Restrictions. You may not resell, share, sublicense or redistribute the files
   themselves, alone or in a bundle, as clipart, digital downloads, templates, print-
   on-demand design files intended for others, or in any form where the files can be
   extracted. You may not use the files in trademarks or logos.

3. AI-generated content. The artwork in this product was created with the assistance
   of generative AI tools and then curated and edited. Copyright protection for AI-
   generated material may be limited or unavailable in some jurisdictions, and similar
   images may exist elsewhere. No exclusive rights are granted or implied. The seller
   grants only those rights the seller actually holds.

4. No warranty. Files are provided "as is". The seller's total liability is limited to
   the purchase price.

5. Contact: {contact}
"""

DEFAULT_README = """{product}
{rule}

Thank you for your purchase!

WHAT'S INCLUDED
{contents}

FILE DETAILS
- Illustrations are PNG files with transparent backgrounds{dims_note}.
- Files are saved with 300 DPI metadata. {upscale_note}
- See manifest.json for the complete list of files, dimensions and formats.

HOW TO USE
- Unzip the package before use.
- PNG transparency is supported by Canva, Cricut Design Space, Silhouette Studio,
  Photoshop, Affinity, Procreate and most modern design tools.

LICENSE
Please read LICENSE.txt before using these files commercially.

AI DISCLOSURE
This artwork was created with the assistance of generative AI and refined by hand.
"""


def build_package(
    files: list[PackageFile],
    product_name: str,
    seller: str,
    license_text: str | None,
    readme_text: str | None,
    extra_manifest: dict | None = None,
) -> PackageResult:
    problems: list[str] = []
    manifest_files: list[dict] = []
    buf = io.BytesIO()
    total = 0
    seen: set[str] = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
        for f in files:
            if f.watermarked:
                problems.append(f"Refused watermarked file in package: {f.filename}")
                continue
            arc = safe_arcname(f.folder, f.filename)
            if arc in seen:
                stem, _, ext = arc.rpartition(".")
                i = 2
                while f"{stem}-{i}.{ext}" in seen:
                    i += 1
                arc = f"{stem}-{i}.{ext}"
            seen.add(arc)
            entry = {"path": arc, "kind": f.kind, "bytes": len(f.data), "sha256": hashlib.sha256(f.data).hexdigest()}
            if f.expect_image:
                try:
                    im = open_validated(f.data)
                    entry.update(
                        width=im.width,
                        height=im.height,
                        format=im.format,
                        mode=im.mode,
                        dpi=int(round(im.info["dpi"][0])) if im.info.get("dpi") else None,
                    )
                except ImageValidationError as e:
                    problems.append(f"Damaged file {arc}: {e}")
                    continue
            total += len(f.data)
            if total > MAX_PACKAGE_BYTES:
                raise ValueError("Package exceeds maximum size")
            # Store already-compressed images without recompressing (faster, same size).
            ctype = (
                zipfile.ZIP_STORED if arc.endswith((".png", ".jpg", ".jpeg", ".webp", ".pdf")) else zipfile.ZIP_DEFLATED
            )
            zi = zipfile.ZipInfo(arc, date_time=datetime.now(UTC).timetuple()[:6])
            zi.compress_type = ctype
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, f.data)
            manifest_files.append(entry)

        date = datetime.now(UTC).date().isoformat()
        lic = (license_text or DEFAULT_LICENSE).format_map(
            _SafeDict(product=product_name, seller=seller, date=date, contact="See the shop page")
        )
        zf.writestr("LICENSE.txt", lic)
        manifest = {
            "product": product_name,
            "seller": seller,
            "generated_at": datetime.now(UTC).isoformat(),
            "generator": "Nexora ClipForge",
            "file_count": len(manifest_files),
            "files": manifest_files,
            **(extra_manifest or {}),
        }
        kinds: dict[str, int] = {}
        for e in manifest_files:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        contents = "\n".join(f"- {n} {k.replace('_', ' ')} file(s)" for k, n in kinds.items()) or "- (none)"
        dims = sorted(
            {
                f"{e['width']}x{e['height']}"
                for e in manifest_files
                if e.get("kind") == "illustration" and e.get("width")
            }
        )
        dims_note = f" ({', '.join(dims[:4])}{'…' if len(dims) > 4 else ''} px)" if dims else ""
        upscaled = (extra_manifest or {}).get("upscaled_count", 0)
        up_note = (
            f"{upscaled} file(s) were enlarged by interpolation; see manifest for native sizes."
            if upscaled
            else "No files were upscaled beyond their native resolution."
        )
        readme = (readme_text or DEFAULT_README).format_map(
            _SafeDict(
                product=product_name,
                rule="=" * len(product_name),
                contents=contents,
                dims_note=dims_note,
                upscale_note=up_note,
            )
        )
        zf.writestr("README.txt", readme)
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    data = buf.getvalue()
    problems.extend(validate_package(data, manifest))
    return PackageResult(data=data, manifest=manifest, problems=problems)


class _SafeDict(dict):
    def __missing__(self, key):  # leave unknown {placeholders} intact in user templates
        return "{" + key + "}"


def validate_package(data: bytes, manifest: dict) -> list[str]:
    """Re-open the archive and verify every listed file exists, is intact and decodes."""
    problems: list[str] = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return ["Archive is not a valid ZIP file"]
    with zf:
        bad = zf.testzip()
        if bad:
            problems.append(f"CRC check failed for {bad}")
        names = set(zf.namelist())
        for n in names:
            if n.startswith("/") or ".." in n.split("/") or "\\" in n:
                problems.append(f"Unsafe path in archive: {n}")
        for req in ("README.txt", "LICENSE.txt", "manifest.json"):
            if req not in names:
                problems.append(f"Missing {req}")
        for e in manifest.get("files", []):
            if e["path"] not in names:
                problems.append(f"Missing export file: {e['path']}")
                continue
            blob = zf.read(e["path"])
            if hashlib.sha256(blob).hexdigest() != e["sha256"]:
                problems.append(f"Checksum mismatch: {e['path']}")
            if "width" in e:
                try:
                    im = open_validated(blob)
                    if (im.width, im.height) != (e["width"], e["height"]):
                        problems.append(f"Dimension mismatch: {e['path']}")
                except ImageValidationError as ex:
                    problems.append(f"Damaged file {e['path']}: {ex}")
    return problems
