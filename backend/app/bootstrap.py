"""Startup tasks: migrations, default tenant, owner account and starter project."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import func, select

from .config import get_settings
from .db import SessionLocal, get_engine
from .imaging.packaging import slugify
from .models import Collection, Project, Tenant, User
from .security import hash_password
from .services.workflow import init_workflow

log = logging.getLogger("clipforge.bootstrap")

STARTER_PROJECT = "The Gilded Christmas: Victorian Clipart Collection"
STARTER_PALETTE = ["#7A1F2B", "#B8963E", "#F5EEDC", "#1F5135"]  # burgundy, antique gold, ivory, emerald
STARTER_COLLECTIONS = [
    ("Victorian Christmas Toys", "Rocking horses, porcelain dolls, teddy bears, tin soldiers and other antique toys."),
    ("Victorian Christmas Decorations", "Ornaments, garlands, wreaths, candles, bells and gilded baubles."),
    ("Victorian Christmas Village", "Snow-covered cottages, shops, lamp posts, churches and carolers' streets."),
    ("Victorian Christmas Fashion", "Bonnets, muffs, capes, gloves, top hats and festive Victorian attire."),
    ("Victorian Christmas Tea and Treats", "Teapots, cups, puddings, gingerbread, sweets and festive desserts."),
]


def run_migrations() -> None:
    from alembic.config import Config

    from alembic import command

    here = Path(__file__).resolve().parent.parent
    cfg = Config(str(here / "alembic.ini"))
    cfg.set_main_option("script_location", str(here / "alembic"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def ensure_tenant(db) -> Tenant:
    t = db.scalar(select(Tenant).order_by(Tenant.id))
    if not t:
        t = Tenant(name="Nexus Legacy Holdings LLC", slug="nexus-legacy", plan="private")
        db.add(t)
        db.flush()
    return t


def ensure_owner(db, tenant: Tenant) -> None:
    s = get_settings()
    if (db.scalar(select(func.count(User.id))) or 0) > 0:
        return
    if not (s.owner_email and s.owner_password):
        log.warning(
            "No owner account exists. Set CLIPFORGE_OWNER_EMAIL and CLIPFORGE_OWNER_PASSWORD, "
            "or run `python -m app.cli create-owner`."
        )
        return
    if len(s.owner_password) < 12:
        raise RuntimeError("CLIPFORGE_OWNER_PASSWORD must be at least 12 characters")
    db.add(
        User(
            tenant_id=tenant.id,
            email=s.owner_email.strip().lower(),
            name=s.owner_name,
            password_hash=hash_password(s.owner_password),
            role="owner",
        )
    )
    log.info("Owner account created from environment")


def ensure_starter_project(db, tenant: Tenant) -> None:
    if db.scalar(select(Project).where(Project.tenant_id == tenant.id, Project.name == STARTER_PROJECT)):
        return
    if db.scalar(select(func.count(Project.id)).where(Project.tenant_id == tenant.id)):
        return  # only seed into an empty workspace
    p = Project(
        tenant_id=tenant.id,
        name=STARTER_PROJECT,
        slug="gilded-christmas",
        palette=STARTER_PALETTE,
        description=(
            "Victorian Christmas clipart line: five collections of approximately ten "
            "illustrations each (target 50). Source artwork has not been uploaded yet."
        ),
    )
    db.add(p)
    db.flush()
    for i, (name, desc) in enumerate(STARTER_COLLECTIONS, 1):
        db.add(
            Collection(
                tenant_id=tenant.id,
                project_id=p.id,
                name=name,
                slug=slugify(name),
                description=desc,
                theme="Victorian Christmas",
                season="Christmas",
                palette=STARTER_PALETTE,
                target_count=10,
                position=i,
                status="queued",
                workflow=init_workflow(),
                settings={"file_prefix": "gilded-christmas"},
            )
        )
    log.info("Starter project created (no artwork yet)")


def bootstrap(seed: bool = True) -> None:
    s = get_settings()
    get_engine()
    if s.auto_migrate:
        run_migrations()
    db = SessionLocal()
    try:
        t = ensure_tenant(db)
        ensure_owner(db, t)
        if seed:
            ensure_starter_project(db, t)
        db.commit()
    finally:
        db.close()
