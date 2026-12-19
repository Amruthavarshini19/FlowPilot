"""The heartbeat that makes waits, retries and schedules durable.

Every few seconds (Celery beat) this:
  1. wakes runs whose delay or retry back-off has ended,
  2. re-queues runs that were queued or running but lost their worker (crash, restart, lost message),
  3. starts scheduled workflows that are due.
Because all of this state lives in PostgreSQL, nothing is lost when Redis or a worker restarts.
"""

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.engine import clock
from app.engine.graph import Graph
from app.engine.nodes import ScheduleConfig
from app.models import Run, RunStatus, Workflow, WorkflowStatus, WorkflowVersion
from app.services import plans
from app.services import runs as run_service

log = logging.getLogger(__name__)

# If a schedule was missed for longer than this (server was down), run it once now and move on;
# never fire a burst of missed runs (research doc §3.1: "caught up or skipped according to a setting").
CATCH_UP_LIMIT = timedelta(hours=6)


def due_run_ids(db: Session, limit: int = 200) -> list[str]:
    now = clock.now()
    rows = db.scalars(
        select(Run.id)
        .where(
            Run.status.in_([RunStatus.queued, RunStatus.waiting, RunStatus.retrying, RunStatus.running]),
            Run.next_wake_at.is_not(None),
            Run.next_wake_at <= now,
        )
        .order_by(Run.next_wake_at)
        .limit(limit)
    ).all()
    return [str(r) for r in rows]


def fire_schedules(db: Session) -> list[str]:
    """Start every scheduled workflow that is due. Returns the new run ids."""
    now = clock.now()
    started: list[str] = []
    due = db.scalars(
        select(Workflow)
        .where(
            Workflow.status == WorkflowStatus.active,
            Workflow.trigger_type == "schedule",
            Workflow.next_run_at.is_not(None),
            Workflow.next_run_at <= now,
        )
        .with_for_update(skip_locked=True)  # two beat processes can't fire the same schedule
    ).all()
    for wf in due:
        version = db.get(WorkflowVersion, wf.active_version_id)
        if version is None:
            continue
        slot = wf.next_run_at
        late = now - slot
        trigger = Graph.load(version.definition).trigger
        cfg = ScheduleConfig.model_validate(trigger.config)
        payload = {"scheduled_for": slot.isoformat(), "fired_at": now.isoformat(), "body": {}}
        if late > CATCH_UP_LIMIT:
            payload["note"] = f"Server was unavailable; this run catches up a slot missed by {late}."
        # The slot time is the idempotency key, so a slot can never produce two runs.
        try:
            run, created = run_service.create_run(
                db, wf, trigger_type="schedule", input=payload, is_test=False, definition=version.definition,
                version=version, idempotency_key=f"schedule:{slot.isoformat()}",
            )  # fmt: skip
        except plans.LimitReached as exc:  # the admins were emailed; the next slot tries again
            log.warning("Schedule %s skipped: %s", wf.id, exc.message)
            wf.next_run_at = cfg.next_after(now)
            continue
        wf.next_run_at = cfg.next_after(now)
        if created:
            started.append(str(run.id))
    db.commit()
    return started


HEALTH_EVERY = timedelta(hours=6)


def check_connections(db: Session) -> int:
    """Refresh each connection's login every few hours so expired ones are flagged before a run needs them."""
    from app.core.redis import get_redis
    from app.models import Connection, ConnectionStatus
    from app.services import google

    if not get_redis().set("connection-health-lock", "1", nx=True, ex=1800):
        return 0
    stale = db.scalars(select(Connection).where(
        Connection.status == ConnectionStatus.healthy,
        (Connection.last_checked_at.is_(None)) | (Connection.last_checked_at < clock.now() - HEALTH_EVERY),
    )).all()  # fmt: skip
    for conn in stale:
        google.check_health(db, conn)
    return len(stale)


def sweep() -> dict:
    from app.worker.tasks import advance_run

    with SessionLocal() as db:
        new_runs = fire_schedules(db)
        wake = due_run_ids(db)
        try:
            check_connections(db)
        except Exception:  # noqa: BLE001 - a health check problem must never stop runs
            log.exception("Connection health check failed")
    for run_id in new_runs + wake:
        advance_run.delay(run_id)
    if new_runs or wake:
        log.info("Sweeper: started %d scheduled run(s), woke %d run(s)", len(new_runs), len(wake))
    return {"scheduled": len(new_runs), "woken": len(wake)}
