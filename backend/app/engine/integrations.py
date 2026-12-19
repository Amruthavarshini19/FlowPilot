"""Blocks that talk to the customer's other apps through stored connections: Slack, and the approval step."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.db.session import SessionLocal
from app.engine.nodes import NodeResult, NodeType, RunContext, _field
from app.services import slack


class SlackConfig(BaseModel):
    connection_id: str = ""
    text: str = Field(default="", max_length=39000)
    send_in_test: bool = False
    retries: int = Field(default=3, ge=0, le=5)

    @field_validator("connection_id")
    @classmethod
    def _need_channel(cls, v: str) -> str:
        if not v:
            raise ValueError("Choose a Slack channel (connect one on the Connections page first).")
        return v


class SendSlack(NodeType):
    type = "action.slack"
    label = "Send Slack message"
    category = "action"
    icon = "slack"
    description = "Posts a message to a Slack channel you've connected."
    side_effect = True
    default_retries = 3
    Config = SlackConfig
    fields = [
        _field("connection_id", "Slack channel", "connection", provider="slack", required=True),
        _field("text", "Message", "textarea", template=True, required=True,
               placeholder="New order {{ trigger.body.order_id }} for {{ trigger.body.amount | inr }}",
               help="Slack formatting works: *bold*, _italic_, <https://example.com|links>."),
        _field("send_in_test", "Post during test runs", "toggle",
               help="Off: test runs only show the message. On: it's posted with [TEST] in front."),
        _field("retries", "Retries if Slack is busy", "number", min=0, max=5),
    ]  # fmt: skip

    def execute(self, config: SlackConfig, ctx: RunContext) -> NodeResult:
        if ctx.is_test and not config.send_in_test:
            return NodeResult({"skipped_in_test": True, "text": config.text})
        text = f"[TEST] {config.text}" if ctx.is_test else config.text
        with SessionLocal() as db:
            conn = slack.post_with(db, config.connection_id, ctx.workspace_id, text)
            channel = conn.account
        return NodeResult({"posted": True, "channel": channel, "text": text})


class ApprovalConfig(BaseModel):
    title: str = Field(default="Please approve: {{ workflow.name }}", min_length=1, max_length=300)
    details: str = Field(default="", max_length=5000)
    approver: str = Field(default="", max_length=320)
    backup: str = Field(default="", max_length=320)
    remind_after_hours: float = Field(default=48, ge=0, le=720)
    escalate_after_hours: float = Field(default=96, ge=0, le=720)
    expire_after_hours: float = Field(default=168, gt=0, le=720)
    slack_connection_id: str = ""
    when_expired: Literal["expired"] = "expired"

    @field_validator("approver")
    @classmethod
    def _need_approver(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Who should approve? Enter their email address.")
        if "@" not in v and "{{" not in v:
            raise ValueError("The approver must be an email address.")
        return v


class Approval(NodeType):
    """Handled by the engine itself (it waits across days); see app.engine.approvals."""

    type = "logic.approval"
    label = "Wait for approval"
    category = "logic"
    icon = "approval"
    description = ("Asks a person to approve or reject, then waits. Reminds them, passes it to a backup, and "
                   "records who decided and when.")  # fmt: skip
    handles = ["approved", "rejected", "expired"]
    Config = ApprovalConfig
    fields = [
        _field("title", "What needs approving", "text", template=True, required=True,
               placeholder="Leave for {{ trigger.body.name }}: {{ trigger.body.days }} days"),
        _field("details", "Details for the approver", "textarea", template=True,
               placeholder="From {{ trigger.body.from }} to {{ trigger.body.to }}. Reason: {{ trigger.body.reason }}"),
        _field("approver", "Approver's email", "text", template=True, required=True,
               placeholder="manager@yourcompany.in or {{ trigger.body.manager_email }}"),
        _field("backup", "Backup approver's email (optional)", "text", template=True,
               help="Gets the request if the approver hasn't decided by the escalation time."),
        _field("remind_after_hours", "Remind after (hours)", "number", min=0, help="0 = no reminder."),
        _field("escalate_after_hours", "Pass to the backup after (hours)", "number", min=0, help="0 = never."),
        _field("expire_after_hours", "Stop waiting after (hours)", "number", min=1,
               help="Then the run takes the “Expired” path. Nothing is rejected automatically."),
        _field("slack_connection_id", "Also post the request to Slack (optional)", "connection", provider="slack"),
    ]  # fmt: skip


INTEGRATION_NODES = [SendSlack, Approval]
