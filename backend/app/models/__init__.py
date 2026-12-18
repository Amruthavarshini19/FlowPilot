"""Import every model module here so Alembic autogenerate can see all tables."""

from app.db.base import Base
from app.models.account import (
    AuditLog,
    Membership,
    MembershipStatus,
    OneTimeToken,
    Plan,
    RefreshSession,
    Role,
    TokenPurpose,
    User,
    Workspace,
)

__all__ = [
    "AuditLog",
    "Base",
    "Membership",
    "MembershipStatus",
    "OneTimeToken",
    "Plan",
    "RefreshSession",
    "Role",
    "TokenPurpose",
    "User",
    "Workspace",
]
