import json
import logging
import uuid
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB, Editor, Viewer
from app.core import crypto
from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.models import Connection, Membership, MembershipStatus, Role
from app.services import audit, google

log = logging.getLogger(__name__)
router = APIRouter(tags=["connections"])


def _out(c: Connection) -> dict:
    return {
        "id": c.id,
        "provider": c.provider,
        "account": c.account,
        "status": c.status,
        "scopes": c.scopes.split(),
        "last_checked_at": c.last_checked_at,
        "last_used_at": c.last_used_at,
        "last_error": c.last_error,
        "connected_at": c.connected_at,
    }


@router.get("/workspaces/{workspace_id}/connections")
def list_connections(access: Viewer, db: DB) -> dict:
    rows = db.scalars(select(Connection).where(Connection.workspace_id == access.workspace.id)
                      .order_by(Connection.connected_at)).all()  # fmt: skip
    return {"items": [_out(c) for c in rows], "providers": {"google": {"configured": google.is_configured(),
                                                                       "redirect_uri": google.redirect_uri()}}}  # fmt: skip


class StartIn(BaseModel):
    return_to: str = Field(default="/connections", max_length=300)


@router.post("/workspaces/{workspace_id}/connections/google/start")
def google_start(body: StartIn, access: Editor) -> dict:
    return_to = (
        body.return_to if body.return_to.startswith("/") and not body.return_to.startswith("//") else "/connections"
    )
    return {"url": google.start_url(access.workspace.id, access.user.id, return_to)}


@router.get("/connections/google/callback", include_in_schema=False)
def google_callback(db: DB, code: str | None = None, state: str | None = None, error: str | None = None):
    """Google sends the browser back here after the consent screen."""
    front = get_settings().frontend_url.rstrip("/")
    return_to = "/connections"
    try:
        if not state:
            raise AppError("Sign-in didn't complete.", code="oauth_state")
        data = google.read_state(state)
        return_to = data.get("r") or return_to
        if error:
            raise AppError("Google sign-in was cancelled." if error == "access_denied" else f"Google said: {error}",
                           code="oauth_denied")  # fmt: skip
        ws_id, user_id = uuid.UUID(data["ws"]), uuid.UUID(data["u"])
        member = db.scalar(select(Membership).where(Membership.workspace_id == ws_id, Membership.user_id == user_id,
                                                    Membership.status == MembershipStatus.active))  # fmt: skip
        if member is None or member.role == Role.viewer:
            raise AppError("You no longer have permission to add connections here.", code="forbidden")
        tokens = google.exchange_code(code or "")
        conn = google.save_connection(db, ws_id, user_id, tokens)
        audit.record(db, "connection.added", actor_id=user_id, workspace_id=ws_id, object_type="connection",
                     object_id=conn.id, summary={"provider": "google", "account": conn.account})  # fmt: skip
        db.commit()
        query = {"connected": "google", "account": conn.account}
    except AppError as exc:
        db.rollback()
        query = {"error": exc.message}
    sep = "&" if "?" in return_to else "?"
    return RedirectResponse(f"{front}{return_to}{sep}{urlencode(query)}", status_code=status.HTTP_303_SEE_OTHER)


def _get(db, access, connection_id: uuid.UUID) -> Connection:
    c = db.get(Connection, connection_id)
    if c is None or c.workspace_id != access.workspace.id:
        raise NotFound("Connection not found.")
    return c


@router.post("/workspaces/{workspace_id}/connections/{connection_id}/check")
def check_connection(connection_id: uuid.UUID, access: Editor, db: DB) -> dict:
    c = _get(db, access, connection_id)
    google.check_health(db, c)
    db.refresh(c)
    return _out(c)


@router.delete("/workspaces/{workspace_id}/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_connection(connection_id: uuid.UUID, access: Editor, db: DB) -> None:
    c = _get(db, access, connection_id)
    try:  # also revoke FlowPilot's access at Google, so the token can't be used anywhere
        token = json.loads(crypto.decrypt(c.credentials_enc)).get("refresh_token")
        if token:
            httpx.post("https://oauth2.googleapis.com/revoke", data={"token": token}, timeout=10)
    except Exception:  # noqa: BLE001 - removing locally must still work if Google is unreachable
        log.warning("Couldn't revoke Google token for connection %s", c.id)
    audit.record(db, "connection.removed", actor_id=access.user.id, workspace_id=c.workspace_id,
                 object_type="connection", object_id=c.id, summary={"account": c.account})  # fmt: skip
    db.delete(c)
    db.commit()
