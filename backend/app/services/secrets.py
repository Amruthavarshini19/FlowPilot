"""Workspace secrets (API keys, tokens) for use in HTTP steps as {{ secrets.NAME }}.

Stored encrypted; the API never returns a value. Values are hidden in every saved step input, output and error.
"""

import json
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.errors import AppError
from app.engine import clock
from app.models import Connection, ConnectionStatus

NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,49}$")


def save(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, name: str, value: str) -> tuple[Connection, bool]:
    name = name.strip().upper()
    if not NAME_RE.match(name):
        raise AppError("Use capital letters, digits and underscores, starting with a letter (like RAZORPAY_KEY).",
                       code="secret_bad_name")  # fmt: skip
    conn = db.scalar(select(Connection).where(Connection.workspace_id == workspace_id, Connection.provider == "secret",
                                              Connection.account == name))  # fmt: skip
    created = conn is None
    if created:
        conn = Connection(workspace_id=workspace_id, provider="secret", account=name, created_by_id=user_id,
                          credentials_enc="")  # fmt: skip
        db.add(conn)
    conn.credentials_enc = crypto.encrypt(json.dumps({"value": value}))
    conn.status = ConnectionStatus.healthy
    conn.last_checked_at = clock.now()
    db.flush()
    return conn, created


def load(db: Session, workspace_id: uuid.UUID) -> dict[str, str]:
    rows = db.scalars(select(Connection).where(Connection.workspace_id == workspace_id,
                                               Connection.provider == "secret"))  # fmt: skip
    return {c.account: json.loads(crypto.decrypt(c.credentials_enc))["value"] for c in rows}


def hide(value, secret_values: list[str]):
    """Replace every secret value inside strings of a JSON-like structure with ••••."""
    if not secret_values:
        return value
    if isinstance(value, str):
        for s in secret_values:
            if s and len(s) >= 4 and s in value:
                value = value.replace(s, "••••")
        return value
    if isinstance(value, dict):
        return {k: hide(v, secret_values) for k, v in value.items()}
    if isinstance(value, list):
        return [hide(v, secret_values) for v in value]
    return value
