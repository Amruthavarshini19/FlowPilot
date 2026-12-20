"""Deciding approvals: from the emailed link's page (no login) or the in-app Approvals inbox."""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import ratelimit, security
from app.core.errors import AppError, Forbidden, NotFound
from app.engine import clock
from app.models import Approval, ApprovalStatus, Role, Run, User, Workflow, Workspace
from app.services import audit


def _workflow_name(db: Session, run: Run | None) -> str:
    wf = db.get(Workflow, run.workflow_id) if run else None
    return wf.name if wf else ""


def view(db: Session, a: Approval, *, viewer: User | None = None, role: Role | None = None) -> dict:
    run = db.get(Run, a.run_id)
    can = a.status == ApprovalStatus.pending and (
        viewer is None or role == Role.admin or viewer.email.lower() in (a.approver_email, a.backup_email or "")
    )
    return {
        "id": str(a.id),
        "title": a.title,
        "details": a.details,
        "workflow_name": _workflow_name(db, run),
        "run_id": run.short_id if run else None,
        "status": a.status.value,
        "approver_email": a.approver_email,
        "backup_email": a.backup_email,
        "escalated": a.escalated_at is not None,
        "requested_at": a.created_at,
        "expires_at": a.expires_at,
        "decided_at": a.decided_at,
        "decided_by": a.decided_by_email,
        "decided_via": a.decided_via,
        "comment": a.comment,
        "is_test": a.is_test,
        "can_decide": can,
    }  # fmt: skip


def by_token(db: Session, token: str) -> tuple[Approval, str]:
    ratelimit.hit(f"approval:token:{security.hash_token(token)[:16]}", limit=60, window_seconds=3600)
    h = security.hash_token(token)
    a = db.scalar(select(Approval).where(or_(Approval.token_hash == h, Approval.backup_token_hash == h)))
    if a is None:
        raise NotFound("This approval link isn't valid.", code="approval_invalid")
    who = a.approver_email if a.token_hash == h else (a.backup_email or "")
    return a, who


def decide(db: Session, a: Approval, decision: str, comment: str | None, *, by_email: str,
           by_user_id: uuid.UUID | None, via: str, ip: str | None) -> Approval:  # fmt: skip
    if decision not in ("approved", "rejected"):
        raise AppError("Choose approve or reject.", code="bad_decision")
    if a.status != ApprovalStatus.pending:
        word = {"approved": "approved", "rejected": "rejected", "expired": "closed without a decision",
                "cancelled": "cancelled because the run was stopped"}[a.status.value]  # fmt: skip
        who = f" by {a.decided_by_email}" if a.decided_by_email else ""
        raise AppError(f"This request was already {word}{who}.", code="approval_closed", status_code=409)
    now = clock.now()
    if now >= a.expires_at:
        _wake(db, a.run_id)  # the engine marks it expired and takes the “Expired” path
        raise AppError("The time to decide on this request has passed.", code="approval_expired", status_code=410)
    a.status = ApprovalStatus(decision)
    a.decided_at = now
    a.decided_by_email = by_email
    a.decided_by_user_id = by_user_id
    a.decided_via = via
    a.comment = (comment or "").strip()[:1000] or None
    audit.record(db, f"approval.{decision}", actor_id=by_user_id, workspace_id=a.workspace_id, object_type="approval",
                 object_id=a.id, summary={"title": a.title, "by": by_email, "via": via,
                                          "comment": a.comment or ""}, ip=ip)  # fmt: skip
    run = db.get(Run, a.run_id)
    wf = db.get(Workflow, run.workflow_id) if run else None
    if wf and wf.created_by_id and wf.created_by_id != by_user_id and not a.is_test:
        from app.services import notifications

        notifications.notify(db, [wf.created_by_id], workspace_id=a.workspace_id, kind="approval_decided",
                             title=f"{a.title}: {decision} by {by_email}", body=a.comment,
                             link=f"/runs/{run.short_id}")  # fmt: skip
    _wake(db, a.run_id)
    return a


def _wake(db: Session, run_id: uuid.UUID) -> None:
    """Let the waiting run carry on now instead of at its next timer."""
    run = db.get(Run, run_id)
    if run is None:
        return
    run.next_wake_at = clock.now()
    db.commit()
    from app.worker.tasks import advance_run

    advance_run.delay(str(run.id))


def list_for_workspace(db: Session, ws: Workspace, viewer: User, role: Role, status: str) -> dict:
    q = select(Approval).where(Approval.workspace_id == ws.id)
    if status == "pending":
        q = q.where(Approval.status == ApprovalStatus.pending).order_by(Approval.created_at)
    else:
        q = q.where(Approval.status != ApprovalStatus.pending).order_by(Approval.decided_at.desc().nulls_last())
    items = [view(db, a, viewer=viewer, role=role) for a in db.scalars(q.limit(200))]
    mine = sum(1 for i in items if status == "pending" and i["can_decide"])
    return {"items": items, "pending_for_me": mine}


def get_in_workspace(db: Session, ws: Workspace, approval_id: uuid.UUID) -> Approval:
    a = db.get(Approval, approval_id)
    if a is None or a.workspace_id != ws.id:
        raise NotFound("Approval not found.")
    return a


def check_inbox_permission(a: Approval, user: User, role: Role) -> None:
    if role == Role.admin or user.email.lower() in (a.approver_email, a.backup_email or ""):
        return
    raise Forbidden(f"Only {a.approver_email}{' or ' + a.backup_email if a.backup_email else ''} or a workspace admin "
                    "can decide this request.", code="not_approver")  # fmt: skip
