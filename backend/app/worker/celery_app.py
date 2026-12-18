"""Celery application: the job queue that runs workflows in the background.

Reliability settings matter more than speed here:
- acks_late + reject_on_worker_lost: a job is only removed from the queue once it
  has finished, so a worker crash or restart puts it back instead of losing it.
- prefetch_multiplier=1: a busy worker doesn't hoard jobs other workers could run.
"""

from celery import Celery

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
    # Schedules for "every Monday at 9 AM" style triggers are added in Phase 3.
    beat_schedule={},
)
