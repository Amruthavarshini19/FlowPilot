"""Try one step on its own (editor "Test this step") and list the data a step can use (variable picker).

A step test uses the workflow's sample trigger data and the real outputs of earlier steps from the latest
run of this workflow, so what you see is what the step would really do. It runs as a test: emails go to you
marked [TEST], Slack and writing HTTP calls only send if the step allows it in tests. Nothing is stored as a
run. Steps that wait (delays, approvals) or repeat (loops) can't be tried alone.
"""

import time
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.engine import clock, templating
from app.engine.errors import StepError
from app.engine.executor import _mask
from app.engine.nodes import NODE_TYPES, NodeResult, RunContext
from app.models import Run, User, Workflow
from app.services import secrets as secret_service

NOT_ALONE = {"logic.delay": "waits", "logic.approval": "waits for a person", "logic.loop": "repeats other steps"}


def _latest_context(db: Session, wf: Workflow) -> tuple[dict, str | None]:
    """Earlier steps' real outputs, newest first, merged over the last 10 runs (test or live), so a branch the
    latest run didn't take still has an example."""
    merged: dict = {}
    newest = None
    for run in db.scalars(select(Run).where(Run.workflow_id == wf.id).order_by(Run.created_at.desc()).limit(10)):
        steps = (run.context or {}).get("steps") or {}
        if steps and newest is None:
            newest = run.short_id
        for k, v in steps.items():
            merged.setdefault(k, v)
    return merged, newest


def sample_trigger(wf: Workflow, override: dict | None = None) -> dict:
    if override is not None:
        return {"body": override, "query": {}, "headers": {}, "method": "TEST"}
    s = wf.sample_input or {}
    return {"body": s.get("body", {}), "query": s.get("query", {}), "headers": s.get("headers", {}), "method": "TEST"}


def test_step(db: Session, wf: Workflow, user: User, node_id: str, *, config: dict | None, body: dict | None) -> dict:
    node = next((n for n in (wf.draft_definition or {}).get("nodes", []) if n["id"] == node_id), None)
    if node is None:
        raise AppError("That step isn't in the workflow.", code="no_step", status_code=404)
    nt = NODE_TYPES.get(node["type"])
    if nt is None or node["type"].startswith("trigger."):
        raise AppError("Pick an action step to test. The trigger's sample data is what the steps receive.",
                       code="not_testable")  # fmt: skip
    if node["type"] in NOT_ALONE:
        raise AppError(f"This step {NOT_ALONE[node['type']]}, so it can only be tried in a full test run.",
                       code="not_testable")  # fmt: skip
    steps, from_run = _latest_context(db, wf)
    secret_values = secret_service.load(db, wf.workspace_id)
    now = clock.now()
    vars_ = {"trigger": sample_trigger(wf, body), "steps": steps,
             "workflow": {"id": str(wf.id), "name": wf.name}, "run": {"id": "run_STEPTEST", "is_test": True},
             "now": now.isoformat(), "today": templating.date_ist(now), "secrets": secret_values}  # fmt: skip
    hide = list(secret_values.values())
    raw = config if config is not None else node.get("config", {})
    out: dict[str, Any] = {"step": {"id": node_id, "name": node.get("name") or nt.label},
                           "used": {"trigger": "your sample data" if body is None else "the data you entered",
                                    "steps_from_run": from_run}}  # fmt: skip
    started = time.monotonic()
    try:
        resolved = templating.resolve(raw, vars_)
        out["input"] = secret_service.hide(_mask(resolved), hide)
        cfg = nt.parse_config(resolved)
        result = nt().execute(cfg, RunContext(vars=vars_, is_test=True, tester_email=user.email,
                                              workspace_id=str(wf.workspace_id), node_id=node_id))  # fmt: skip
    except templating.TemplateProblem as exc:
        out.update(ok=False, error={"code": "TEMPLATE_ERROR", "message": str(exc), "kind": "permanent"})
    except ValidationError as exc:
        msg = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
        out.update(ok=False, error={"code": "BAD_SETTINGS", "kind": "permanent",
                                    "message": f"After filling in the data, the settings aren't valid: {msg}"})  # fmt: skip
    except StepError as exc:
        out.update(ok=False, error={"code": exc.code, "kind": exc.kind,
                                    "message": secret_service.hide(exc.message, hide)})  # fmt: skip
    else:
        if not isinstance(result, NodeResult):
            raise AppError("This step waits, so it can only be tried in a full test run.", code="not_testable")
        out.update(ok=True, output=secret_service.hide(result.output, hide), handle=result.handle)
    out["duration_ms"] = int((time.monotonic() - started) * 1000)
    return out


def _paths(value: Any, prefix: str, out: list, depth: int = 0) -> None:
    if len(out) >= 80 or depth > 4:
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(k, str) and k.isidentifier():
                _paths(v, f"{prefix}.{k}", out, depth + 1)
        return
    example = value if isinstance(value, int | float | bool) or value is None else str(value)[:60]
    if isinstance(value, list):
        example = f"list of {len(value)}"
    out.append({"path": prefix, "example": example})


def variables(db: Session, wf: Workflow) -> dict:
    """Every piece of data a step can insert, with a real example value, for the picker."""
    trig: list = []
    _paths(sample_trigger(wf)["body"], "trigger.body", trig)
    steps, from_run = _latest_context(db, wf)
    nodes = {n["id"]: n for n in (wf.draft_definition or {}).get("nodes", [])}
    groups = []
    for nid, n in nodes.items():
        if n["type"].startswith("trigger."):
            continue
        fields: list = []
        _paths(steps.get(nid, {}), f"steps.{nid}", fields)
        groups.append({"id": nid, "name": n.get("name") or nid, "fields": fields})
    always = [{"path": "now", "example": "now, as a timestamp", "filter": "datetime_ist"},
              {"path": "today", "example": templating.date_ist(clock.now())},
              {"path": "workflow.name", "example": wf.name}, {"path": "run.id", "example": "run_1A2B3C4D"}]  # fmt: skip
    return {"trigger": trig, "steps": groups, "general": always, "from_run": from_run,
            "has_sample": bool((wf.sample_input or {}).get("body"))}  # fmt: skip
