import smtplib

from app.services import email
from app.worker.celery_app import celery_app


@celery_app.task(name="system.ping")
def ping() -> str:
    """Smoke test that a worker is consuming the queue."""
    return "pong"


@celery_app.task(
    name="email.send",
    autoretry_for=(smtplib.SMTPException, ConnectionError, TimeoutError, OSError),
    retry_backoff=30,  # 30s, 60s, 120s...
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def send_email(to: str, subject: str, text: str, html: str | None = None) -> None:
    email.deliver(email.OutgoingEmail(to=to, subject=subject, text=text, html=html))


@celery_app.task(name="engine.advance", soft_time_limit=840, time_limit=900)
def advance_run(run_id: str) -> None:
    """Move one run forward. Safe to call repeatedly; a Redis lock keeps it to one worker at a time."""
    from app.engine.executor import advance

    advance(run_id)


@celery_app.task(name="engine.sweep", ignore_result=True)
def sweep() -> dict:
    from app.engine.sweeper import sweep as do_sweep

    return do_sweep()


@celery_app.task(
    name="engine.alert",
    autoretry_for=(smtplib.SMTPException, ConnectionError, TimeoutError, OSError),
    retry_backoff=30,
    max_retries=5,
)
def send_run_alert(run_id: str) -> bool:
    from app.engine.alerts import send_run_alert as do_send

    return do_send(run_id)


@celery_app.task(name="plans.usage_notice", ignore_result=True)
def usage_notice(workspace_id: str, meter: str, level: str, used: int, limit: int) -> None:
    """Tell a workspace's admins that a meter passed 80% or is full."""
    import uuid
    from zoneinfo import ZoneInfo

    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.engine.executor import admin_emails
    from app.models import Workspace
    from app.services import plans

    with SessionLocal() as db:
        ws = db.get(Workspace, uuid.UUID(workspace_id))
        if ws is None:
            return
        p = plans.spec(ws)
        to = admin_emails(db, ws.id)
        month = plans.period(ws)[0].astimezone(ZoneInfo(ws.timezone or "Asia/Kolkata"))
        month = month.strftime("%B")
        name = ws.name
        from app.models import Role
        from app.services import notifications

        what_ = {"runs": "runs", "ai_calls": "AI calls", "active_workflows": "active workflows", "seats": "seats"}[
            meter
        ]
        title = (f"All {limit:,} {what_} for {month} are used" if level == "full"
                 else f"{round(used * 100 / limit)}% of this month's {what_} used")  # fmt: skip
        notifications.notify(db, notifications.member_ids(db, ws.id, roles=(Role.admin,)), workspace_id=ws.id,
                             kind="usage", title=title, body=f"{used:,} of {limit:,} on the {p.label} plan.",
                             link="/billing", group_key=f"usage:{meter}:{level}:{month}")  # fmt: skip
        db.commit()
    if not to:
        return
    what = {"runs": "runs", "ai_calls": "AI calls", "active_workflows": "active workflows", "seats": "seats"}[meter]
    if level == "full":
        subject = f"{name}: all {limit:,} {what} for {month} are used"
        first = (f"{name} has used all {limit:,} {what} on the {p.label} plan for {month}. New live runs are "
                 "refused until next month or until the plan is changed; nothing already running was stopped.")  # fmt: skip
    else:
        subject = f"{name} has used {round(used * 100 / limit)}% of its {what} for {month}"
        first = (f"{name} has used {used:,} of {limit:,} {what} on the {p.label} plan for {month}. "
                 "When they run out, new live runs are refused until next month.")  # fmt: skip
    link = f"{get_settings().frontend_url.rstrip('/')}/billing"
    msg = email.button_email(", ".join(to), subject, [first, "You'll get one more email if they run out."
                                                      if level != "full" else "Test runs still work."],
                             "See usage", link)  # fmt: skip
    email.deliver(msg)


@celery_app.task(name="plans.retention", ignore_result=True)
def retention() -> int:
    from app.db.session import SessionLocal
    from app.services import plans

    with SessionLocal() as db:
        return plans.apply_retention(db)


@celery_app.task(name="reports.weekly", ignore_result=True)
def weekly_summaries() -> int:
    from app.db.session import SessionLocal
    from app.services import weekly

    with SessionLocal() as db:
        return weekly.send_all(db)


@celery_app.task(name="billing.expire", ignore_result=True)
def billing_expire() -> dict:
    """Hourly: end paid periods that are over (back to Starter) and remind admins 3 days before."""
    from app.db.session import SessionLocal
    from app.services import billing

    with SessionLocal() as db:
        out = billing.expire_and_remind(db)
        db.commit()
        return out
