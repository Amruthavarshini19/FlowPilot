from app.worker.celery_app import celery_app


@celery_app.task(name="system.ping")
def ping() -> str:
    """Smoke test that a worker is consuming the queue."""
    return "pong"
