"""Slack through incoming webhooks: one link per channel, made in the customer's own Slack app.

The link is a secret (anyone holding it can post to the channel), so it's stored encrypted like other
credentials and never returned by the API.
"""

import json
import re
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import get_settings
from app.core.errors import AppError
from app.engine import clock
from app.engine.errors import StepError, permanent, retryable
from app.models import Connection, ConnectionStatus

WEBHOOK_RE = re.compile(r"^https://hooks\.slack\.com/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9]+$")
# Slack's answers that mean the link itself no longer works (app removed, channel archived, link revoked).
DEAD_LINK = {"no_service", "no_team", "team_disabled", "channel_not_found", "channel_is_archived", "no_active_hooks",
             "invalid_token", "action_prohibited", "posting_to_general_channel_denied"}  # fmt: skip


def _base() -> str:
    return get_settings().slack_api_base.rstrip("/")


def _url(webhook: str) -> str:
    # Tests point slack_api_base at a local stand-in; in production this is https://hooks.slack.com.
    return _base() + webhook.removeprefix("https://hooks.slack.com")


def post(webhook: str, text: str) -> None:
    """Post a message. Raises StepError: permanent for a dead link or a bad message, retryable otherwise."""
    if not text.strip():
        raise permanent("SLACK_EMPTY", "The Slack message is empty.")
    try:
        res = httpx.post(_url(webhook), json={"text": text[:39000]}, timeout=15)
    except httpx.TimeoutException as exc:
        raise retryable("SLACK_TIMEOUT", "Slack didn't answer within 15 seconds.") from exc
    except httpx.HTTPError as exc:
        raise retryable("SLACK_NETWORK", f"Couldn't reach Slack: {exc.__class__.__name__}.") from exc
    body = res.text.strip()
    if res.status_code == 200:
        return
    if res.status_code == 429 or res.status_code >= 500:
        raise retryable(f"SLACK_{res.status_code}", f"Slack is busy (HTTP {res.status_code}). It will be retried.")
    if body in DEAD_LINK or res.status_code in (403, 404, 410):
        raise permanent("SLACK_LINK_DEAD", f"Slack refused the webhook link ({body or res.status_code}). The app or "
                        "channel may have been removed: make a new incoming webhook and reconnect.",
                        slack_error=body)  # fmt: skip
    raise permanent("SLACK_REJECTED", f"Slack rejected the message ({body or res.status_code}).", slack_error=body)


def save(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, label: str, webhook: str) -> Connection:
    """Check the link really posts (one short hello message), then store it encrypted."""
    webhook = webhook.strip()
    if not WEBHOOK_RE.match(webhook):
        raise AppError("That isn't a Slack incoming webhook link. It should start with "
                       "https://hooks.slack.com/services/…", code="slack_bad_link")  # fmt: skip
    try:
        post(webhook, f"FlowPilot is connected to {label}. Messages from your workflows will appear here.")
    except StepError as exc:
        raise AppError(exc.message, code="slack_check_failed") from exc
    conn = db.scalar(select(Connection).where(Connection.workspace_id == workspace_id, Connection.provider == "slack",
                                              Connection.account == label))  # fmt: skip
    if conn is None:
        conn = Connection(workspace_id=workspace_id, provider="slack", account=label, created_by_id=user_id,
                          credentials_enc="")  # fmt: skip
        db.add(conn)
    conn.credentials_enc = crypto.encrypt(json.dumps({"webhook_url": webhook}))
    conn.status = ConnectionStatus.healthy
    conn.last_error = None
    conn.last_checked_at = clock.now()
    db.flush()
    return conn


def post_with(db: Session, connection_id: str | uuid.UUID, workspace_id: str | uuid.UUID, text: str) -> Connection:
    conn = db.get(Connection, uuid.UUID(str(connection_id)))
    if conn is None or str(conn.workspace_id) != str(workspace_id) or conn.provider != "slack":
        raise permanent("SLACK_NOT_CONNECTED", "That Slack channel isn't connected to this workspace any more.")
    webhook = json.loads(crypto.decrypt(conn.credentials_enc))["webhook_url"]
    try:
        post(webhook, text)
    except StepError as exc:
        if exc.code == "SLACK_LINK_DEAD":
            conn.status = ConnectionStatus.broken
            conn.last_error = exc.message[:500]
            db.commit()
        raise
    conn.last_used_at = clock.now()
    if conn.status != ConnectionStatus.healthy:
        conn.status, conn.last_error = ConnectionStatus.healthy, None
    db.commit()
    return conn
