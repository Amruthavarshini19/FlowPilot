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
