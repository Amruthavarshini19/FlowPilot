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
from app.models.ai import AiCall
from app.models.billing import Payment, PaymentStatus
from app.models.connection import Connection, ConnectionStatus
from app.models.notification import Notification
from app.models.team import Approval, ApprovalStatus, Invitation
from app.models.workflow import (
    TERMINAL_RUN_STATUSES,
    AttemptStatus,
    Run,
    RunStatus,
    StepAttempt,
    StepRun,
    StepStatus,
    Workflow,
    WorkflowStatus,
    WorkflowVersion,
)

__all__ = [
    "Payment",
    "PaymentStatus",
    "Notification",
    "AiCall",
    "Approval",
    "ApprovalStatus",
    "Invitation",
    "Connection",
    "ConnectionStatus",
    "TERMINAL_RUN_STATUSES",
    "AttemptStatus",
    "Run",
    "RunStatus",
    "StepAttempt",
    "StepRun",
    "StepStatus",
    "Workflow",
    "WorkflowStatus",
    "WorkflowVersion",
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
