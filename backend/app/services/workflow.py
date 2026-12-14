from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ..models import STATUSES, WORKFLOW_STAGES, Collection

STAGE_KEYS = [k for k, _ in WORKFLOW_STAGES]


def init_workflow() -> dict:
    return {k: {"status": "queued", "updated_at": None, "note": ""} for k in STAGE_KEYS}


def set_stage(db: Session, collection: Collection | None, stage: str, status: str, note: str = "") -> None:
    if collection is None:
        return
    if stage not in STAGE_KEYS:
        raise ValueError(f"Unknown stage {stage}")
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status}")
    wf = dict(collection.workflow or init_workflow())
    for k in STAGE_KEYS:
        wf.setdefault(k, {"status": "queued", "updated_at": None, "note": ""})
    wf[stage] = {"status": status, "updated_at": datetime.now(UTC).isoformat(), "note": note[:300]}
    collection.workflow = wf
    flag_modified(collection, "workflow")
    collection.status = summarize(wf)


def summarize(wf: dict) -> str:
    statuses = [wf.get(k, {}).get("status", "queued") for k in STAGE_KEYS]
    if wf.get("approval", {}).get("status") == "approved":
        return "approved"
    if "failed" in statuses:
        return "failed"
    if "processing" in statuses:
        return "processing"
    if "needs_review" in statuses:
        return "needs_review"
    if all(s in ("completed", "approved", "exported") for s in statuses):
        return "completed"
    if any(s != "queued" for s in statuses):
        return "processing"
    return "queued"
