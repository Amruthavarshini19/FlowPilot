"""Plans, usage metering and limits (research doc §5 "Limits and quotas", §8 Subscription/Usage).

Meters per workspace, per calendar month in the workspace's timezone:
  - runs: live runs started (test runs don't count; replays do, they do real work);
  - active workflows: published and switched on;
  - seats: members plus pending invitations;
  - AI calls (counted in services/ai).
Behaviour: admins get one email when a meter passes 80% and one when it's full. At the limit new live runs
are refused with a clear message (the sender's own retry can deliver them later), schedules skip and say why,
and nothing already running is stopped. Payments aren't connected, so an admin can switch plan directly.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict
from app.core.redis import get_redis
from app.models import (
    Invitation,
    Membership,
    MembershipStatus,
    Plan,
    Run,
    Workflow,
    WorkflowStatus,
    Workspace,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PlanSpec:
    key: Plan
    label: str
    price_paise: int  # per month, before GST
    runs: int
    active_workflows: int | None  # None = unlimited
    seats: int
    ai_calls: int
    retention_days: int


PLANS: dict[Plan, PlanSpec] = {
    Plan.starter: PlanSpec(Plan.starter, "Starter", 0, 100, 3, 2, 300, 7),
    Plan.pro: PlanSpec(Plan.pro, "Pro", 79_900, 10_000, None, 5, 5_000, 30),
    Plan.business: PlanSpec(Plan.business, "Business", 2_49_900, 1_00_000, None, 15, 25_000, 90),
}
GST_RATE = 0.18


def spec(ws: Workspace) -> PlanSpec:
    return PLANS.get(ws.plan, PLANS[Plan.starter])


def period(ws: Workspace, at: datetime | None = None) -> tuple[datetime, datetime]:
    """This calendar month in the workspace's timezone, as UTC instants [start, end)."""
    tz = ZoneInfo(ws.timezone or "Asia/Kolkata")
    local = (at or datetime.now(UTC)).astimezone(tz)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    return start.astimezone(UTC), end.astimezone(UTC)


def runs_used(db: Session, ws: Workspace) -> int:
    start, end = period(ws)
    return db.scalar(select(func.count()).select_from(Run).where(
        Run.workspace_id == ws.id, Run.is_test.is_(False), Run.created_at >= start, Run.created_at < end)) or 0  # fmt: skip


def active_workflows(db: Session, ws: Workspace) -> int:
    return db.scalar(select(func.count()).select_from(Workflow).where(
        Workflow.workspace_id == ws.id, Workflow.status == WorkflowStatus.active)) or 0  # fmt: skip


def seats_used(db: Session, ws: Workspace) -> int:
    members = db.scalar(select(func.count()).select_from(Membership).where(
        Membership.workspace_id == ws.id, Membership.status == MembershipStatus.active)) or 0  # fmt: skip
    pending = db.scalar(select(func.count()).select_from(Invitation).where(
        Invitation.workspace_id == ws.id, Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None),
        Invitation.expires_at > datetime.now(UTC))) or 0  # fmt: skip
    return members + pending


def _meter(used: int, limit: int | None) -> dict:
    pct = None if not limit else round(used * 100 / limit, 1)
    state = "ok" if limit is None or used < 0.8 * limit else "warning" if used < limit else "full"
    return {"used": used, "limit": limit, "percent": pct, "state": state}


def usage(db: Session, ws: Workspace) -> dict:
    from app.services import ai, billing

    p = spec(ws)
    start, end = period(ws)
    tz = ZoneInfo(ws.timezone or "Asia/Kolkata")
    day = func.date(func.timezone(ws.timezone or "Asia/Kolkata", Run.created_at))
    rows = db.execute(select(day, func.count()).where(
        Run.workspace_id == ws.id, Run.is_test.is_(False), Run.created_at >= start, Run.created_at < end)
        .group_by(day).order_by(day)).all()  # fmt: skip
    by_day = {str(d): n for d, n in rows}
    days, cur = [], start.astimezone(tz).date()
    while cur < end.astimezone(tz).date():
        days.append({"date": cur.isoformat(), "runs": by_day.get(cur.isoformat(), 0)})
        cur += timedelta(days=1)
    return {
        "plan": plan_info(p),
        "period": {"start": start, "end": end, "label": start.astimezone(tz).strftime("%B %Y")},
        "meters": {
            "runs": _meter(runs_used(db, ws), p.runs),
            "active_workflows": _meter(active_workflows(db, ws), p.active_workflows),
            "seats": _meter(seats_used(db, ws), p.seats),
            "ai_calls": _meter(ai.usage(db, ws)["used"], p.ai_calls),
        },
        "daily_runs": days,
        "plans": [plan_info(x) for x in PLANS.values()],
        "paid_until": ws.plan_paid_until,
        "payments": billing.status(),
    }


