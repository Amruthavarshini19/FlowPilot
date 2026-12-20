import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import DB, Editor, Viewer, client_ip
from app.core import crypto, ratelimit
from app.engine import templates
from app.services import runs as run_service
from app.services import workflows as wf_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["workflows"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class CreateWorkflowIn(BaseModel):
    name: Name | None = None
    template_key: str | None = None
    definition: dict[str, Any] | None = None
    description: str | None = Field(default=None, max_length=500)


class UpdateWorkflowIn(BaseModel):
    name: Name | None = None
    description: str | None = Field(default=None, max_length=500)
    definition: dict[str, Any] | None = None


class PublishIn(BaseModel):
    note: str | None = Field(default=None, max_length=200)


class RunInputIn(BaseModel):
    body: dict[str, Any] | None = None


class ImportIn(BaseModel):
    name: Name | None = None
    definition: dict[str, Any]
    description: str | None = Field(default=None, max_length=500)


# ---- Catalogues -----------------------------------------------------------------------


@router.get("/node-types")
def node_types(access: Viewer) -> list[dict]:
    """Every block, with the form fields the editor should show for it."""
    return wf_service.node_catalog()


@router.get("/templates")
def list_templates(access: Viewer) -> list[dict]:
    return templates.list_templates()


# ---- Workflows ------------------------------------------------------------------------


@router.get("/workflows")
def list_workflows(access: Viewer, db: DB) -> list[dict]:
    return wf_service.summaries(db, access.workspace)


@router.post("/workflows", status_code=status.HTTP_201_CREATED)
def create_workflow(body: CreateWorkflowIn, request: Request, access: Editor, db: DB) -> dict:
    ratelimit.hit(f"wf:create:{access.workspace.id}", limit=60, window_seconds=3600)
    wf = wf_service.create_workflow(
        db, access.workspace, access.user, name=body.name, template_key=body.template_key,
        definition=body.definition, description=body.description, ip=client_ip(request),
    )  # fmt: skip
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.post("/workflows/import", status_code=status.HTTP_201_CREATED)
def import_workflow(body: ImportIn, request: Request, access: Editor, db: DB) -> dict:
    wf = wf_service.create_workflow(db, access.workspace, access.user, name=body.name or "Imported workflow",
                                    definition=body.definition, description=body.description,
                                    ip=client_ip(request))  # fmt: skip
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.get("/workflows/{workflow_id}")
def get_workflow(workflow_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return wf_service.workflow_detail(db, wf_service.get_workflow(db, access.workspace, workflow_id))


@router.patch("/workflows/{workflow_id}")
def update_workflow(workflow_id: uuid.UUID, body: UpdateWorkflowIn, request: Request, access: Editor, db: DB) -> dict:
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    wf_service.update_draft(db, wf, access.user, definition=body.definition, name=body.name,
                            description=body.description, ip=client_ip(request))  # fmt: skip
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.delete("/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workflow(workflow_id: uuid.UUID, request: Request, access: Editor, db: DB) -> None:
    from app.services import audit

    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    audit.record(db, "workflow.deleted", actor_id=access.user.id, workspace_id=wf.workspace_id,
                 object_type="workflow", object_id=wf.id, summary={"name": wf.name}, ip=client_ip(request))  # fmt: skip
    db.delete(wf)
    db.commit()


@router.post("/workflows/{workflow_id}/publish")
def publish(workflow_id: uuid.UUID, body: PublishIn, request: Request, access: Editor, db: DB) -> dict:
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    wf_service.publish(db, wf, access.user, note=body.note, ip=client_ip(request))
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.post("/workflows/{workflow_id}/pause")
def pause(workflow_id: uuid.UUID, request: Request, access: Editor, db: DB) -> dict:
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    wf_service.set_paused(db, wf, access.user, True, ip=client_ip(request))
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.post("/workflows/{workflow_id}/resume")
def resume(workflow_id: uuid.UUID, request: Request, access: Editor, db: DB) -> dict:
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    wf_service.set_paused(db, wf, access.user, False, ip=client_ip(request))
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.post("/workflows/{workflow_id}/versions/{number}/restore")
def restore_version(workflow_id: uuid.UUID, number: int, request: Request, access: Editor, db: DB) -> dict:
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    wf_service.rollback(db, wf, access.user, number, ip=client_ip(request))
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.post("/workflows/{workflow_id}/listen")
def listen(workflow_id: uuid.UUID, access: Editor, db: DB) -> dict:
    """For the next 5 minutes, the webhook URL accepts a test event even if the workflow isn't live."""
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    wf_service.listen_for_test_event(wf, access.user)
    db.commit()
    return wf_service.workflow_detail(db, wf)


@router.get("/workflows/{workflow_id}/webhook-secret")
def webhook_secret(workflow_id: uuid.UUID, access: Editor, db: DB) -> dict:
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    return {"secret": crypto.decrypt(wf.webhook_secret_enc), "header": "X-FlowPilot-Signature",
            "format": "sha256=<hex HMAC-SHA256 of the raw request body>"}  # fmt: skip


@router.get("/workflows/{workflow_id}/export")
def export_workflow(workflow_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return wf_service.export(wf_service.get_workflow(db, access.workspace, workflow_id))


@router.post("/workflows/{workflow_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate(workflow_id: uuid.UUID, request: Request, access: Editor, db: DB) -> dict:
    src = wf_service.get_workflow(db, access.workspace, workflow_id)
    wf = wf_service.create_workflow(db, access.workspace, access.user, name=f"{src.name} (copy)"[:120],
                                    definition=src.draft_definition, description=src.description,
                                    ip=client_ip(request))  # fmt: skip
    wf.sample_input = src.sample_input
    db.commit()
    return wf_service.workflow_detail(db, wf)


# ---- Starting runs --------------------------------------------------------------------


@router.post("/workflows/{workflow_id}/test", status_code=status.HTTP_202_ACCEPTED)
def test_run(workflow_id: uuid.UUID, body: RunInputIn, access: Editor, db: DB) -> dict:
    """Run the current draft with sample data. Emails go to you, marked [TEST]."""
    ratelimit.hit(f"test:{access.user.id}", limit=60, window_seconds=3600)
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    run = run_service.test_run(db, wf, access.user, body.body)
    db.commit()
    run_service.enqueue(run)
    return run_service.run_summary(run, wf.name)


@router.post("/workflows/{workflow_id}/run", status_code=status.HTTP_202_ACCEPTED)
def run_now(workflow_id: uuid.UUID, body: RunInputIn, access: Editor, db: DB) -> dict:
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    run = run_service.run_now(db, wf, access.user, body.body)
    db.commit()
    run_service.enqueue(run)
    return run_service.run_summary(run, wf.name)


class StepTestIn(BaseModel):
    config: dict | None = None  # the settings as currently typed (may be unsaved)
    body: dict | None = None  # trigger data to use instead of the saved sample


@router.post("/workflows/{workflow_id}/steps/{node_id}/test")
def test_step(workflow_id: uuid.UUID, node_id: str, body: StepTestIn, access: Editor, db: DB) -> dict:
    """Try one step with sample data and the latest run's earlier outputs. Nothing is saved as a run."""
    from app.services import step_test

    ratelimit.hit(f"step-test:{access.user.id}", limit=120, window_seconds=3600)
    wf = wf_service.get_workflow(db, access.workspace, workflow_id)
    return step_test.test_step(db, wf, access.user, node_id, config=body.config, body=body.body)


@router.get("/workflows/{workflow_id}/variables")
def list_variables(workflow_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    from app.services import step_test

    return step_test.variables(db, wf_service.get_workflow(db, access.workspace, workflow_id))
