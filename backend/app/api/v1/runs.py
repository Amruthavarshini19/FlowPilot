import uuid
from datetime import timedelta

from fastapi import APIRouter, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select

from app.api.deps import DB, Editor, Viewer, client_ip
from app.engine import clock, templating
from app.models import Run, RunStatus, Workflow, WorkflowStatus
from app.services import runs as run_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["runs"])


@router.get("/runs")
def list_runs(
    access: Viewer,
    db: DB,
    status: str | None = None,
    workflow_id: uuid.UUID | None = None,
    attention: bool | None = None,
    include_tests: bool = True,
    before: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    return run_service.list_runs(db, access.workspace, status=status, workflow_id=workflow_id, attention=attention,
                                 include_tests=include_tests, before=before, limit=limit)  # fmt: skip


@router.get("/runs/counts")
def run_counts(access: Viewer, db: DB) -> dict:
    return run_service.counts(db, access.workspace)


@router.get("/runs/{run_id}")
def get_run(run_id: str, access: Viewer, db: DB) -> dict:
    return run_service.run_detail(db, run_service.get_run(db, access.workspace, run_id))


@router.post("/runs/{run_id}/replay", status_code=status.HTTP_202_ACCEPTED)
def replay(run_id: str, request: Request, access: Editor, db: DB) -> dict:
    """Run again with the same input on the current version, e.g. after fixing the cause."""
    run = run_service.get_run(db, access.workspace, run_id)
    new = run_service.replay(db, run, access.user, ip=client_ip(request))
    db.commit()
    run_service.enqueue(new)
    return run_service.run_summary(new, "")


class BulkIn(BaseModel):
    run_ids: list[str] = Field(min_length=1, max_length=100)


@router.post("/runs/replay", status_code=status.HTTP_202_ACCEPTED)
def replay_many(body: BulkIn, request: Request, access: Editor, db: DB) -> dict:
    new_runs = []
    for rid in body.run_ids:
        run = run_service.get_run(db, access.workspace, rid)
        new_runs.append(run_service.replay(db, run, access.user, ip=client_ip(request)))
    db.commit()
    for r in new_runs:
        run_service.enqueue(r)
    return {"started": [r.short_id for r in new_runs]}


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, access: Editor, db: DB) -> dict:
    run = run_service.get_run(db, access.workspace, run_id)
    run_service.cancel(db, run, access.user)
    db.commit()
    return run_service.run_detail(db, run)


@router.post("/runs/{run_id}/dismiss")
def dismiss(run_id: str, access: Editor, db: DB) -> dict:
    """Take a run off the Needs attention list without replaying it (e.g. handled by hand)."""
    run = run_service.get_run(db, access.workspace, run_id)
    run.needs_attention = False
    db.commit()
    return run_service.run_detail(db, run)


# ---- Dashboard ------------------------------------------------------------------------


