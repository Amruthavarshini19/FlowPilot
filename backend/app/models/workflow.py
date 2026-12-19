"""Workflows, their immutable versions, and the record of every run.

Research doc §8: Workflow, WorkflowVersion, Trigger (folded into Workflow), Run, StepRun, Attempt.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPk
from app.models.account import JSONType, _enum


class WorkflowStatus(enum.StrEnum):
    draft = "draft"  # never published
    active = "active"  # published and listening to its trigger
    paused = "paused"  # published, trigger switched off


class RunStatus(enum.StrEnum):
    queued = "queued"
    running = "running"
    waiting = "waiting"  # a delay step is waiting
    retrying = "retrying"  # a step failed temporarily and will be tried again
    succeeded = "succeeded"
    failed = "failed"
    unknown = "unknown"  # a step may or may not have done its work; a person must check
    cancelled = "cancelled"
    timed_out = "timed_out"


TERMINAL_RUN_STATUSES = {
    RunStatus.succeeded,
    RunStatus.failed,
    RunStatus.unknown,
    RunStatus.cancelled,
    RunStatus.timed_out,
}


class StepStatus(enum.StrEnum):
    running = "running"
    waiting = "waiting"
    retrying = "retrying"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"
    unknown = "unknown"
    cancelled = "cancelled"


class AttemptStatus(enum.StrEnum):
    dispatching = "dispatching"  # a side effect has started; if we never hear back, the outcome is unknown
    succeeded = "succeeded"
    failed = "failed"
    unknown = "unknown"


class Workflow(UUIDPk, Timestamps, Base):
    __tablename__ = "workflows"
    __table_args__ = (Index("ix_workflows_workspace_updated", "workspace_id", "updated_at"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[WorkflowStatus] = mapped_column(
        _enum(WorkflowStatus, "workflow_status"), default=WorkflowStatus.draft
    )
    # The editable copy. Publishing freezes it into a WorkflowVersion.
    draft_definition: Mapped[dict] = mapped_column(JSONType)
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workflow_versions.id", ondelete="SET NULL", use_alter=True)
    )
    template_key: Mapped[str | None] = mapped_column(String(60))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    # Trigger details, kept in sync with the active version's trigger node.
    trigger_type: Mapped[str | None] = mapped_column(String(30))
    webhook_token: Mapped[str] = mapped_column(String(64), unique=True)
    webhook_secret_enc: Mapped[str] = mapped_column(Text)
    # "Listen for a test event": while set, the webhook URL accepts one test call even when not live.
    listen_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    listen_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sample_input: Mapped[dict | None] = mapped_column(JSONType)
    schedule_cron: Mapped[str | None] = mapped_column(String(100))
    schedule_timezone: Mapped[str | None] = mapped_column(String(64))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    versions: Mapped[list["WorkflowVersion"]] = relationship(
        back_populates="workflow",
        cascade="all, delete-orphan",
        foreign_keys="WorkflowVersion.workflow_id",
        order_by="WorkflowVersion.number",
    )


class WorkflowVersion(UUIDPk, Base):
    """An immutable published definition. Runs record which version they used."""

    __tablename__ = "workflow_versions"
    __table_args__ = (UniqueConstraint("workflow_id", "number"),)

    workflow_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    definition: Mapped[dict] = mapped_column(JSONType)
    note: Mapped[str | None] = mapped_column(String(200))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workflow: Mapped[Workflow] = relationship(back_populates="versions", foreign_keys=[workflow_id])


class Run(UUIDPk, Base):
    __tablename__ = "runs"
    __table_args__ = (
        # The same trigger event can never start two runs of a workflow.
        UniqueConstraint("workflow_id", "idempotency_key"),
        Index("ix_runs_workspace_created", "workspace_id", "created_at"),
        Index(
            "ix_runs_wake",
            "next_wake_at",
            postgresql_where=text("status IN ('queued', 'waiting', 'retrying', 'running')"),
        ),
        Index("ix_runs_attention", "workspace_id", postgresql_where=text("needs_attention")),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    workflow_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"), index=True)
    # Null for test runs of an unpublished draft.
    version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workflow_versions.id", ondelete="SET NULL"))
    version_number: Mapped[int | None] = mapped_column(Integer)
    # The exact definition this run executes (a frozen copy, so edits never change a run in flight).
    definition: Mapped[dict] = mapped_column(JSONType)
    status: Mapped[RunStatus] = mapped_column(_enum(RunStatus, "run_status"), default=RunStatus.queued)
    trigger_type: Mapped[str] = mapped_column(String(30))
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    # The raw trigger event, kept so the run can be replayed.
    input: Mapped[dict] = mapped_column(JSONType, default=dict)
    # Outputs of finished steps, by node id. Later steps read from here.
    context: Mapped[dict] = mapped_column(JSONType, default=dict)
    # Node ids still to run, in order.
    frontier: Mapped[list] = mapped_column(JSONType, default=list)
    error: Mapped[dict | None] = mapped_column(JSONType)
    needs_attention: Mapped[bool] = mapped_column(Boolean, default=False)
    attention_reason: Mapped[str | None] = mapped_column(String(300))
    # FlowPilot AI's plain-language explanation of a failure, kept so it's asked for once.
    explanation: Mapped[dict | None] = mapped_column(JSONType)
    next_wake_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replay_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    started_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    steps: Mapped[list["StepRun"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="StepRun.sequence"
    )

    @property
    def short_id(self) -> str:
        return "run_" + self.id.hex[:8].upper()


class StepRun(UUIDPk, Base):
    __tablename__ = "step_runs"
    # item_index is -1 outside loops, so the unique key also works for normal steps.
    __table_args__ = (UniqueConstraint("run_id", "node_id", "item_index"),)

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[str] = mapped_column(String(64))
    node_type: Mapped[str] = mapped_column(String(40))
    node_name: Mapped[str] = mapped_column(String(120))
    item_index: Mapped[int] = mapped_column(Integer, default=-1)
    sequence: Mapped[int] = mapped_column(Integer)
    status: Mapped[StepStatus] = mapped_column(_enum(StepStatus, "step_status"))
    input: Mapped[dict | None] = mapped_column(JSONType)
    output: Mapped[dict | None] = mapped_column(JSONType)
    error: Mapped[dict | None] = mapped_column(JSONType)
    handle: Mapped[str | None] = mapped_column(String(20))  # which exit it took (e.g. "true" / "false")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    run: Mapped[Run] = relationship(back_populates="steps")
    attempt_log: Mapped[list["StepAttempt"]] = relationship(
        back_populates="step", cascade="all, delete-orphan", order_by="StepAttempt.number"
    )


class StepAttempt(UUIDPk, Base):
    __tablename__ = "step_attempts"
    __table_args__ = (UniqueConstraint("step_run_id", "number"),)

    step_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("step_runs.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[AttemptStatus] = mapped_column(_enum(AttemptStatus, "attempt_status"))
    error: Mapped[dict | None] = mapped_column(JSONType)
    wait_seconds: Mapped[int | None] = mapped_column(Integer)  # wait before the next attempt
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    step: Mapped[StepRun] = relationship(back_populates="attempt_log")
