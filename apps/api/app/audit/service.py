import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent


def record_audit(
    db: Session,
    request: Request | None,
    *,
    action: str,
    entity_type: str,
    entity_id: Any = None,
    tenant_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    meta: dict | None = None,
) -> None:
    """Adds an audit event to the current transaction. Never pass secrets or tokens in `meta`."""
    db.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            meta=meta,
            request_id=getattr(getattr(request, "state", None), "request_id", None),
        )
    )
