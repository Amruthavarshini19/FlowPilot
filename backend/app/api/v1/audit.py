"""Audit log: who changed what and when (research doc Segment 10; §8 immutable audit log). Admins only."""

import csv
import io
import json
from datetime import datetime

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import DB, Admin
from app.models import AuditLog, User

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["audit"])

MAX_EXPORT = 10_000


def _query(ws_id, action: str | None, actor: str | None, before: datetime | None, since: datetime | None):
    q = (
        select(AuditLog, User)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.workspace_id == ws_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    if action:
        # "workflow" matches every workflow.* action; "workflow.published" matches exactly.
        q = q.where(AuditLog.action == action if "." in action else AuditLog.action.like(f"{action}.%"))
    if actor:
        q = q.where(User.email == actor.lower())
    if before:
        q = q.where(AuditLog.created_at < before)
    if since:
        q = q.where(AuditLog.created_at >= since)
    return q


def _row(a: AuditLog, u: User | None) -> dict:
    return {
        "id": str(a.id),
        "created_at": a.created_at,
        "action": a.action,
        "actor": {"id": str(u.id), "name": u.name, "email": u.email} if u else None,
        "object_type": a.object_type,
        "object_id": a.object_id,
        "summary": a.summary or {},
        "ip": str(a.ip) if a.ip else None,
    }


@router.get("/audit")
def list_audit(
    access: Admin,
    db: DB,
    action: str | None = None,
    actor: str | None = None,
    before: datetime | None = None,
    since: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    rows = db.execute(_query(access.workspace.id, action, actor, before, since).limit(limit + 1)).all()
    items = [_row(a, u) for a, u in rows[:limit]]
    return {"items": items, "next_before": items[-1]["created_at"] if len(rows) > limit else None}


@router.get("/audit.csv")
def export_audit(
    access: Admin, db: DB, action: str | None = None, actor: str | None = None, since: datetime | None = None
) -> StreamingResponse:
    rows = db.execute(_query(access.workspace.id, action, actor, None, since).limit(MAX_EXPORT)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["When (UTC)", "Who", "Email", "Action", "Object", "Object ID", "Details", "IP"])
    for a, u in rows:
        w.writerow([a.created_at.isoformat(), u.name if u else "FlowPilot", u.email if u else "", a.action,
                    a.object_type or "", a.object_id or "", json.dumps(a.summary or {}, ensure_ascii=False),
                    str(a.ip) if a.ip else ""])  # fmt: skip
    name = f"flowpilot-audit-{access.workspace.name.lower().replace(' ', '-')[:40]}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})  # fmt: skip
