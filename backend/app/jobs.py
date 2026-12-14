"""Persistent background job runner.

Jobs are rows in the ``jobs`` table, so their status survives restarts. They
are executed by an in-process thread pool (``CLIPFORGE_JOB_MODE=thread``) or
inline (``sync``, used by tests). Jobs interrupted by a restart are marked as
failed and can be retried. For multi-instance SaaS scale, the executor can be
replaced by an external queue without changing the API.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .audit import track_usage
from .config import get_settings
from .db import SessionLocal
from .models import Collection, Job
from .services.workflow import set_stage

log = logging.getLogger("clipforge.jobs")

Handler = Callable[[Session, Job, Callable[[float], None]], dict]
HANDLERS: dict[str, Handler] = {}
JOB_STAGE: dict[str, str] = {}

_executor: ThreadPoolExecutor | None = None


class JobNeedsReview(Exception):
    """Raise from a handler to finish with status needs_review and a result."""

    def __init__(self, result: dict, message: str = ""):
        super().__init__(message)
        self.result = result


def register(job_type: str, stage: str | None = None):
    def deco(fn: Handler) -> Handler:
        HANDLERS[job_type] = fn
        if stage:
            JOB_STAGE[job_type] = stage
        return fn

    return deco


def _pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=max(1, get_settings().job_workers), thread_name_prefix="job")
    return _executor


def submit(db: Session, tenant_id: int, job_type: str, params: dict, collection_id: int | None, created_by: str) -> Job:
    if job_type not in HANDLERS:
        raise ValueError(f"Unknown job type {job_type}")
    job = Job(
        tenant_id=tenant_id,
        type=job_type,
        params=params,
        collection_id=collection_id,
        created_by=created_by,
        status="queued",
    )
    db.add(job)
    if collection_id and job_type in JOB_STAGE:
        set_stage(db, db.get(Collection, collection_id), JOB_STAGE[job_type], "queued", "job queued")
    db.commit()
    enqueue(job.id)
    db.refresh(job)
    return job


def enqueue(job_id: int) -> None:
    if get_settings().job_mode == "sync":
        run_job(job_id)
    else:
        _pool().submit(run_job, job_id)


def run_job(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if not job or job.status not in ("queued",):
            return
        job.status = "processing"
        job.attempts += 1
        job.started_at = datetime.now(UTC)
        job.error = ""
        job.progress = 0.0
        coll = db.get(Collection, job.collection_id) if job.collection_id else None
        stage = JOB_STAGE.get(job.type)
        if stage:
            set_stage(db, coll, stage, "processing", f"job #{job.id}")
        db.commit()

        def progress(frac: float) -> None:
            job.progress = float(max(0.0, min(1.0, frac)))
            db.commit()

        try:
            result = HANDLERS[job.type](db, job, progress)
            job.result = result or {}
            job.status = "completed"
            if stage:
                set_stage(db, coll, stage, "completed", f"job #{job.id}")
        except JobNeedsReview as nr:
            job.result = nr.result
            job.status = "needs_review"
            job.error = str(nr)
            if stage:
                set_stage(db, coll, stage, "needs_review", str(nr)[:200])
        except Exception as e:  # noqa: BLE001 - every failure must be recorded
            db.rollback()
            job = db.get(Job, job_id)
            assert job is not None
            coll = db.get(Collection, job.collection_id) if job.collection_id else None
            job.status = "failed"
            job.error = f"{e.__class__.__name__}: {e}"[:2000]
            log.error("job %s failed: %s\n%s", job_id, e, traceback.format_exc())
            if stage:
                set_stage(db, coll, stage, "failed", job.error[:200])
        job.progress = 1.0 if job.status != "failed" else job.progress
        job.finished_at = datetime.now(UTC)
        track_usage(db, job.tenant_id, f"job:{job.type}")
        db.commit()
    finally:
        db.close()


def retry(db: Session, job: Job) -> Job:
    if job.status not in ("failed", "needs_review"):
        raise ValueError("Only failed or needs-review jobs can be retried")
    job.status = "queued"
    job.error = ""
    job.progress = 0.0
    job.finished_at = None
    db.commit()
    enqueue(job.id)
    db.refresh(job)
    return job


def cancel(db: Session, job: Job) -> Job:
    if job.status != "queued":
        raise ValueError("Only queued jobs can be cancelled")
    job.status = "failed"
    job.error = "Cancelled by user"
    job.finished_at = datetime.now(UTC)
    db.commit()
    return job


def recover_interrupted() -> int:
    """Mark jobs that were running when the process stopped as failed (retryable)
    and re-enqueue jobs that never started."""
    db = SessionLocal()
    try:
        n = 0
        for job in db.scalars(select(Job).where(Job.status == "processing")).all():
            job.status = "failed"
            job.error = "Interrupted by a server restart — retry to run it again"
            job.finished_at = datetime.now(UTC)
            n += 1
        queued = [j.id for j in db.scalars(select(Job).where(Job.status == "queued")).all()]
        db.commit()
    finally:
        db.close()
    for jid in queued:
        enqueue(jid)
    return n


def shutdown() -> None:
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None
