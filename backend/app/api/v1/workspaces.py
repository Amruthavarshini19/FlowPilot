from fastapi import APIRouter, Request, status

from app.api.deps import DB, Admin, VerifiedUser, Viewer, client_ip
from app.core import ratelimit
from app.models import Role
from app.schemas.account import MemberOut, WorkspaceCreateIn, WorkspaceOut, WorkspaceUpdateIn
from app.services import account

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
