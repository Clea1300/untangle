from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import jobs
from ..audit import audit
from ..db import get_db
from ..models import Job
from ..security import Principal, require
from ..serializers import job_out

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _job(db: Session, p: Principal, job_id: int) -> Job:
    j = db.get(Job, job_id)
    if not j or j.tenant_id != p.tenant_id:
        raise HTTPException(404, "Job not found")
    return j


@router.get("")
def list_jobs(
    status: str | None = None,
    collection_id: int | None = None,
    limit: int = 100,
    p: Principal = Depends(require("jobs:read")),
    db: Session = Depends(get_db),
):
    q = select(Job).where(Job.tenant_id == p.tenant_id)
    if status:
        q = q.where(Job.status.in_(status.split(",")))
    if collection_id:
        q = q.where(Job.collection_id == collection_id)
    return [job_out(j) for j in db.scalars(q.order_by(Job.id.desc()).limit(min(limit, 500))).all()]


@router.get("/{job_id}")
def get_job(job_id: int, p: Principal = Depends(require("jobs:read")), db: Session = Depends(get_db)):
    return job_out(_job(db, p, job_id))


@router.post("/{job_id}/retry")
def retry_job(job_id: int, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    j = _job(db, p, job_id)
    try:
        jobs.retry(db, j)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    audit(db, p, "job.retry", "job", j.id, f"Retried {j.type} job #{j.id}")
    db.refresh(j)
    return job_out(j)


@router.post("/{job_id}/cancel")
def cancel_job(job_id: int, p: Principal = Depends(require("jobs:write")), db: Session = Depends(get_db)):
    j = _job(db, p, job_id)
    try:
        jobs.cancel(db, j)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    audit(db, p, "job.cancel", "job", j.id, f"Cancelled job #{j.id}")
    return job_out(j)
