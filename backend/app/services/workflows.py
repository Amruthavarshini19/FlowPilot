"""Creating, editing, publishing and versioning workflows."""

import secrets
import uuid
from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.engine import clock, templates
from app.engine.graph import Definition, Graph, validate
from app.engine.nodes import NODE_TYPES, ScheduleConfig
from app.models import TERMINAL_RUN_STATUSES, Run, RunStatus, User, Workflow, WorkflowStatus, WorkflowVersion, Workspace
from app.services import audit

LISTEN_WINDOW = timedelta(minutes=5)


def webhook_url(wf: Workflow) -> str:
    return f"{get_settings().public_url.rstrip('/')}/api/v1/hooks/{wf.webhook_token}"


def get_workflow(db: Session, workspace: Workspace, workflow_id: uuid.UUID) -> Workflow:
    wf = db.get(Workflow, workflow_id)
    if wf is None or wf.workspace_id != workspace.id:
        raise NotFound("Workflow not found.")
    return wf


def _trigger_type(definition: dict) -> str | None:
    for n in definition.get("nodes", []):
        if str(n.get("type", "")).startswith("trigger."):
            return n["type"].split(".", 1)[1]
    return None


def create_workflow(
    db: Session,
    workspace: Workspace,
    user: User,
    *,
    name: str | None,
    template_key: str | None = None,
    definition: dict | None = None,
    description: str | None = None,
    ip: str | None = None,
) -> Workflow:
    sample = None
    if template_key:
        tpl = templates.get_template(template_key)
        if tpl is None:
            raise NotFound("That template doesn't exist.")
        from app.models import Connection, ConnectionStatus

        google_conn = db.scalar(select(Connection.id).where(Connection.workspace_id == workspace.id,
                                                            Connection.provider == "google",
                                                            Connection.status == ConnectionStatus.healthy)
                                .order_by(Connection.connected_at))  # fmt: skip
        definition = templates.instantiate(tpl["definition"], user.email, str(google_conn) if google_conn else None)
        name = name or tpl["name"]
        description = description or tpl["description"]
        sample = {"body": tpl["sample_input"]} if tpl.get("sample_input") else None
    elif definition is None:
        definition = templates.instantiate(templates.BLANK, user.email)
    else:
        Definition.model_validate(definition)  # shape check; publishing does the full check

    definition = with_defaults(definition)
    wf = Workflow(
        workspace_id=workspace.id,
        name=(name or "Untitled workflow").strip()[:120],
        description=description,
        draft_definition=definition,
        template_key=template_key,
        created_by_id=user.id,
        trigger_type=_trigger_type(definition),
        webhook_token=secrets.token_urlsafe(24),
        webhook_secret_enc=crypto.encrypt("whsec_" + secrets.token_hex(24)),
        sample_input=sample,
    )
    db.add(wf)
    db.flush()
    audit.record(db, "workflow.created", actor_id=user.id, workspace_id=workspace.id, object_type="workflow",
                 object_id=wf.id, summary={"name": wf.name, "template": template_key}, ip=ip)  # fmt: skip
    return wf


def with_defaults(definition: dict) -> dict:
    """Fill each step's settings with its block's defaults, so the editor shows every option."""
    nodes = []
    for n in definition.get("nodes", []):
        nt = NODE_TYPES.get(n.get("type", ""))
        defaults = nt.Config().model_dump(mode="json") if nt else {}
        nodes.append({**n, "config": {**defaults, **(n.get("config") or {})}})
    return {**definition, "nodes": nodes}


def update_draft(
    db: Session,
    wf: Workflow,
    user: User,
    *,
    definition: dict | None,
    name: str | None,
    description: str | None,
    ip: str | None = None,
) -> Workflow:
    if definition is not None:
        Definition.model_validate(definition)
        wf.draft_definition = definition
        wf.trigger_type = wf.trigger_type if wf.active_version_id else _trigger_type(definition)
    if name is not None:
        wf.name = name
    if description is not None:
        wf.description = description or None
    wf.updated_at = clock.now()
    # Drafts save as you type: record one "edited" entry per person per 10 minutes, not one per keystroke.
    from app.models import AuditLog

    recent = db.scalar(
        select(AuditLog.id).where(AuditLog.object_id == str(wf.id), AuditLog.action == "workflow.edited",
                                  AuditLog.actor_id == user.id,
                                  AuditLog.created_at > clock.now() - timedelta(minutes=10))
    )  # fmt: skip
    if recent is None:
        audit.record(db, "workflow.edited", actor_id=user.id, workspace_id=wf.workspace_id, object_type="workflow",
                     object_id=wf.id, summary={"name": wf.name}, ip=ip)  # fmt: skip
    return wf


