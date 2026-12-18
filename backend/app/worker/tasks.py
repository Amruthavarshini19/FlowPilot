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
