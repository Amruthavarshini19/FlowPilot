"""Team: invitations, roles, removing and leaving (admins manage; anyone can leave)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field

from app.api.deps import DB, Admin, VerifiedUser, Viewer, client_ip
from app.core.errors import Forbidden
from app.models import Role
from app.schemas.account import Email, MemberOut, MeOut
from app.services import account, team

router = APIRouter(tags=["team"])


class InviteIn(BaseModel):
    email: Email
    role: Role = Role.editor


class RoleIn(BaseModel):
    role: Role


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    status: str
    created_at: object
    last_sent_at: object
    expires_at: object


class InvitePreviewOut(BaseModel):
    workspace_name: str
    email: str
    role: Role
    invited_by: str | None
    status: str
    has_account: bool


class AcceptOut(BaseModel):
    workspace_id: uuid.UUID
    me: MeOut


Token = Annotated[str, Field(min_length=20, max_length=200)]


@router.get("/workspaces/{workspace_id}/invitations", response_model=list[InvitationOut])
def list_invitations(access: Admin, db: DB) -> list[dict]:
    return team.list_invitations(db, access.workspace)


@router.post("/workspaces/{workspace_id}/invitations", response_model=InvitationOut, status_code=201)
def invite(body: InviteIn, request: Request, access: Admin, db: DB) -> dict:
    inv = team.invite(db, access.workspace, access.user, body.email, body.role, client_ip(request))
    db.commit()
    return team.invitation_out(inv)


@router.post("/workspaces/{workspace_id}/invitations/{invitation_id}/resend", response_model=InvitationOut)
def resend(invitation_id: uuid.UUID, request: Request, access: Admin, db: DB) -> dict:
    inv = team.resend(db, access.workspace, access.user, invitation_id, client_ip(request))
    db.commit()
    return team.invitation_out(inv)


@router.delete("/workspaces/{workspace_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke(invitation_id: uuid.UUID, request: Request, access: Admin, db: DB) -> None:
    team.revoke(db, access.workspace, access.user, invitation_id, client_ip(request))
    db.commit()


@router.patch("/workspaces/{workspace_id}/members/{user_id}", response_model=list[MemberOut])
def change_role(user_id: uuid.UUID, body: RoleIn, request: Request, access: Admin, db: DB) -> list[MemberOut]:
    team.change_role(db, access.workspace, access.user, user_id, body.role, client_ip(request))
    db.commit()
    return account.list_members(db, access.workspace)


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(user_id: uuid.UUID, request: Request, access: Viewer, db: DB) -> None:
    """Admins remove anyone; everyone else can only remove themselves (leave)."""
    if user_id != access.user.id and access.role != Role.admin:
        raise Forbidden("Only admins can remove members.", code="forbidden")
    team.remove_member(db, access.workspace, access.user, user_id, client_ip(request))
    db.commit()


@router.get("/invitations/{token}", response_model=InvitePreviewOut)
def preview(token: Token, db: DB) -> dict:
    return team.preview(db, token)


@router.post("/invitations/{token}/accept", response_model=AcceptOut)
def accept(token: Token, request: Request, user: VerifiedUser, db: DB) -> dict:
    ws = team.accept(db, user, token, client_ip(request))
    db.commit()
    return {"workspace_id": ws.id, "me": account.me_payload(db, user)}
