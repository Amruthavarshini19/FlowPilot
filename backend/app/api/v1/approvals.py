"""Approvals: the public page behind an emailed link, and the in-app inbox."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from app.api.deps import DB, Viewer, client_ip
from app.services import approvals

router = APIRouter(tags=["approvals"])

Token = Annotated[str, Field(min_length=20, max_length=100)]


class DecideIn(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=1000)


@router.get("/approvals/{token}")
def view_by_link(token: Token, db: DB) -> dict:
    a, who = approvals.by_token(db, token)
    return {**approvals.view(db, a), "you": who}


@router.post("/approvals/{token}")
def decide_by_link(token: Token, body: DecideIn, request: Request, db: DB) -> dict:
    a, who = approvals.by_token(db, token)
    approvals.decide(db, a, body.decision, body.comment, by_email=who, by_user_id=None, via="email link",
                     ip=client_ip(request))  # fmt: skip
    db.refresh(a)
    return {**approvals.view(db, a), "you": who}


@router.get("/workspaces/{workspace_id}/approvals")
def inbox(access: Viewer, db: DB, status: Literal["pending", "done"] = Query("pending")) -> dict:
    return approvals.list_for_workspace(db, access.workspace, access.user, access.role, status)


@router.post("/workspaces/{workspace_id}/approvals/{approval_id}/decide")
def decide_in_inbox(approval_id: uuid.UUID, body: DecideIn, request: Request, access: Viewer, db: DB) -> dict:
    a = approvals.get_in_workspace(db, access.workspace, approval_id)
    approvals.check_inbox_permission(a, access.user, access.role)
    approvals.decide(db, a, body.decision, body.comment, by_email=access.user.email, by_user_id=access.user.id,
                     via="inbox", ip=client_ip(request))  # fmt: skip
    db.refresh(a)
    return approvals.view(db, a, viewer=access.user, role=access.role)
