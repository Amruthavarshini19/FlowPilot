"""Starting runs (from any trigger), replaying, cancelling, and reading them back."""

import json
import uuid
from datetime import timedelta

from sqlalchemy import String, case, cast, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.engine import clock
from app.engine.graph import validate
from app.models import (
    TERMINAL_RUN_STATUSES,
    Run,
    RunStatus,
    StepRun,
    StepStatus,
    User,
    Workflow,
    WorkflowStatus,
    WorkflowVersion,
    Workspace,
)
from app.services import audit


def create_run(
    db: Session,
    wf: Workflow,
    *,
    trigger_type: str,
    input: dict,
    is_test: bool,
    definition: dict,
    version: WorkflowVersion | None,
    idempotency_key: str | None = None,
    started_by: uuid.UUID | None = None,
    replay_of: Run | None = None,
) -> tuple[Run, bool]:
    """Create a queued run. Returns (run, created). A repeated idempotency key returns the first run."""
    if idempotency_key:
        existing = db.scalar(select(Run).where(Run.workflow_id == wf.id, Run.idempotency_key == idempotency_key))
        if existing:
            return existing, False
    if not is_test:
        from app.models import Workspace
        from app.services import plans

        plans.check_run(db, db.get(Workspace, wf.workspace_id))
    run = Run(
        workspace_id=wf.workspace_id,
        workflow_id=wf.id,
        version_id=version.id if version else None,
        version_number=version.number if version else None,
        definition=definition,
        trigger_type=trigger_type,
        is_test=is_test,
        idempotency_key=idempotency_key[:200] if idempotency_key else None,
        input=input,
        context={},
        frontier=[],
        status=RunStatus.queued,
        started_by_id=started_by,
        replay_of_id=replay_of.id if replay_of else None,
        next_wake_at=clock.now() + timedelta(seconds=60),  # the sweeper re-sends it if the queue lost it
    )
    try:
        with db.begin_nested():
            db.add(run)
    except IntegrityError:  # two copies of the same event arrived at the same moment
        existing = db.scalar(select(Run).where(Run.workflow_id == wf.id, Run.idempotency_key == idempotency_key))
        if existing is None:
            raise
        return existing, False
    return run, True


def enqueue(run: Run) -> None:
    """Hand the run to a worker. Call after the run has been committed."""
    from app.worker.tasks import advance_run

    advance_run.delay(str(run.id))


def test_run(db: Session, wf: Workflow, user: User, body: dict | None) -> Run:
    _, issues = validate(wf.draft_definition)
    if issues:
        raise AppError("Fix these before testing.", code="workflow_invalid",
                       details=[i.model_dump() for i in issues], status_code=422)  # fmt: skip
    payload = _test_payload(wf, body)
    run, _ = create_run(db, wf, trigger_type=wf.trigger_type or "manual", input=payload, is_test=True,
                        definition=wf.draft_definition, version=None, started_by=user.id)  # fmt: skip
    return run


def _test_payload(wf: Workflow, body: dict | None) -> dict:
    now = clock.now().isoformat()
    if body is not None:
        return {"body": body, "query": {}, "headers": {}, "method": "TEST", "received_at": now}
    if wf.sample_input:
        return {**wf.sample_input, "received_at": now}
    for n in wf.draft_definition.get("nodes", []):
        if n.get("type") == "trigger.manual":
            try:
                return {"body": json.loads(n.get("config", {}).get("sample_input") or "{}"), "received_at": now}
            except ValueError as exc:
                raise AppError("The sample data isn't valid JSON.", code="bad_sample") from exc
        if n.get("type") == "trigger.schedule":
            return {"scheduled_for": now, "body": {}}
    return {"body": {}, "received_at": now}


def run_now(db: Session, wf: Workflow, user: User, body: dict | None) -> Run:
    """Start a live run of the published version (manual-trigger workflows)."""
    if wf.status != WorkflowStatus.active or wf.active_version_id is None:
        raise Conflict("Publish and switch the workflow on first.", code="not_active")
    version = db.get(WorkflowVersion, wf.active_version_id)
    payload = {"body": body or {}, "received_at": clock.now().isoformat(), "started_by": user.email}
    run, _ = create_run(db, wf, trigger_type="manual", input=payload, is_test=False,
                        definition=version.definition, version=version, started_by=user.id)  # fmt: skip
    return run


def replay(db: Session, run: Run, user: User, ip: str | None = None) -> Run:
    """Run again with the same input, on the workflow as it is now (research: fix, then replay)."""
    wf = db.get(Workflow, run.workflow_id)
    if run.is_test or wf.active_version_id is None:
        definition, version, is_test = wf.draft_definition, None, True
    else:
        version = db.get(WorkflowVersion, wf.active_version_id)
        definition, is_test = version.definition, False
    new, _ = create_run(db, wf, trigger_type=run.trigger_type, input=run.input, is_test=is_test,
                        definition=definition, version=version, started_by=user.id, replay_of=run)  # fmt: skip
    run.needs_attention = False
    audit.record(db, "run.replayed", actor_id=user.id, workspace_id=run.workspace_id, object_type="run",
                 object_id=run.id, summary={"new_run": str(new.id)}, ip=ip)  # fmt: skip
    return new


