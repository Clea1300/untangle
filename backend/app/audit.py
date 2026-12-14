from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from .models import AuditLog, UsageEvent
from .security import Principal

log = logging.getLogger("clipforge.audit")


def audit(
    db: Session,
    principal: Principal | None,
    action: str,
    target_type: str = "",
    target_id: int | str = "",
    summary: str = "",
    details: dict | None = None,
    ip: str = "",
    tenant_id: int | None = None,
    commit: bool = True,
) -> None:
    entry = AuditLog(
        tenant_id=principal.tenant_id if principal else tenant_id,
        actor_type=principal.kind if principal else "system",
        actor_id=principal.label if principal else "system",
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        summary=summary[:500],
        details=details or {},
        ip=ip,
    )
    db.add(entry)
    log.info("audit", extra={"action": action, "target": f"{target_type}:{target_id}", "actor": entry.actor_id})
    if commit:
        db.commit()


def track_usage(db: Session, tenant_id: int, metric: str, quantity: float = 1) -> None:
    db.add(UsageEvent(tenant_id=tenant_id, metric=metric, quantity=quantity))