def plan_info(p: PlanSpec) -> dict:
    gst = round(p.price_paise * GST_RATE)
    return {"key": p.key.value, "label": p.label, "price_paise": p.price_paise, "gst_paise": gst,
            "total_paise": p.price_paise + gst, "runs": p.runs, "active_workflows": p.active_workflows,
            "seats": p.seats, "ai_calls": p.ai_calls, "retention_days": p.retention_days}  # fmt: skip


# ---- Enforcement -----------------------------------------------------------------------------


class LimitReached(AppError):
    status_code = 429
    code = "plan_limit"


def _month_key(ws: Workspace) -> str:
    return period(ws)[0].strftime("%Y%m")


def _notify_once(ws: Workspace, meter: str, level: str, used: int, limit: int) -> None:
    """One email to the admins per meter, level and month."""
    key = f"usage-notice:{ws.id}:{_month_key(ws)}:{meter}:{level}"
    try:
        if not get_redis().set(key, "1", nx=True, ex=40 * 24 * 3600):
            return
    except Exception:  # noqa: BLE001 - Redis down: better a missed notice than a failed run
        return
    from app.worker.tasks import usage_notice

    usage_notice.delay(str(ws.id), meter, level, used, limit)


def check_run(db: Session, ws: Workspace) -> None:
    """Called before a live run is created. Raises LimitReached when this month's runs are used up."""
    p = spec(ws)
    used = runs_used(db, ws)
    if used >= p.runs:
        _notify_once(ws, "runs", "full", used, p.runs)
        raise LimitReached(
            f"This workspace has used all {p.runs:,} runs on the {p.label} plan for "
            f"{period(ws)[0].astimezone(ZoneInfo(ws.timezone or 'Asia/Kolkata')).strftime('%B')}. "
            "The event was not started; send it again after the plan is changed or next month.",
            details={"meter": "runs", "used": used, "limit": p.runs},
        )
    if used + 1 >= 0.8 * p.runs:
        _notify_once(ws, "runs", "warning", used + 1, p.runs)


def check_activate(db: Session, ws: Workspace, wf: Workflow) -> None:
    """Called before a workflow is switched on (first publish, resume)."""
    p = spec(ws)
    if p.active_workflows is None or wf.status == WorkflowStatus.active:
        return
    n = active_workflows(db, ws)
    if n >= p.active_workflows:
        raise Conflict(
            f"The {p.label} plan allows {p.active_workflows} active workflows and {n} are on. "
            "Pause one, or change plan on the Usage & plan page.",
            code="plan_limit", details={"meter": "active_workflows", "used": n, "limit": p.active_workflows},
        )  # fmt: skip


def check_seat(db: Session, ws: Workspace) -> None:
    p = spec(ws)
    n = seats_used(db, ws)
    if n >= p.seats:
        raise Conflict(
            f"The {p.label} plan includes {p.seats} team members (including pending invitations) and all are "
            "used. Remove someone or cancel an invitation, or change plan.",
            code="plan_limit", details={"meter": "seats", "used": n, "limit": p.seats},
        )  # fmt: skip


def change_plan(db: Session, ws: Workspace, plan: Plan, user, ip: str | None = None) -> None:
    from app.services import audit, billing

    if plan != Plan.starter and billing.configured():
        raise AppError(f"Pay for {PLANS[plan].label} with Razorpay to switch to it.", code="payment_required",
                       status_code=402)  # fmt: skip
    old = ws.plan
    if old == plan:
        return
    ws.plan = plan
    ws.plan_paid_until = None
    audit.record(db, "workspace.plan_changed", actor_id=user.id, workspace_id=ws.id, object_type="workspace",
                 object_id=ws.id, summary={"from": old.value, "to": plan.value}, ip=ip)  # fmt: skip


# ---- Retention ------------------------------------------------------------------------------


def apply_retention(db: Session, batch: int = 500) -> int:
    """Delete finished runs older than each workspace's plan keeps them. Waiting runs are never touched."""
    from app.models import TERMINAL_RUN_STATUSES

    deleted = 0
    for ws in db.scalars(select(Workspace)):
        cutoff = datetime.now(UTC) - timedelta(days=spec(ws).retention_days)
        while True:
            ids = db.scalars(select(Run.id).where(
                Run.workspace_id == ws.id, Run.created_at < cutoff, Run.status.in_(TERMINAL_RUN_STATUSES))
                .limit(batch)).all()  # fmt: skip
            if not ids:
                break
            from sqlalchemy import delete, update

            db.execute(update(Run).where(Run.replay_of_id.in_(ids)).values(replay_of_id=None))
            db.execute(delete(Run).where(Run.id.in_(ids)))
            db.commit()
            deleted += len(ids)
    if deleted:
        log.info("Retention: deleted %d old runs", deleted)
    return deleted
