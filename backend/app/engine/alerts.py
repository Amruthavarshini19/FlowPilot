"""Tell people quickly when something needs attention (research doc §5 Alerts: fast, no spam)."""

import logging
import uuid

from app.core.config import get_settings
from app.core.redis import get_redis
from app.db.session import SessionLocal
from app.engine.executor import admin_emails
from app.models import Run, Workflow, Workspace
from app.services import email, slack

log = logging.getLogger(__name__)

COOLDOWN_SECONDS = 600  # at most one alert per workflow every 10 minutes


def send_run_alert(run_id: str) -> bool:
    with SessionLocal() as db:
        run = db.get(Run, uuid.UUID(run_id))
        if run is None or run.is_test or not run.needs_attention:
            return False
        wf = db.get(Workflow, run.workflow_id)
        ws = db.get(Workspace, run.workspace_id)
        if wf is not None:
            from app.models import Role
            from app.services import notifications

            what = {"failed": "failed", "unknown": "has an unknown outcome"}.get(run.status.value, "needs attention")
            users = notifications.member_ids(db, run.workspace_id, roles=(Role.admin,))
            if wf.created_by_id:
                users.append(wf.created_by_id)
            notifications.notify(db, users, workspace_id=run.workspace_id, kind="run_failed",
                                 title=f"“{wf.name}” {what}", body=run.attention_reason, link=f"/runs/{run.short_id}",
                                 group_key=f"run_failed:{wf.id}")  # fmt: skip
            db.commit()
        settings = (ws.alert_settings if ws else None) or {}
        recipients = admin_emails(db, run.workspace_id) if settings.get("email_admins", True) else []
        slack_id = settings.get("slack_connection_id")
        if (not recipients and not slack_id) or wf is None:
            return False
        # Cooldown per workflow: a burst of failures sends one email, not fifty.
        # (A retry of this same alert after a mail error is still allowed through.)
        key = f"alert-cooldown:{wf.id}"
        r = get_redis()
        if not r.set(key, run_id, nx=True, ex=COOLDOWN_SECONDS) and r.get(key) != run_id:
            log.info("Alert for run %s suppressed by cooldown", run.short_id)
            return False
        link = f"{get_settings().frontend_url.rstrip('/')}/runs/{run.short_id}"
        status = {"failed": "failed", "unknown": "has an unknown outcome", "succeeded": "finished with problems"}
        what = status.get(run.status.value, run.status.value)
        error = run.error or {}
        body = (
            f"“{wf.name}” {what} ({run.short_id}).\n\n"
            f"What happened: {run.attention_reason or error.get('message', 'See the run for details.')}\n"
            + (f"Error code: {error['code']}\n" if error.get("code") else "")
            + f"\nOpen the run to see every step, fix the cause and replay it:\n{link}\n\n"
            "You're getting this because you're an admin of this FlowPilot workspace. "
            "Further alerts for this workflow are paused for 10 minutes."
        )
        msg = email.OutgoingEmail(to=", ".join(recipients), subject=f"Needs attention: {wf.name} {what}",
                                  text=body) if recipients else None  # fmt: skip
        if slack_id:
            reason = run.attention_reason or error.get("message", "See the run for details.")
            text = f":warning: *{wf.name}* {what} ({run.short_id}).\n{reason}\n<{link}|Open the run>"
            try:
                slack.post_with(db, slack_id, run.workspace_id, text)
            except Exception:  # noqa: BLE001 - email still goes out; a broken Slack link is flagged on Connections
                log.warning("Slack alert for run %s failed", run.short_id, exc_info=True)
    if msg:
        email.deliver(msg)
    return True
