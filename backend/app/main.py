"""Nexora ClipForge™ — FastAPI application entry point."""

from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import jobs
from .bootstrap import bootstrap
from .config import get_settings
from .db import SessionLocal
from .imaging.io import configure_pillow
from .routers import assets, auth, business, core, studio
from .routers import jobs as jobs_router
from .security import _secret
from .services import pipeline  # noqa: F401 - registers job handlers
from .storage import StorageError

VERSION = "0.1.0"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k in ("request_id", "path", "status", "duration_ms", "action", "target", "actor", "method"):
            if hasattr(record, k):
                data[k] = getattr(record, k)
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data)


def setup_logging() -> None:
    s = get_settings()
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(s.log_level.upper())
    logging.getLogger("uvicorn.access").disabled = True


def _startup_retention() -> None:
    db = SessionLocal()
    try:
        out = business.apply_retention(db)
        if any(out.values()):
            logging.getLogger("clipforge").info("retention: %s", out)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    configure_pillow()
    _secret()  # fail fast in production when CLIPFORGE_SECRET_KEY is missing
    bootstrap()
    _startup_retention()
    n = jobs.recover_interrupted()
    if n:
        logging.getLogger("clipforge").warning("%d interrupted job(s) marked failed (retryable)", n)
    yield
    jobs.shutdown()


DESCRIPTION = """
**Nexora ClipForge™** — intelligent digital-asset production studio by Nexus Legacy Holdings LLC.

Authentication: owner session cookie (browser) or a scoped API key in the `X-API-Key` header
(automation / Claude Managed Agents). See `docs/AGENT_API.md` for the agent integration guide.
Agents can request approval but never approve; nothing is ever published to a marketplace automatically.
"""


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Nexora ClipForge API",
        version=VERSION,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )
    if s.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    log = logging.getLogger("clipforge.http")

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error", extra={"request_id": rid, "path": request.url.path})
            response = JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500)
        response.headers["X-Request-ID"] = rid
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/api/"):
            log.info(
                "request",
                extra={
                    "request_id": rid,
                    "path": request.url.path,
                    "method": request.method,
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                },
            )
        return response

    @app.exception_handler(StorageError)
    async def storage_error(_: Request, exc: StorageError):
        return JSONResponse({"detail": f"Storage error: {exc}"}, status_code=400)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        errs = [{"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse({"detail": "Validation error", "errors": errs}, status_code=422)

    for r in (auth.router, core.router, assets.router, studio.router, jobs_router.router, business.router):
        app.include_router(r)

    @app.get("/api/health", tags=["meta"])
    def health():
        return {"status": "ok", "version": VERSION, "app": "Nexora ClipForge"}

    dist = Path(s.frontend_dist)
    if not dist.is_absolute():
        dist = (Path(__file__).resolve().parent.parent / s.frontend_dist).resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise StarletteHTTPException(404, "Not found")
        if not dist.exists():
            raise HTTPException(404, "Frontend not built. Run `npm run build` in frontend/ or use the Vite dev server.")
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(dist / "index.html")

    return app


app = create_app()