def cancel(db: Session, run: Run, user: User) -> None:
    if run.status in TERMINAL_RUN_STATUSES:
        raise Conflict("This run has already finished.", code="run_finished")
    run.status = RunStatus.cancelled
    run.finished_at = clock.now()
    run.next_wake_at = None
    for s in run.steps:
        if s.status in (StepStatus.waiting, StepStatus.retrying, StepStatus.running):
            s.status = StepStatus.cancelled
            s.finished_at = run.finished_at
    from app.models import Approval, ApprovalStatus

    for a in db.scalars(select(Approval).where(Approval.run_id == run.id, Approval.status == ApprovalStatus.pending)):
        a.status = ApprovalStatus.cancelled  # its links now show "no longer needed"
        a.decided_at = run.finished_at
    audit.record(db, "run.cancelled", actor_id=user.id, workspace_id=run.workspace_id, object_type="run",
                 object_id=run.id)  # fmt: skip


def get_run(db: Session, workspace: Workspace, run_id: str) -> Run:
    """Find a run by its UUID or its short id (run_1A2B3C4D)."""
    run = None
    if run_id.lower().startswith("run_"):
        prefix = run_id[4:].lower()
        if len(prefix) == 8 and all(c in "0123456789abcdef" for c in prefix):
            run = db.scalar(
                select(Run).where(
                    Run.workspace_id == workspace.id,
                    func.replace(cast(Run.id, String), "-", "").like(f"{prefix}%"),
                )
            )
    else:
        try:
            run = db.get(Run, uuid.UUID(run_id))
        except ValueError:
            run = None
    if run is None or run.workspace_id != workspace.id:
        raise NotFound("Run not found.")
    return run


# ---- Reading runs ---------------------------------------------------------------------


def run_summary(run: Run, workflow_name: str) -> dict:
    duration = None
    if run.started_at and run.finished_at:
        duration = int((run.finished_at - run.started_at).total_seconds() * 1000)
    return {
        "id": run.id,
        "short_id": run.short_id,
        "workflow_id": run.workflow_id,
        "workflow_name": workflow_name,
        "status": run.status,
        "trigger_type": run.trigger_type,
        "is_test": run.is_test,
        "version": run.version_number,
        "needs_attention": run.needs_attention,
        "attention_reason": run.attention_reason,
        "error": run.error,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "duration_ms": duration,
        "next_wake_at": run.next_wake_at if run.status in (RunStatus.waiting, RunStatus.retrying) else None,
        "replay_of": ("run_" + run.replay_of_id.hex[:8].upper()) if run.replay_of_id else None,
    }


def run_detail(db: Session, run: Run) -> dict:
    wf = db.get(Workflow, run.workflow_id)
    steps = db.scalars(select(StepRun).where(StepRun.run_id == run.id).order_by(StepRun.sequence)).all()
    return {
        **run_summary(run, wf.name if wf else ""),
        "input": run.input,
        "definition": run.definition,
        "explanation": run.explanation,
        "steps": [
            {
                "id": s.id,
                "node_id": s.node_id,
                "node_type": s.node_type,
                "name": s.node_name,
                "item_index": None if s.item_index < 0 else s.item_index,
                "status": s.status,
                "handle": s.handle,
                "input": s.input,
                "output": s.output,
                "error": s.error,
                "attempts": [
                    {
                        "number": a.number,
                        "status": a.status,
                        "error": a.error,
                        "wait_seconds": a.wait_seconds,
                        "started_at": a.started_at,
                        "finished_at": a.finished_at,
                    }  # fmt: skip
                    for a in s.attempt_log
                ],
                "next_attempt_at": s.next_attempt_at,
                "started_at": s.started_at,
                "finished_at": s.finished_at,
                "duration_ms": s.duration_ms,
            }
            for s in steps
        ],
    }


def list_runs(
    db: Session,
    workspace: Workspace,
    *,
    status: str | None,
    workflow_id: uuid.UUID | None,
    attention: bool | None,
    include_tests: bool,
    before: str | None,
    limit: int,
) -> dict:
    q = (
        select(Run, Workflow.name)
        .join(Workflow, Workflow.id == Run.workflow_id)
        .where(Run.workspace_id == workspace.id)
        .order_by(Run.created_at.desc(), Run.id.desc())
    )
    if status == "failed":
        q = q.where(Run.status.in_([RunStatus.failed, RunStatus.unknown, RunStatus.timed_out]))
    elif status == "active":
        q = q.where(Run.status.in_([RunStatus.queued, RunStatus.running, RunStatus.waiting, RunStatus.retrying]))
    elif status:
        q = q.where(Run.status == status)
    if workflow_id:
        q = q.where(Run.workflow_id == workflow_id)
    if attention:
        q = q.where(Run.needs_attention.is_(True))
    if not include_tests:
        q = q.where(Run.is_test.is_(False))
    if before:
        pivot = db.get(Run, uuid.UUID(before))
        if pivot:
            q = q.where(Run.created_at < pivot.created_at)
    rows = db.execute(q.limit(limit + 1)).all()
    items = [run_summary(r, name) for r, name in rows[:limit]]
    return {"items": items, "next_before": str(rows[limit - 1][0].id) if len(rows) > limit else None}


def counts(db: Session, workspace: Workspace) -> dict:
    row = db.execute(
        select(
            func.sum(case((Run.needs_attention, 1), else_=0)),
            func.sum(case((Run.status.in_([RunStatus.failed, RunStatus.unknown, RunStatus.timed_out]), 1), else_=0)),
        ).where(Run.workspace_id == workspace.id, Run.is_test.is_(False))
    ).one()
    return {"needs_attention": int(row[0] or 0), "failed": int(row[1] or 0)}
