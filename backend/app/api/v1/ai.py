"""FlowPilot AI endpoints: status and usage, generate a workflow from text, explain a failure, apply a fix."""

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field

from app.api.deps import DB, Editor, Viewer, client_ip
from app.core import ratelimit
from app.services import ai, ai_builder
from app.services import runs as run_service
from app.services import workflows as wf_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["ai"])


@router.get("/ai/status")
def ai_status(access: Viewer, db: DB, check: bool = False) -> dict:
    """Usage this month; with check=true, also confirms the Groq key works."""
    out = ai.usage(db, access.workspace)
    if check:
        out["check"] = ai.check()
    return out


class GenerateIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


@router.post("/ai/generate", status_code=status.HTTP_201_CREATED)
def generate(body: GenerateIn, request: Request, access: Editor, db: DB) -> dict:
    ratelimit.hit(f"ai:generate:{access.user.id}", limit=30, window_seconds=3600)
    wf, notes = ai_builder.generate(db, access.workspace, access.user, body.prompt, ip=client_ip(request))
    db.commit()
    return {"workflow": wf_service.workflow_detail(db, wf), "notes": notes}


class ExplainIn(BaseModel):
    refresh: bool = False


@router.post("/runs/{run_id}/explain")
def explain(run_id: str, body: ExplainIn, access: Viewer, db: DB) -> dict:
    ratelimit.hit(f"ai:explain:{access.user.id}", limit=60, window_seconds=3600)
    run = run_service.get_run(db, access.workspace, run_id)
    result = ai_builder.explain(db, run, access.user, refresh=body.refresh)
    db.commit()
    return result


@router.post("/runs/{run_id}/apply-fix", status_code=status.HTTP_202_ACCEPTED)
def apply_fix(run_id: str, request: Request, access: Editor, db: DB) -> dict:
    run = run_service.get_run(db, access.workspace, run_id)
    new = ai_builder.apply_fix(db, run, access.user, ip=client_ip(request))
    db.commit()
    run_service.enqueue(new)
    return run_service.run_summary(new, "")