@router.get("/stats")
def stats(access: Viewer, db: DB, days: int = Query(default=7, ge=1, le=90)) -> dict:
    days = 30 if days > 7 else 7  # the dashboard offers 7 or 30 days
    ws = access.workspace
    now = clock.now()
    since = now - timedelta(days=days)
    prev_since = since - timedelta(days=days)
    live = (Run.workspace_id == ws.id) & Run.is_test.is_(False)
    bad = [RunStatus.failed, RunStatus.unknown, RunStatus.timed_out]

    def window(start, end):
        row = db.execute(
            select(
                func.count(),
                func.sum(case((Run.status == RunStatus.succeeded, 1), else_=0)),
                func.sum(case((Run.status.in_(bad), 1), else_=0)),
            ).where(live, Run.created_at >= start, Run.created_at < end)
        ).one()
        total, ok, failed = int(row[0] or 0), int(row[1] or 0), int(row[2] or 0)
        finished = ok + failed
        return {"total": total, "succeeded": ok, "failed": failed,
                "success_rate": round(100 * ok / finished, 1) if finished else None}  # fmt: skip

    current, previous = window(since, now + timedelta(seconds=1)), window(prev_since, since)

    # Runs per day, by Indian date.
    day = func.date(func.timezone("Asia/Kolkata", Run.created_at))
    rows = db.execute(
        select(day, func.count(), func.sum(case((Run.status.in_(bad), 1), else_=0)))
        .where(live, Run.created_at >= since)
        .group_by(day)
    ).all()
    by_day = {r[0]: (int(r[1]), int(r[2] or 0)) for r in rows}
    series = []
    for i in range(days - 1, -1, -1):
        d = (now - timedelta(days=i)).astimezone(templating.IST).date()
        total, failed = by_day.get(d, (0, 0))
        series.append({"date": d.isoformat(), "label": d.strftime("%d %b"), "runs": total, "failed": failed})

    attention = db.execute(
        select(Run, Workflow.name).join(Workflow, Workflow.id == Run.workflow_id)
        .where(live, Run.needs_attention.is_(True)).order_by(Run.created_at.desc()).limit(5)
    ).all()  # fmt: skip
    attention_total = db.scalar(select(func.count()).where(live, Run.needs_attention.is_(True))) or 0
    recent = db.execute(
        select(Run, Workflow.name).join(Workflow, Workflow.id == Run.workflow_id)
        .where(Run.workspace_id == ws.id).order_by(Run.created_at.desc()).limit(6)
    ).all()  # fmt: skip
    active_workflows = db.scalar(
        select(func.count()).where(Workflow.workspace_id == ws.id, Workflow.status == WorkflowStatus.active)
    )
    total_workflows = db.scalar(select(func.count()).where(Workflow.workspace_id == ws.id))

    # How long finished live runs took (start to finish, waits included), median and 95th percentile.
    secs = func.extract("epoch", Run.finished_at - Run.started_at)
    p50, p95 = db.execute(
        select(func.percentile_cont(0.5).within_group(secs), func.percentile_cont(0.95).within_group(secs))
        .where(live, Run.created_at >= since, Run.finished_at.is_not(None), Run.started_at.is_not(None))
    ).one()  # fmt: skip

    # Per workflow: the busiest ones in the window, with their own success rate and typical duration.
    per = db.execute(
        select(Workflow.id, Workflow.name, Workflow.status, func.count(Run.id),
               func.sum(case((Run.status == RunStatus.succeeded, 1), else_=0)),
               func.sum(case((Run.status.in_(bad), 1), else_=0)),
               func.percentile_cont(0.5).within_group(secs), func.max(Run.created_at))
        .join(Run, Run.workflow_id == Workflow.id)
        .where(live, Run.created_at >= since)
        .group_by(Workflow.id, Workflow.name, Workflow.status)
        .order_by(func.count(Run.id).desc()).limit(8)
    ).all()  # fmt: skip
    by_workflow = []
    for wid, name, wstatus, n, ok, failed, med, last in per:
        ok, failed = int(ok or 0), int(failed or 0)
        by_workflow.append({"id": str(wid), "name": name, "status": wstatus.value, "runs": int(n), "succeeded": ok,
                            "failed": failed, "success_rate": round(100 * ok / (ok + failed), 1) if ok + failed else None,
                            "median_seconds": round(float(med), 1) if med is not None else None,
                            "last_run_at": last})  # fmt: skip

    from app.models import AiCall

    ai_calls = db.scalar(select(func.count()).select_from(AiCall).where(
        AiCall.workspace_id == ws.id, AiCall.created_at >= since, AiCall.status == "ok")) or 0  # fmt: skip
    from app.services.impact import impact

    return {
        "impact": impact(db, ws.id, since),
        "duration": {
            "median_seconds": round(float(p50), 1) if p50 is not None else None,
            "p95_seconds": round(float(p95), 1) if p95 is not None else None,
        },
        "by_workflow": by_workflow,
        "ai_calls": int(ai_calls),
        "days": days,
        "runs": current,
        "previous": previous,
        "needs_attention": int(attention_total),
        "active_workflows": int(active_workflows or 0),
        "total_workflows": int(total_workflows or 0),
        "series": series,
        "attention": [run_service.run_summary(r, n) for r, n in attention],
        "recent": [run_service.run_summary(r, n) for r, n in recent],
    }


_ = Run  # keep import used for type checkers
