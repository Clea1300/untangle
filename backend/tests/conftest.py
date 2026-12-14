from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "correct-horse-battery-staple"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("CLIPFORGE_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("CLIPFORGE_OWNER_EMAIL", OWNER_EMAIL)
    monkeypatch.setenv("CLIPFORGE_OWNER_PASSWORD", OWNER_PASSWORD)
    monkeypatch.setenv("CLIPFORGE_SECRET_KEY", "test-secret-key-not-for-production-use-0123456789")
    monkeypatch.setenv("CLIPFORGE_JOB_MODE", "sync")
    monkeypatch.setenv("CLIPFORGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLIPFORGE_REMBG_MODEL", os.environ.get("CLIPFORGE_REMBG_MODEL", "u2netp"))
    monkeypatch.setenv("CLIPFORGE_QC_MIN_SIDE_PX", "100")
    from app import db
    from app.config import get_settings
    from app.ratelimit import limiter

    get_settings.cache_clear()
    db.reset_engine()
    limiter.reset()
    yield tmp_path
    db.reset_engine()
    get_settings.cache_clear()


@pytest.fixture()
def client(env):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture()
def owner(client):
    r = client.post("/api/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert r.status_code == 200, r.text
    client.headers.update({"X-Requested-With": "ClipForge"})
    return client


@pytest.fixture()
def project(owner):
    projects = owner.get("/api/projects").json()
    p = projects[0]
    return {"project_id": p["id"], "collection_id": p["collections"][0]["id"]}
