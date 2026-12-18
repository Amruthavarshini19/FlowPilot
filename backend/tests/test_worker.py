from app.worker.celery_app import celery_app
from app.worker.tasks import ping


def test_ping_task_runs_eagerly():
    celery_app.conf.task_always_eager = True
    try:
        assert ping.delay().get(timeout=5) == "pong"
    finally:
        celery_app.conf.task_always_eager = False


def test_worker_is_configured_not_to_lose_jobs():
    conf = celery_app.conf
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1
