import uuid

from fastapi import APIRouter, Request, status
from pydantic import BaseModel

from app.api.deps import DB, Admin, VerifiedUser, Viewer, client_ip
from app.core import ratelimit
from app.core.errors import AppError
from app.models import Connection, Role
from app.schemas.account import MemberOut, WorkspaceCreateIn, WorkspaceOut, WorkspaceUpdateIn
from app.services import account, audit

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def create_workspace(body: WorkspaceCreateIn, request: Request, user: VerifiedUser, db: DB) -> WorkspaceOut:
    """Create a workspace; the creator becomes its admin. Used by onboarding and the workspace switcher."""
    ratelimit.hit(f"ws:create:{user.id}", limit=20, window_seconds=3600)
    ws = account.create_workspace(db, user, body, client_ip(request))
    db.commit()
    return account.workspace_out(ws, Role.admin)


@router.get("/{workspace_id}", response_model=WorkspaceOut)
def get_workspace(access: Viewer) -> WorkspaceOut:
    return account.workspace_out(access.workspace, access.role)


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
def update_workspace(body: WorkspaceUpdateIn, request: Request, access: Admin, db: DB) -> WorkspaceOut:
    ws = account.update_workspace(db, access.workspace, access.user, body, client_ip(request))
    db.commit()
    return account.workspace_out(ws, access.role)


@router.get("/{workspace_id}/members", response_model=list[MemberOut])
def list_members(access: Viewer, db: DB) -> list[MemberOut]:
    return account.list_members(db, access.workspace)


class AlertSettings(BaseModel):
    email_admins: bool = True
    slack_connection_id: uuid.UUID | None = None
    weekly_summary: bool = True  # a Monday-morning email to admins


@router.get("/{workspace_id}/alerts", response_model=AlertSettings)
def get_alerts(access: Viewer) -> AlertSettings:
    return AlertSettings(**(access.workspace.alert_settings or {}))


@router.put("/{workspace_id}/alerts", response_model=AlertSettings)
def set_alerts(body: AlertSettings, request: Request, access: Admin, db: DB) -> AlertSettings:
    """Where failure alerts go: the admins' email and/or a connected Slack channel."""
    if body.slack_connection_id:
        c = db.get(Connection, body.slack_connection_id)
        if c is None or c.workspace_id != access.workspace.id or c.provider != "slack":
            raise AppError("Choose a Slack channel connected to this workspace.", code="bad_slack_connection")
    if not body.email_admins and not body.slack_connection_id:
        raise AppError("Keep at least one way of hearing about failures.", code="no_alert_channel")
    data = body.model_dump(mode="json")
    access.workspace.alert_settings = data
    audit.record(db, "workspace.alerts_changed", actor_id=access.user.id, workspace_id=access.workspace.id,
                 object_type="workspace", object_id=access.workspace.id, summary=data, ip=client_ip(request))  # fmt: skip
    db.commit()
    return body


@router.get("/{workspace_id}/usage")
def get_usage(access: Viewer, db: DB) -> dict:
    """This month's meters against the plan's limits, runs per day, and the plans to choose from."""
    from app.services import plans

    return plans.usage(db, access.workspace)


class PlanIn(BaseModel):
    plan: str


@router.put("/{workspace_id}/plan")
def set_plan(body: PlanIn, request: Request, access: Admin, db: DB) -> dict:
    """Switch plan directly. With Razorpay set up, paid plans are bought through billing/orders instead, and
    this only moves a workspace down to Starter. Every change is in the audit log."""
    from app.models import Plan
    from app.services import plans

    try:
        plan = Plan(body.plan)
    except ValueError as exc:
        raise AppError("Unknown plan.", code="bad_plan") from exc
    plans.change_plan(db, access.workspace, plan, access.user, ip=client_ip(request))
    db.commit()
    return plans.usage(db, access.workspace)


@router.get("/{workspace_id}/getting-started")
def getting_started(access: Viewer, db: DB) -> dict:
    """The first-time checklist, ticked from what has really happened in this workspace."""
    from sqlalchemy import exists, func, select

    from app.models import Invitation, Membership, Run, RunStatus, Workflow

    ws = access.workspace

    def has(q) -> bool:
        return bool(db.scalar(select(exists(q))))

    members = db.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id == ws.id)) or 0
    steps = [
        {"key": "connect", "label": "Connect an app", "hint": "Google Sheets or a Slack channel, on Connections.",
         "link": "/connections", "done": has(select(Connection.id).where(Connection.workspace_id == ws.id,
                                                                          Connection.provider != "secret"))},
        {"key": "create", "label": "Create a workflow", "hint": "From a template, or describe it and let AI draft it.",
         "link": "/workflows?new=1", "done": has(select(Workflow.id).where(Workflow.workspace_id == ws.id))},
        {"key": "test", "label": "Test it", "hint": "A test run shows every step without sending anything real.",
         "link": "/workflows", "done": has(select(Run.id).where(Run.workspace_id == ws.id, Run.is_test.is_(True)))},
        {"key": "publish", "label": "Publish it", "hint": "Publishing switches the workflow on.",
         "link": "/workflows", "done": has(select(Workflow.id).where(Workflow.workspace_id == ws.id,
                                                                    Workflow.active_version_id.is_not(None)))},
        {"key": "live", "label": "See your first live run", "hint": "When a real event arrives, it shows up in Runs.",
         "link": "/runs", "done": has(select(Run.id).where(Run.workspace_id == ws.id, Run.is_test.is_(False),
                                                           Run.status == RunStatus.succeeded))},
        {"key": "team", "label": "Invite a teammate", "hint": "Viewers can watch runs and approve requests.",
         "link": "/team", "done": members > 1 or has(select(Invitation.id).where(Invitation.workspace_id == ws.id))},
    ]  # fmt: skip
    return {"steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps)}


@router.post("/{workspace_id}/weekly-summary/send")
def send_weekly_summary(access: Admin, db: DB) -> dict:
    """Send this week's summary to me now (to see what it looks like)."""
    from app.core import ratelimit
    from app.services import weekly

    ratelimit.hit(f"weekly-now:{access.user.id}", limit=5, window_seconds=3600)
    sent = weekly.send_for(db, access.workspace, [access.user.email], force=True)
    if not sent:
        raise AppError("Nothing happened in the last 7 days, so there's nothing to summarise yet.",
                       code="nothing_to_report")  # fmt: skip
    return {"sent_to": access.user.email}