def _sync_trigger(wf: Workflow, definition: dict) -> None:
    """Copy the live trigger's settings onto the workflow, where the webhook and scheduler look for them."""
    g = Graph.load(definition)
    trigger = g.trigger
    wf.trigger_type = trigger.type.split(".", 1)[1] if trigger else None
    if trigger and trigger.type == "trigger.schedule":
        cfg = ScheduleConfig.model_validate(trigger.config)
        wf.schedule_cron = cfg.to_cron()
        wf.schedule_timezone = cfg.timezone
        wf.next_run_at = cfg.next_after(clock.now()) if wf.status == WorkflowStatus.active else None
    else:
        wf.schedule_cron = wf.schedule_timezone = wf.next_run_at = None


def publish(db: Session, wf: Workflow, user: User, *, note: str | None = None, ip: str | None = None):
    _, issues = validate(wf.draft_definition)
    if issues:
        raise AppError(
            "Fix these before publishing.",
            code="workflow_invalid",
            details=[i.model_dump() for i in issues],
            status_code=422,
        )
    from app.services import plans

    plans.check_activate(db, db.get(Workspace, wf.workspace_id), wf)
    number = (db.scalar(select(func.max(WorkflowVersion.number)).where(WorkflowVersion.workflow_id == wf.id)) or 0) + 1
    version = WorkflowVersion(workflow_id=wf.id, number=number, definition=wf.draft_definition,
                              note=note, created_by_id=user.id)  # fmt: skip
    db.add(version)
    db.flush()
    wf.active_version_id = version.id
    wf.status = WorkflowStatus.active
    _sync_trigger(wf, version.definition)
    audit.record(db, "workflow.published", actor_id=user.id, workspace_id=wf.workspace_id, object_type="workflow",
                 object_id=wf.id, summary={"name": wf.name, "version": number}, ip=ip)  # fmt: skip
    return version


def set_paused(db: Session, wf: Workflow, user: User, paused: bool, ip: str | None = None) -> None:
    if wf.active_version_id is None:
        raise Conflict("Publish the workflow first.", code="not_published")
    if not paused:
        from app.services import plans

        plans.check_activate(db, db.get(Workspace, wf.workspace_id), wf)
    wf.status = WorkflowStatus.paused if paused else WorkflowStatus.active
    version = db.get(WorkflowVersion, wf.active_version_id)
    _sync_trigger(wf, version.definition)
    audit.record(db, "workflow.paused" if paused else "workflow.resumed", actor_id=user.id,
                 workspace_id=wf.workspace_id, object_type="workflow", object_id=wf.id, summary={"name": wf.name},
                 ip=ip)  # fmt: skip


def rollback(db: Session, wf: Workflow, user: User, number: int, ip: str | None = None) -> WorkflowVersion:
    old = db.scalar(select(WorkflowVersion).where(WorkflowVersion.workflow_id == wf.id,
                                                  WorkflowVersion.number == number))  # fmt: skip
    if old is None:
        raise NotFound(f"Version {number} not found.")
    wf.draft_definition = old.definition
    return publish(db, wf, user, note=f"Rolled back to version {number}", ip=ip)


def listen_for_test_event(wf: Workflow, user: User) -> None:
    if wf.trigger_type != "webhook" and _trigger_type(wf.draft_definition) != "webhook":
        raise Conflict("Only webhook workflows can listen for a test event.", code="not_webhook")
    wf.listen_until = clock.now() + LISTEN_WINDOW
    wf.listen_by_id = user.id


def export(wf: Workflow) -> dict:
    """Portable JSON, without secrets (research doc: export answers lock-in worries)."""
    return {
        "flowpilot": 1,
        "name": wf.name,
        "description": wf.description,
        "definition": wf.draft_definition,
        "exported_at": clock.now().isoformat(),
    }


