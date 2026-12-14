"""API-level tests: auth, permissions, the full production workflow and error recovery."""

from __future__ import annotations

import io
import zipfile

from .conftest import OWNER_EMAIL, OWNER_PASSWORD
from .synthetic import clipart_sheet, single_illustration, to_bytes


def upload(c, project, images, allow_duplicates=False):
    files = [("files", (name, data, "image/png")) for name, data in images]
    data = {
        "project_id": str(project["project_id"]),
        "collection_id": str(project["collection_id"]),
        "allow_duplicates": str(allow_duplicates).lower(),
    }
    return c.post("/api/uploads", files=files, data=data)


# ------------------------------------------------------------------ auth
def test_health_and_auth_required(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/auth/status").json()["owner_configured"] is True


def test_login_logout_and_wrong_password(client):
    assert client.post("/api/auth/login", json={"email": OWNER_EMAIL, "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": OWNER_EMAIL.upper(), "password": OWNER_PASSWORD})
    assert r.status_code == 200 and "token" not in r.json()
    assert client.get("/api/auth/me").json()["role"] == "owner"
    client.post("/api/auth/logout", headers={"X-Requested-With": "ClipForge"})
    assert client.get("/api/auth/me").status_code == 401


def test_login_rate_limited(client):
    codes = [client.post("/api/auth/login", json={"email": "x@y.z", "password": "bad"}).status_code for _ in range(12)]
    assert 429 in codes


def test_csrf_header_required_for_cookie_writes(owner):
    owner.headers.pop("X-Requested-With")
    assert owner.post("/api/projects", json={"name": "X"}).status_code == 403
    owner.headers["X-Requested-With"] = "ClipForge"
    assert owner.post("/api/projects", json={"name": "X"}).status_code == 201


def test_password_hashing():
    from app.security import hash_password, verify_password

    h = hash_password("a-long-password-123")
    assert h != "a-long-password-123" and verify_password("a-long-password-123", h)
    assert not verify_password("wrong", h)


def test_no_public_registration(client):
    assert client.post("/api/auth/register", json={"email": "a@b.c", "password": "x" * 20}).status_code in (404, 405)


# -------------------------------------------------------------- starter
def test_starter_project_seeded(owner):
    projects = owner.get("/api/projects").json()
    gilded = projects[0]
    assert gilded["name"] == "The Gilded Christmas: Victorian Clipart Collection"
    names = [c["name"] for c in gilded["collections"]]
    assert names == [
        "Victorian Christmas Toys",
        "Victorian Christmas Decorations",
        "Victorian Christmas Village",
        "Victorian Christmas Fashion",
        "Victorian Christmas Tea and Treats",
    ]
    assert all(c["target_count"] == 10 and c["counts"] == {} for c in gilded["collections"])
    stats = owner.get("/api/dashboard").json()["stats"]
    assert stats["processed_illustrations"] == 0 and stats["imported_images"] == 0  # nothing fabricated


# --------------------------------------------------------------- upload
def test_upload_validation_and_duplicates(owner, project):
    sheet, _ = clipart_sheet(6)
    r = upload(
        owner,
        project,
        [
            ("sheet.png", to_bytes(sheet)),
            ("bad.png", b"garbage"),
            ("evil.exe", b"MZ"),
            ("photo.jpg", to_bytes(single_illustration(transparent=False), "JPEG")),
        ],
    )
    body = r.json()
    assert r.status_code == 201 and body["imported"] == 2 and body["rejected"] == 2
    src = body["results"][0]["asset"]
    assert src["width"] == 1600 and src["kind"] == "source" and not src["has_alpha"]
    dup = upload(owner, project, [("again.png", to_bytes(sheet))]).json()
    assert dup["imported"] == 0 and dup["results"][0]["duplicate_of"] == src["id"]
    # original bytes preserved exactly
    assert owner.get(src["file_url"]).content == to_bytes(sheet)
    assert owner.get(src["thumb_url"]).headers["content-type"] == "image/webp"


def test_upload_size_limit(owner, project, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_MAX_UPLOAD_MB", "0")
    from app.config import get_settings

    get_settings.cache_clear()
    r = upload(owner, project, [("s.png", to_bytes(single_illustration()))])
    assert "limit" in r.json()["results"][0]["error"]


# ----------------------------------------------------- full workflow
def test_full_production_workflow(owner, project):
    cid = project["collection_id"]
    sheet, _ = clipart_sheet(6, seed=11)
    src = upload(owner, project, [("toys-sheet.png", to_bytes(sheet))]).json()["results"][0]["asset"]

    det = owner.post(f"/api/assets/{src['id']}/detect", json={"method": "auto", "sensitivity": 50}).json()
    assert len(det["regions"]) == 6
    # manual corrections: label, add, delete, merge, split
    regions = det["regions"]
    for i, name in enumerate(["rocking horse", "porcelain doll", "teddy bear", "tin soldier", "music box", "drum"]):
        regions[i]["label"] = name
    regions.append({"x": 0, "y": 0, "w": 40, "h": 40, "label": "junk"})
    r = owner.put(f"/api/assets/{src['id']}/regions", json={"regions": regions}).json()
    assert len(r["regions"]) == 7
    r = owner.put(f"/api/assets/{src['id']}/regions", json={"regions": r["regions"][:6]}).json()
    merged = owner.post(f"/api/assets/{src['id']}/regions/merge", json={"indices": [0, 1]}).json()
    assert len(merged["regions"]) == 5
    split = owner.post(f"/api/assets/{src['id']}/regions/split", json={"index": 0, "axis": "auto"}).json()
    assert len(split["regions"]) == 6

    job = owner.post("/api/studio/separate", json={"asset_ids": [src["id"]], "padding": 12}).json()
    assert job["status"] == "completed", job
    illos = job["result"]["created_asset_ids"]
    assert len(illos) == 6
    first = owner.get(f"/api/assets/{illos[0]}").json()
    assert first["sequence"] == 1 and first["kind"] == "illustration"

    job = owner.post(
        "/api/studio/remove-background", json={"asset_ids": illos, "method": "solid", "feather": 1, "spill": 0.5}
    ).json()
    assert job["status"] == "completed", job
    cutouts = job["result"]["created_asset_ids"]
    cut = owner.get(f"/api/assets/{cutouts[0]}").json()
    assert cut["has_alpha"] and cut["format"] == "PNG" and cut["dpi"] == 300 and "raw_key" not in cut["meta"]

    # manual brush edit + non-destructive re-refine
    b = owner.post(
        f"/api/assets/{cutouts[0]}/brush",
        json={"strokes": [{"mode": "erase", "radius": 5, "points": [[10, 10], [20, 20]]}]},
    )
    assert b.status_code == 200
    assert (
        owner.post("/api/studio/refine", json={"asset_ids": cutouts[:1], "shift": -1}).json()["status"] == "completed"
    )

    job = owner.post("/api/studio/enhance", json={"asset_ids": cutouts, "preset": "1024", "sharpen": 0.5}).json()
    assert job["status"] == "completed", job
    enhanced = owner.get(f"/api/assets/{job['result']['created_asset_ids'][0]}").json()
    assert (enhanced["width"], enhanced["height"]) == (1024, 1024)
    assert enhanced["upscaled"] and enhanced["upscale_method"] == "lanczos"
    assert enhanced["native_width"] < 1024  # native resolution reported honestly

    job = owner.post(
        "/api/studio/stickers",
        json={
            "asset_ids": cutouts[:3],
            "outline_px": 10,
            "make_sheet": True,
            "sheet": {"page": "a4", "sticker_size_in": 2},
        },
    ).json()
    assert job["status"] == "completed", job
    assert job["result"]["sheet_pdf_id"] and job["result"]["pages"] >= 1
    pdf = owner.get(f"/api/assets/{job['result']['sheet_pdf_id']}/file")
    assert pdf.content.startswith(b"%PDF")

    job = owner.post(
        "/api/studio/patterns", json={"asset_ids": cutouts[:2], "size": 600, "layout": "half_drop", "columns": 3}
    ).json()
    assert job["status"] in ("completed",), job
    assert job["result"]["seamless_check"]["seamless"]
    prev = owner.post("/api/studio/patterns/preview", json={"asset_ids": cutouts[:2], "layout": "brick"})
    assert prev.headers["content-type"] == "image/png" and prev.headers["x-seamless"] == "1"

    job = owner.post(
        "/api/studio/papers",
        json={"collection_id": cid, "styles": ["stripes", "polka"], "width": 400, "height": 400, "color_variants": 2},
    ).json()
    assert job["status"] == "completed" and len(job["result"]["created_asset_ids"]) == 4

    wm = owner.post(
        "/api/studio/previews", json={"collection_id": cid, "type": "sheet", "width": 1200, "height": 900}
    ).json()
    assert wm["status"] == "completed", wm
    clean = owner.post(
        "/api/studio/previews",
        json={"collection_id": cid, "type": "cover", "watermark": False, "width": 1200, "height": 900},
    ).json()
    assert clean["status"] == "completed"

    qc = owner.post("/api/studio/qc", json={"collection_id": cid}).json()
    assert qc["status"] in ("completed", "needs_review") and qc["result"]["checked"] > 0

    job = owner.post("/api/studio/packages", json={"collection_id": cid, "file_prefix": "gilded-christmas"}).json()
    assert job["status"] == "completed", job
    pkg_asset = owner.get(f"/api/assets/{job['result']['created_asset_ids'][0]}").json()
    assert pkg_asset["meta"]["problems"] == []
    zdata = owner.get(f"/api/assets/{pkg_asset['id']}/download").content
    zf = zipfile.ZipFile(io.BytesIO(zdata))
    names = zf.namelist()
    illo_names = sorted(n for n in names if n.startswith("illustrations/"))
    assert len(illo_names) == 6
    assert illo_names[0].startswith("illustrations/gilded-christmas-001-")
    assert any(n.startswith("stickers/") for n in names) and any(n.startswith("patterns/") for n in names)
    assert any(n.startswith("digital-papers/") for n in names)
    assert any(n.startswith("sticker-sheets/") and n.endswith(".pdf") for n in names)
    previews_in_zip = [n for n in names if n.startswith("previews/")]
    assert len(previews_in_zip) == 1  # watermarked preview excluded from the product
    import json

    manifest = json.loads(zf.read("manifest.json"))
    assert manifest["upscaled_count"] == 6  # enhanced (upscaled) versions were chosen

    lst = owner.post(
        "/api/listings/generate",
        json={"collection_id": cid, "marketplaces": ["etsy", "gumroad", "payhip", "shopify", "pristify"]},
    ).json()
    assert len(lst) == 5
    etsy = next(x for x in lst if x["marketplace"] == "etsy")
    assert len(etsy["fields"]["title"]) <= 140 and len(etsy["fields"]["tags"]) <= 13
    assert "high-resolution" not in etsy["fields"]["description"]  # files were upscaled: no quality claim
    assert any("interpolation" in line for line in etsy["fields"]["file_specifications"])
    assert "AI" in etsy["fields"]["ai_disclosure"] and "6 Transparent PNG" in etsy["fields"]["title"]
    upd = owner.patch(f"/api/listings/{etsy['id']}", json={"fields": {"title": "Custom title"}}).json()
    assert upd["fields"]["title"] == "Custom title" and upd["issues"] == []
    csv = owner.get("/api/listings/export?format=csv").text
    assert csv.startswith("id,collection,marketplace") and "Custom title" in csv
    assert owner.get("/api/listings/export?format=json").json()[0]["marketplace"]

    ap = owner.post(
        "/api/approvals", json={"target_type": "collection", "target_id": cid, "title": "Toys ready"}
    ).json()
    dec = owner.post(f"/api/approvals/{ap['id']}/decide", json={"decision": "approved"}).json()
    assert dec["status"] == "approved"
    coll = owner.get(f"/api/collections/{cid}").json()
    assert coll["workflow"]["approval"]["status"] == "approved" and coll["status"] == "approved"
    for stage in ("import", "separate", "remove_bg", "refine", "enhance", "preview", "package", "listing"):
        assert coll["workflow"][stage]["status"] == "completed", stage

    stats = owner.get("/api/dashboard").json()["stats"]
    assert stats["imported_images"] == 1 and stats["processed_illustrations"] == 6
    assert stats["exported_bundles"] == 1 and stats["storage_bytes"] > 0
    assert owner.get("/api/dashboard").json()["recent_activity"]


def test_single_transparent_upload_as_illustration(owner, project):
    src = upload(owner, project, [("ornament.png", to_bytes(single_illustration()))]).json()["results"][0]["asset"]
    owner.put(
        f"/api/assets/{src['id']}/regions",
        json={"regions": [{"x": 0, "y": 0, "w": src["width"], "h": src["height"], "label": "ornament"}]},
    )
    job = owner.post("/api/studio/separate", json={"asset_ids": [src["id"]], "padding": 0}).json()
    a = owner.get(f"/api/assets/{job['result']['created_asset_ids'][0]}").json()
    assert a["name"] == "ornament" and a["has_alpha"]


# --------------------------------------------------- errors & recovery
def test_failed_job_and_retry(owner, project):
    src = upload(owner, project, [("blank.png", to_bytes(single_illustration(transparent=False)))]).json()
    sid = src["results"][0]["asset"]["id"]
    # sticker on an opaque source fails (no transparency) → failed job with error
    illo = owner.post("/api/studio/separate", json={"asset_ids": [sid], "redetect": True}).json()
    iid = illo["result"]["created_asset_ids"][0]
    from app.db import SessionLocal
    from app.models import Asset

    db = SessionLocal()
    a = db.get(Asset, iid)
    a.has_alpha = False
    db.commit()
    from app.services import assets as svc

    svc.replace_image(a, single_illustration(transparent=False))
    db.commit()
    db.close()
    job = owner.post("/api/studio/stickers", json={"asset_ids": [iid]}).json()
    assert job["status"] == "failed" and "transparency" in job["error"]
    coll = owner.get(f"/api/collections/{project['collection_id']}").json()
    assert owner.get("/api/jobs?status=failed").json()[0]["id"] == job["id"]
    # fix the asset, then retry the same job
    db = SessionLocal()
    a = db.get(Asset, iid)
    svc.replace_image(a, single_illustration())
    db.commit()
    db.close()
    retried = owner.post(f"/api/jobs/{job['id']}/retry").json()
    assert retried["status"] == "completed" and retried["attempts"] == 2
    assert owner.post(f"/api/jobs/{job['id']}/retry").status_code == 409
    assert coll["id"] == project["collection_id"]


def test_interrupted_jobs_recovered(owner, project):
    from app import jobs
    from app.db import SessionLocal
    from app.models import Job

    db = SessionLocal()
    j = Job(tenant_id=1, type="qc", status="processing", params={"asset_ids": [1]})
    db.add(j)
    db.commit()
    jid = j.id
    db.close()
    assert jobs.recover_interrupted() == 1
    got = owner.get(f"/api/jobs/{jid}").json()
    assert got["status"] == "failed" and "restart" in got["error"]


def test_missing_file_reported(owner, project):
    src = upload(owner, project, [("o.png", to_bytes(single_illustration()))]).json()["results"][0]["asset"]
    from app import storage
    from app.db import SessionLocal
    from app.models import Asset

    db = SessionLocal()
    storage.resolve(db.get(Asset, src["id"]).storage_key).unlink()
    db.close()
    assert owner.get(src["file_url"]).status_code == 410
    job = owner.post("/api/studio/separate", json={"asset_ids": [src["id"]], "redetect": True}).json()
    assert job["status"] == "failed"


def test_path_traversal_blocked(env):
    import pytest

    from app import storage

    for bad in ("../etc/passwd", "/etc/passwd", "t1/../../x", "a\x00b"):
        with pytest.raises(storage.StorageError):
            storage.resolve(bad)
    with pytest.raises(storage.StorageError):
        storage.new_key(1, "../x", "png")


def test_tenant_isolation(owner, project):
    assert owner.get("/api/assets/99999").status_code == 404
    assert owner.get("/api/collections/99999").status_code == 404


# ------------------------------------------------- API keys & agents
def test_api_key_scopes_rate_limit_and_audit(owner, project):
    r = owner.post(
        "/api/api-keys",
        json={"name": "Image Production Agent", "agent_role": "Image Production Agent", "rate_limit_per_min": 5},
    ).json()
    key = r["key"]
    assert key.startswith("cfk_") and "jobs:write" in r["scopes"]
    assert all("key" not in k for k in owner.get("/api/api-keys").json())

    from fastapi.testclient import TestClient

    agent = TestClient(owner.app)
    agent.headers["X-API-Key"] = key
    assert agent.get("/api/projects").status_code == 200
    assert (
        agent.post(
            "/api/listings/generate", json={"collection_id": project["collection_id"], "marketplaces": ["etsy"]}
        ).status_code
        == 403
    )
    assert agent.get("/api/api-keys").status_code == 403  # owner-only
    assert agent.get("/api/jobs").status_code == 200
    codes = [agent.get("/api/jobs").status_code for _ in range(5)]
    assert 429 in codes

    log = owner.get("/api/activity").json()
    assert any(e["action"] == "api_key.create" for e in log)

    owner.post(f"/api/api-keys/{r['id']}/revoke")
    revoked = TestClient(owner.app)
    revoked.headers["X-API-Key"] = key
    assert revoked.get("/api/projects").status_code == 401
    bad = TestClient(owner.app)
    bad.headers["X-API-Key"] = "cfk_invalid"
    assert bad.get("/api/projects").status_code == 401


def test_agent_can_request_but_not_decide_approval(owner, project):
    r = owner.post("/api/api-keys", json={"name": "mm", "agent_role": "Marketplace Manager Agent"}).json()
    from fastapi.testclient import TestClient

    agent = TestClient(owner.app)
    agent.headers["X-API-Key"] = r["key"]
    lst = agent.post(
        "/api/listings/generate", json={"collection_id": project["collection_id"], "marketplaces": ["etsy"]}
    )
    assert lst.status_code == 201 and lst.json()[0]["source"] == "agent"
    ap = agent.post("/api/approvals", json={"target_type": "listing", "target_id": lst.json()[0]["id"]})
    assert ap.status_code == 201
    assert agent.post(f"/api/approvals/{ap.json()['id']}/decide", json={"decision": "approved"}).status_code == 403
    assert owner.get(f"/api/listings/{lst.json()[0]['id']}").json()["status"] == "needs_review"
    owner.post(f"/api/approvals/{ap.json()['id']}/decide", json={"decision": "approved"})
    assert owner.get(f"/api/listings/{lst.json()[0]['id']}").json()["status"] == "approved"
    # agent edits to an approved listing are refused
    assert agent.patch(f"/api/listings/{lst.json()[0]['id']}", json={"fields": {"title": "x"}}).status_code == 409


def test_unknown_scopes_rejected(owner):
    assert owner.post("/api/api-keys", json={"name": "x", "scopes": ["root:all"]}).status_code == 422


def test_admin_overview_and_retention(owner):
    ov = owner.get("/api/admin/overview").json()
    assert ov["config"]["public_registration"] is False and ov["config"]["billing"] == "not implemented"
    assert owner.post("/api/admin/retention/run").status_code == 200


def test_openapi_documented(client):
    paths = client.get("/api/openapi.json").json()["paths"]
    for p in (
        "/api/projects",
        "/api/collections",
        "/api/uploads",
        "/api/studio/separate",
        "/api/jobs/{job_id}",
        "/api/assets",
        "/api/studio/previews",
        "/api/studio/packages",
        "/api/listings",
        "/api/approvals",
    ):
        assert p in paths
