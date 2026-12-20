"""Human approval inside a run (research doc: Human approval block; UC-22 leave approval).

A run reaches an approval step → an Approval record is created and the approver is emailed two links
(Approve / Reject). The run waits like a delay, waking only for a reminder, an escalation to the backup,
or the deadline. A decision (from the email link's page, or the Approvals inbox) wakes it immediately.

Links carry a token derived from the approval's id with the server secret, so reminders can resend the very
same link without storing it. Only a hash is stored, and the approver's and the backup's links differ, so we
know whose link was used. Opening a link never decides anything (mail scanners open links); the page asks.
"""

import base64
import hashlib
import hmac
import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.engine import clock
from app.models import Approval, ApprovalStatus, Run, StepRun, Workflow
from app.services import email

log = logging.getLogger(__name__)


def link_token(approval_id: uuid.UUID, who: str) -> str:
    key = get_settings().secret_key.get_secret_value().encode()
    digest = hmac.new(key, f"approval:{approval_id}:{who}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _link(token: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/approve/{token}"


def _hours(h: float) -> timedelta | None:
    return timedelta(hours=h) if h and h > 0 else None


def next_wake(a: Approval) -> datetime:
    times = [a.expires_at]
    if a.remind_at and not a.reminded_at:
        times.append(a.remind_at)
    if a.escalate_at and not a.escalated_at and a.backup_email:
        times.append(a.escalate_at)
    return min(times)


def create(db: Session, run: Run, step: StepRun, node_id: str, config, *, tester_email: str | None) -> Approval:
    now = clock.now()
    approver = config.approver.strip().lower()
    backup = (config.backup or "").strip().lower() or None
    a = Approval(
        id=uuid.uuid4(),
        workspace_id=run.workspace_id,
        run_id=run.id,
        step_run_id=step.id,
        node_id=node_id,
        title=config.title[:300],
        details=config.details or "",
        approver_email=approver,
        backup_email=backup,
        status=ApprovalStatus.pending,
        remind_at=now + r if (r := _hours(config.remind_after_hours)) else None,
        escalate_at=now + e if (e := _hours(config.escalate_after_hours)) and backup else None,
        expires_at=now + timedelta(hours=config.expire_after_hours),
        is_test=run.is_test,
    )
    a.token_hash = security.hash_token(link_token(a.id, "approver"))
    a.backup_token_hash = security.hash_token(link_token(a.id, "backup")) if backup else None
    db.add(a)
    db.flush()
    _notify(db, a, run, who="approver", kind="request", tester_email=tester_email,
            slack_connection_id=config.slack_connection_id or None)  # fmt: skip
    return a


def tick(db: Session, a: Approval, run: Run, *, tester_email: str | None) -> None:
    """Called when the waiting run wakes: send a due reminder / escalation, or expire."""
    now = clock.now()
    if a.status != ApprovalStatus.pending:
        return
    if now >= a.expires_at:
        a.status = ApprovalStatus.expired
        a.decided_at = now
        return
    if a.remind_at and not a.reminded_at and now >= a.remind_at:
        a.reminded_at = now
        _notify(db, a, run, who="approver", kind="reminder", tester_email=tester_email)
    if a.escalate_at and not a.escalated_at and a.backup_email and now >= a.escalate_at:
        a.escalated_at = now
        _notify(db, a, run, who="backup", kind="escalation", tester_email=tester_email)


def output(a: Approval) -> dict:
    return {
        "decision": a.status.value,
        "approved": a.status == ApprovalStatus.approved,
        "decided_by": a.decided_by_email,
        "decided_via": a.decided_via,
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "comment": a.comment or "",
        "approver": a.approver_email,
        "approval_id": str(a.id),
    }


def _notify(db: Session, a: Approval, run: Run, *, who: str, kind: str, tester_email: str | None,
            slack_connection_id: str | None = None) -> None:  # fmt: skip
    wf = db.get(Workflow, run.workflow_id)
    to = a.backup_email if who == "backup" else a.approver_email
    token = link_token(a.id, who)
    first = {"request": "", "reminder": "Reminder: ", "escalation": "Needs a decision: "}[kind]
    lines = []
    if kind == "escalation":
        lines.append(f"{a.approver_email} hasn't decided yet, so this has been passed to you as the backup approver.")
    if kind == "reminder":
        lines.append("This is still waiting for your decision.")
    if a.details:
        lines.append(a.details)
    deadline = a.expires_at.astimezone(_ist()).strftime("%d %b %Y, %I:%M %p IST").replace(" 0", " ")
    lines.append(f"From the “{wf.name if wf else 'FlowPilot'}” workflow (run {run.short_id}). "
                 f"Please decide by {deadline}. The link opens a page where you confirm; you can add a comment.")  # fmt: skip
    subject = f"{first}{a.title}"
    if run.is_test:
        if not tester_email:
            return
        lines.insert(0, f"This is a test run: in a live run this would go to {to}.")
        to, subject = tester_email, f"[TEST] {subject}"
    if not run.is_test:
        from app.services import notifications

        uid = notifications.member_by_email(db, a.workspace_id, to)
        if uid:
            notifications.notify(db, [uid], workspace_id=a.workspace_id, kind="approval_requested", title=subject,
                                 body=a.details or None, link="/approvals")  # fmt: skip
    msg = email.button_email(to, subject, lines, "Approve", _link(token) + "?decision=approved",
                             extra_buttons=[("Reject", _link(token) + "?decision=rejected")])  # fmt: skip
    _after_commit(db, lambda: email.queue(msg))
    if slack_connection_id and not run.is_test:
        text = f"*Approval needed:* {a.title}\n{a.details}\nAsked of {a.approver_email}. Decide here: {_link(token)}"
        _after_commit(db, lambda: _slack_quietly(slack_connection_id, str(a.workspace_id), text))


def _slack_quietly(connection_id: str, workspace_id: str, text: str) -> None:
    from app.db.session import SessionLocal
    from app.services import slack

    try:
        with SessionLocal() as db:
            slack.post_with(db, connection_id, workspace_id, text)
    except Exception:  # noqa: BLE001 - the email already carries the request; Slack is a courtesy copy
        log.warning("Couldn't post approval request to Slack", exc_info=True)


def _ist():
    from zoneinfo import ZoneInfo

    return ZoneInfo("Asia/Kolkata")


def _after_commit(db: Session, fn) -> None:
    from sqlalchemy import event

    @event.listens_for(db, "after_commit", once=True)
    def _run(_session):  # noqa: ANN001
        fn()


def for_step(db: Session, step: StepRun) -> Approval | None:
    return db.scalar(select(Approval).where(Approval.step_run_id == step.id))
