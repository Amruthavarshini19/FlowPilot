"""Shared request dependencies: who is calling, and what they may access."""

import ipaddress
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Path, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import Forbidden, NotFound, Unauthorized
from app.db.session import get_db
from app.models import Membership, MembershipStatus, Role, User, Workspace

ACCESS_COOKIE = "fp_access"
REFRESH_COOKIE = "fp_refresh"

DB = Annotated[Session, Depends(get_db)]

_ROLE_RANK = {Role.viewer: 0, Role.editor: 1, Role.admin: 2}


def client_ip(request: Request) -> str | None:
    """Caller's IP, or None when it isn't a real address (test clients, unix sockets)."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def get_current_user(request: Request, db: DB) -> User:
    token = request.cookies.get(ACCESS_COOKIE)
    auth = request.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        raise Unauthorized("Please log in.", code="not_authenticated")
    try:
        user_id = security.decode_access_token(token)
    except security.TokenError as exc:
        raise Unauthorized("Please log in again.", code=exc.code) from exc
    user = db.get(User, user_id)
    if user is None:
        raise Unauthorized("Please log in again.", code="not_authenticated")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_verified_user(user: CurrentUser) -> User:
    if not user.is_verified:
        raise Forbidden("Verify your email to continue.", code="email_not_verified")
    return user


VerifiedUser = Annotated[User, Depends(get_verified_user)]


@dataclass
class WorkspaceAccess:
    workspace: Workspace
    membership: Membership
    user: User

    @property
    def role(self) -> Role:
        return self.membership.role


def require_role(minimum: Role):
    """Dependency: the caller must be an active member of the workspace with at least `minimum` role.

    Non-members get 404 rather than 403, so workspace ids can't be probed.
    """

    def dep(user: VerifiedUser, db: DB, workspace_id: Annotated[uuid.UUID, Path()]) -> WorkspaceAccess:
        row = db.execute(
            select(Workspace, Membership)
            .join(Membership, Membership.workspace_id == Workspace.id)
            .where(
                Workspace.id == workspace_id,
                Membership.user_id == user.id,
                Membership.status == MembershipStatus.active,
            )
        ).first()
        if row is None:
            raise NotFound("Workspace not found.")
        workspace, membership = row
        if _ROLE_RANK[membership.role] < _ROLE_RANK[minimum]:
            raise Forbidden(f"Only workspace {minimum.value}s can do this.", code="insufficient_role")
        return WorkspaceAccess(workspace, membership, user)

    return dep


Viewer = Annotated[WorkspaceAccess, Depends(require_role(Role.viewer))]
Editor = Annotated[WorkspaceAccess, Depends(require_role(Role.editor))]
Admin = Annotated[WorkspaceAccess, Depends(require_role(Role.admin))]
