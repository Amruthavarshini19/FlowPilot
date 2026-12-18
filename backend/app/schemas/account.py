import re
import uuid
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.models import MembershipStatus, Plan, Role

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]

# What a team can say it wants to automate during onboarding (research doc, sections 2 and 6).
Goal = Literal[
    "payments_invoices",
    "enquiries_leads",
    "reminders_followups",
    "orders_shipping",
    "support_tickets",
    "hr_approvals",
    "events_clubs",
    "reports_summaries",
    "developer_webhooks",
]
TeamSize = Literal["just_me", "2_10", "11_50", "50_plus"]

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def _lower_email(v: str) -> str:
    return v.strip().lower()


Email = Annotated[EmailStr, AfterValidator(_lower_email)]


def _check_timezone(v: str | None) -> str | None:
    if v is not None and v not in available_timezones():
        raise ValueError("Unknown timezone")
    return v


Timezone = Annotated[str, AfterValidator(_check_timezone)]


# ---- Auth --------------------------------------------------------------------


class SignupIn(BaseModel):
    name: Name
    email: Email
    password: Password


class LoginIn(BaseModel):
    email: Email
    password: str = Field(max_length=128)
    remember: bool = True


class VerifyEmailIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class ForgotPasswordIn(BaseModel):
    email: Email


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: Password


# ---- Users and workspaces -------------------------------------------------------


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    email_verified: bool
    timezone: str
    auth_provider: str
    created_at: datetime


class WorkspaceSummary(BaseModel):
    id: uuid.UUID
    name: str
    plan: Plan
    role: Role


class MeOut(BaseModel):
    user: UserOut
    workspaces: list[WorkspaceSummary]


class UpdateMeIn(BaseModel):
    name: Name | None = None
    timezone: Timezone | None = None


class WorkspaceCreateIn(BaseModel):
    name: Name
    team_size: TeamSize | None = None
    goals: list[Goal] = Field(default_factory=list, max_length=9)
    apps: list[Annotated[str, StringConstraints(max_length=40)]] = Field(default_factory=list, max_length=20)


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    plan: Plan
    timezone: str
    team_size: str | None
    goals: list[str]
    apps: list[str]
    gstin: str | None
    billing_address: str | None
    created_at: datetime
    role: Role


class WorkspaceUpdateIn(BaseModel):
    name: Name | None = None
    timezone: Timezone | None = None
    gstin: str | None = None
    billing_address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip().upper()
        if v == "":
            return ""  # clears the field
        if not GSTIN_RE.match(v):
            raise ValueError("GSTIN must be 15 characters, like 33ABCDE1234F1Z5")
        return v


class MemberOut(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    role: Role
    status: MembershipStatus
    joined_at: datetime
