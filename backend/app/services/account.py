"""Profiles, workspaces and members."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Membership, MembershipStatus, Role, User, Workspace
from app.schemas.account import (
    MemberOut,
    MeOut,
    UserOut,
    WorkspaceCreateIn,
    WorkspaceOut,
    WorkspaceSummary,
    WorkspaceUpdateIn,
)
from app.services import audit


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        name=user.name,
        email_verified=user.is_verified,
        timezone=user.timezone,
        auth_provider=user.auth_provider,
        created_at=user.created_at,
    )


def me_payload(db: Session, user: User) -> MeOut:
    rows = db.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id, Membership.status == MembershipStatus.active)
        .order_by(Workspace.created_at)
    ).all()
    db.refresh(user)
    return MeOut(
        user=user_out(user),
        workspaces=[WorkspaceSummary(id=w.id, name=w.name, plan=w.plan, role=role) for w, role in rows],
    )


def workspace_out(ws: Workspace, role: Role) -> WorkspaceOut:
    return WorkspaceOut(
        id=ws.id,
        name=ws.name,
        plan=ws.plan,
        timezone=ws.timezone,
        team_size=ws.team_size,
        goals=list(ws.goals or []),
        apps=list(ws.apps or []),
        gstin=ws.gstin,
        billing_address=ws.billing_address,
        created_at=ws.created_at,
        role=role,
    )


def create_workspace(db: Session, user: User, body: WorkspaceCreateIn, ip: str | None) -> Workspace:
    ws = Workspace(
        name=body.name,
        team_size=body.team_size,
        goals=list(dict.fromkeys(body.goals)),
        apps=list(dict.fromkeys(body.apps)),
        timezone=user.timezone,
        created_by_id=user.id,
    )
    db.add(ws)
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=user.id, role=Role.admin))
    audit.record(
        db, "workspace.created", actor_id=user.id, workspace_id=ws.id, object_type="workspace",
        object_id=ws.id, summary={"name": ws.name}, ip=ip,
    )  # fmt: skip
    return ws


def update_workspace(db: Session, ws: Workspace, user: User, body: WorkspaceUpdateIn, ip: str | None) -> Workspace:
    changes: dict[str, dict] = {}
    for field in body.model_fields_set:
        value = getattr(body, field)
        if field == "gstin" and value == "":
            value = None
        if field in ("name", "timezone") and value is None:
            continue  # required fields can't be cleared
        old = getattr(ws, field)
        if old != value:
            changes[field] = {"from": old, "to": value}
            setattr(ws, field, value)
    if changes:
        audit.record(
            db, "workspace.updated", actor_id=user.id, workspace_id=ws.id, object_type="workspace",
            object_id=ws.id, summary=changes, ip=ip,
        )  # fmt: skip
    return ws


def list_members(db: Session, ws: Workspace) -> list[MemberOut]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == ws.id)
        .order_by(Membership.created_at)
    ).all()
    return [
        MemberOut(user_id=u.id, name=u.name, email=u.email, role=m.role, status=m.status, joined_at=m.created_at)
        for m, u in rows
    ]
