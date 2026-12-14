"""Marketplace listing draft generator.

Drafts are produced from deterministic templates using the collection's real
data (name, theme, counts, file specs). No paid API is called. All text is an
editable starting point: pricing suggestions are heuristics, not market data,
and nothing is ever published automatically.
"""

from __future__ import annotations

import csv
import io
import re

from ..models import Collection, Project

MARKETPLACES = {
    "pristify": {"label": "Pristify", "title_max": 140, "tags_max": 13, "tag_len": 20},
    "etsy": {"label": "Etsy", "title_max": 140, "tags_max": 13, "tag_len": 20},
    "gumroad": {"label": "Gumroad", "title_max": 100, "tags_max": 10, "tag_len": 30},
    "payhip": {"label": "Payhip", "title_max": 100, "tags_max": 10, "tag_len": 30},
    "shopify": {"label": "Shopify", "title_max": 70, "tags_max": 20, "tag_len": 40},
}

CATEGORY = {
    "pristify": "Digital Downloads > Clipart",
    "etsy": "Craft Supplies & Tools > Digital > Clip Art & Image Files",
    "gumroad": "Design > Graphics",
    "payhip": "Digital Downloads > Graphics",
    "shopify": "Digital Products > Clipart",
}

AI_DISCLOSURE = (
    "This artwork was created with the assistance of generative AI tools and then curated, "
    "separated, cleaned and prepared by hand. Similar AI-generated images may exist; no exclusive "
    "rights are claimed or granted."
)


def _words(*texts: str) -> list[str]:
    stop = {"the", "a", "an", "and", "of", "for", "with", "to", "in", "on", "collection", "clipart"}
    out: list[str] = []
    for t in texts:
        for w in re.findall(r"[A-Za-z][A-Za-z'-]+", t or ""):
            lw = w.lower()
            if lw not in stop and lw not in out:
                out.append(lw)
    return out


def suggest_price(count: int, extras: int) -> dict:
    """Heuristic only: a simple count-based ladder, NOT derived from market research."""
    base = 3.0 + 0.45 * max(0, count) + 1.5 * extras
    low = round(max(2.99, base * 0.8)) - 0.01
    high = round(base * 1.3) - 0.01
    return {
        "low": low,
        "suggested": round(base) - 0.01,
        "high": high,
        "currency": "USD",
        "basis": "Heuristic based on file count and extras; validate against current marketplace research.",
    }


