import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    action: str,
    *,
    actor_id: uuid.UUID | None,
    workspace_id: uuid.UUID | None = None,
    object_type: str | None = None,
    object_id: Any = None,
    summary: dict | None = None,
    ip: str | None = None,
) -> None:
    """Append an audit entry in the caller's transaction (committed together with the change)."""
    db.add(
        AuditLog(
            workspace_id=workspace_id,
            actor_id=actor_id,
            action=action,
            object_type=object_type,
            object_id=str(object_id) if object_id is not None else None,
            summary=summary or {},
            ip=ip,
        )
    )
