"""Celery application: the job queue that runs workflows in the background.

Reliability settings matter more than speed here:
- acks_late + reject_on_worker_lost: a job is only removed from the queue once it
  has finished, so a worker crash or restart puts it back instead of losing it.
- prefetch_multiplier=1: a busy worker doesn't hoard jobs other workers could run.
"""

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("flowpilot", broker=settings.redis_url, backend=settings.redis_url, include=["app.worker.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=3600,
    timezone="Asia/Kolkata",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    # The sweeper wakes delays and retries, recovers lost runs and fires scheduled workflows.
    beat_schedule={
        "engine-sweep": {"task": "engine.sweep", "schedule": 5.0},
        # Run data is kept as long as the workspace's plan says (7/30/90 days).
        "plans-retention": {"task": "plans.retention", "schedule": 6 * 3600.0},
        # Paid plan periods that ended go back to Starter; admins are reminded 3 days before.
        "billing-expire": {"task": "billing.expire", "schedule": 3600.0},
        # Monday 9:05 AM IST: the weekly summary email to admins.
        "weekly-summary": {"task": "reports.weekly", "schedule": crontab(minute=5, hour=9, day_of_week=1)},
    },
    task_routes={"engine.sweep": {"queue": "celery"}},
)