def generate(marketplace: str, coll: Collection, project: Project | None, stats: dict) -> dict:
    if marketplace not in MARKETPLACES:
        raise ValueError(f"Unsupported marketplace {marketplace}")
    m = MARKETPLACES[marketplace]
    n = stats.get("illustrations", 0)
    season = coll.season or ""
    theme = coll.theme or ""
    pname = project.name if project else ""
    core = coll.name
    title_parts = [core, f"{n} Transparent PNG Clipart" if n else "Transparent PNG Clipart"]
    if season:
        title_parts.append(f"{season} Clip Art")
    title_parts.append("Commercial Use")
    title_parts.append("Digital Download")
    title = ""
    for part in title_parts:
        cand = f"{title} | {part}" if title else part
        if len(cand) <= m["title_max"]:
            title = cand
    extras = [k for k in ("stickers", "patterns", "papers") if stats.get(k)]
    quality = "" if stats.get("upscaled") else "high-resolution "
    included = [
        f"- {n} {quality}transparent PNG illustrations"
        if n
        else "- Transparent PNG illustrations (count to be confirmed after processing)"
    ]
    if stats.get("stickers"):
        included.append(f"- {stats['stickers']} sticker designs with outlines")
    if stats.get("sticker_sheets"):
        included.append("- Printable sticker sheets (US Letter / A4, PNG + PDF)")
    if stats.get("patterns"):
        included.append(f"- {stats['patterns']} seamless pattern tile(s)")
    if stats.get("papers"):
        included.append(f"- {stats['papers']} coordinated digital paper(s)")
    dims = stats.get("dimensions") or []
    spec_lines = [
        "File format: PNG with transparent background" + (", JPEG for papers/patterns" if extras else ""),
        "Resolution metadata: 300 DPI",
        f"Pixel dimensions: {', '.join(dims[:4])}" if dims else "Pixel dimensions: listed in the included manifest",
    ]
    if stats.get("upscaled"):
        spec_lines.append(f"{stats['upscaled']} file(s) were enlarged by interpolation beyond native resolution")
    desc = "\n".join(
        [
            f"{core}{' — part of ' + pname if pname else ''}.",
            "",
            coll.description or (f"A {theme.lower()} clipart collection." if theme else ""),
            "",
            "WHAT'S INCLUDED",
            *included,
            "",
            "FILE SPECIFICATIONS",
            *[f"- {s}" for s in spec_lines],
            "",
            "PERFECT FOR",
            "- Cards, invitations, scrapbooking, planners, stickers, sublimation and print-on-demand designs",
            "",
            "LICENSE",
            "Personal and small-business commercial use is included. Reselling or sharing the files themselves is "
            "not permitted. See the included LICENSE.txt.",
            "",
            "PLEASE NOTE",
            "This is a digital download. No physical item will be shipped. Colors may vary slightly between screens.",
            "",
            "AI DISCLOSURE",
            AI_DISCLOSURE,
        ]
    ).strip()
    words = _words(core, theme, season, pname)
    tags = []
    seeds = [
        f"{season.lower()} clipart" if season else "",
        "transparent png",
        "commercial use clipart",
        "digital clipart",
        f"{theme.lower()} clipart" if theme else "",
        "png clipart bundle",
        "sublimation design",
        "scrapbook clipart",
        "card making",
        "printable stickers" if stats.get("stickers") else "",
        "seamless pattern" if stats.get("patterns") else "",
        "digital paper" if stats.get("papers") else "",
    ]
    seeds += [f"{w} clipart" for w in words[:6]] + words
    for t in seeds:
        t = t.strip()
        if t and len(t) <= m["tag_len"] and t not in tags:
            tags.append(t)
        if len(tags) >= m["tags_max"]:
            break
    keywords = list(dict.fromkeys(words + [t for t in tags]))[:25]
    captions = [
        f"New in the shop: {core} — {n or 'a set of'} hand-curated transparent PNG illustrations. ✨",
        f"{season + ' ' if season else ''}crafting season is here. "
        f"{core} is ready for your cards, stickers and prints.",
        f"Swipe to see every piece in {core}. Commercial use included. #clipart #digitaldownload",
    ]
    fields = {
        "title": title,
        "description": desc,
        "seo_keywords": keywords,
        "tags": tags,
        "price": suggest_price(n, len(extras)),
        "category": CATEGORY[marketplace],
        "file_specifications": spec_lines,
        "ai_disclosure": AI_DISCLOSURE,
        "captions": captions,
        "limits": m,
    }
    if marketplace == "shopify":
        fields["seo_title"] = title[:70]
        fields["meta_description"] = (coll.description or desc.split("\n")[0])[:160]
    return fields


def validate(marketplace: str, fields: dict) -> list[str]:
    m = MARKETPLACES[marketplace]
    issues = []
    if len(fields.get("title", "")) > m["title_max"]:
        issues.append(f"Title exceeds {m['title_max']} characters")
    tags = fields.get("tags", [])
    if len(tags) > m["tags_max"]:
        issues.append(f"More than {m['tags_max']} tags")
    for t in tags:
        if len(t) > m["tag_len"]:
            issues.append(f"Tag '{t}' exceeds {m['tag_len']} characters")
    if not fields.get("ai_disclosure"):
        issues.append("AI-generated content disclosure is missing")
    return issues


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    cols = [
        "id",
        "collection",
        "marketplace",
        "status",
        "title",
        "price",
        "category",
        "tags",
        "seo_keywords",
        "description",
        "ai_disclosure",
    ]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for r in rows:
        f = r["fields"]
        price = f.get("price")
        w.writerow(
            {
                "id": r["id"],
                "collection": r["collection"],
                "marketplace": r["marketplace"],
                "status": r["status"],
                "title": f.get("title", ""),
                "price": price.get("suggested") if isinstance(price, dict) else price,
                "category": f.get("category", ""),
                "tags": ", ".join(f.get("tags", [])),
                "seo_keywords": ", ".join(f.get("seo_keywords", [])),
                "description": f.get("description", ""),
                "ai_disclosure": f.get("ai_disclosure", ""),
            }
        )
    return buf.getvalue()