def summaries(db: Session, workspace: Workspace) -> list[dict]:
    since = clock.now() - timedelta(days=7)
    stats = dict(
        (row.workflow_id, row)
        for row in db.execute(
            select(
                Run.workflow_id,
                func.count().label("runs"),
                func.sum(case((Run.status == RunStatus.succeeded, 1), else_=0)).label("ok"),
                func.sum(
                    case((Run.status.in_([RunStatus.failed, RunStatus.unknown, RunStatus.timed_out]), 1), else_=0)
                ).label("bad"),  # fmt: skip
                func.sum(case((Run.needs_attention, 1), else_=0)).label("attention"),
                func.max(
                    case((Run.status.in_([RunStatus.failed, RunStatus.unknown, RunStatus.timed_out]), Run.created_at))
                ).label("last_failure"),
            )
            .where(Run.workspace_id == workspace.id, Run.created_at >= since, Run.is_test.is_(False))
            .group_by(Run.workflow_id)
        )
    )
    versions = dict(db.execute(select(WorkflowVersion.id, WorkflowVersion.number).join(
        Workflow, Workflow.active_version_id == WorkflowVersion.id).where(Workflow.workspace_id == workspace.id)).all())  # fmt: skip  # noqa: E501
    last_status = dict(db.execute(
        select(Run.workflow_id, Run.status).distinct(Run.workflow_id)
        .where(Run.workspace_id == workspace.id, Run.is_test.is_(False), Run.status.in_(TERMINAL_RUN_STATUSES))
        .order_by(Run.workflow_id, Run.created_at.desc())).all())  # fmt: skip
    out = []
    for wf in db.scalars(
        select(Workflow).where(Workflow.workspace_id == workspace.id).order_by(Workflow.updated_at.desc())
    ):
        s = stats.get(wf.id)
        finished = (s.ok or 0) + (s.bad or 0) if s else 0
        rate = round(100 * (s.ok or 0) / finished, 1) if finished else None
        last = last_status.get(wf.id)
        if s and s.attention:
            health = "attention"  # something is waiting for a person to look at it
        elif last in (RunStatus.failed, RunStatus.unknown, RunStatus.timed_out):
            health = "failing"
        elif rate is not None and rate < 95:
            health = "unsteady"
        elif rate is not None or last is not None:
            health = "healthy"
        else:
            health = "idle"
        out.append(
            {
                **workflow_base(wf, versions.get(wf.active_version_id)),
                "runs_7d": s.runs if s else 0,
                "success_rate_7d": rate,
                "attention": s.attention if s else 0,
                "last_failure_at": s.last_failure if s else None,
                "last_status": last.value if last else None,
                "health": health,
            }
        )
    return out


def workflow_base(wf: Workflow, active_number: int | None) -> dict:
    return {
        "id": wf.id,
        "name": wf.name,
        "description": wf.description,
        "status": wf.status,
        "trigger_type": wf.trigger_type or _trigger_type(wf.draft_definition),
        "template_key": wf.template_key,
        "active_version": active_number,
        "next_run_at": wf.next_run_at,
        "last_run_at": wf.last_run_at,
        "created_at": wf.created_at,
        "updated_at": wf.updated_at,
    }


def workflow_detail(db: Session, wf: Workflow) -> dict:
    active = db.get(WorkflowVersion, wf.active_version_id) if wf.active_version_id else None
    _, issues = validate(wf.draft_definition)
    return {
        **workflow_base(wf, active.number if active else None),
        "draft_definition": wf.draft_definition,
        "has_unpublished_changes": active is None or _logic(active.definition) != _logic(wf.draft_definition),
        "issues": [i.model_dump() for i in issues],
        "webhook_url": webhook_url(wf),
        "listening": bool(wf.listen_until and wf.listen_until > clock.now()),
        "listen_until": wf.listen_until,
        "sample_input": wf.sample_input,
        "versions": [
            {"number": v.number, "note": v.note, "created_at": v.created_at, "active": v.id == wf.active_version_id}
            for v in sorted(wf.versions, key=lambda v: -v.number)
        ],
    }


def node_catalog() -> list[dict]:
    return [nt.describe() for nt in NODE_TYPES.values()]


def _logic(definition: dict | None) -> dict:
    """The definition without where boxes sit on the canvas: moving a box isn't a change worth publishing."""
    d = definition or {}
    return {"nodes": [{k: v for k, v in n.items() if k != "position"} for n in d.get("nodes", [])],
            "edges": d.get("edges", [])}  # fmt: skip
