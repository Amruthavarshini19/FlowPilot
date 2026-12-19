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
