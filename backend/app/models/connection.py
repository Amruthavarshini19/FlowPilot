"""Connected app accounts (Google now; more in Phase 4). Credentials are stored encrypted."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk
from app.models.account import _enum


class ConnectionStatus(enum.StrEnum):
    healthy = "healthy"
    broken = "broken"  # the login expired or was revoked; the user must reconnect


class Connection(UUIDPk, Timestamps, Base):
    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("workspace_id", "provider", "account"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(30))  # "google"
    account: Mapped[str] = mapped_column(String(320))  # e.g. the Google account's email
    scopes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[ConnectionStatus] = mapped_column(
        _enum(ConnectionStatus, "connection_status"), default=ConnectionStatus.healthy
    )
    # JSON with access_token, refresh_token, expires_at, encrypted with app.core.crypto. Never logged or returned.
    credentials_enc: Mapped[str] = mapped_column(Text)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
