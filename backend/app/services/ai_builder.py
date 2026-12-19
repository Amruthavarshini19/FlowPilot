"""FlowPilot AI for building and fixing workflows (research doc §3.5 P0, journeys A9-A10 and B1-B2).

- generate: a sentence becomes a draft workflow. The answer is validated against the real block catalogue
  (types, exits, settings) before anything is saved; unknown blocks or broken arrows are sent back to the
  model once, then refused. Settings the person must choose (sheet, Slack channel) stay as visible issues.
- explain: a failed run gets a plain-language cause and fix. A suggested settings change is checked against
  the block's own settings model and is never applied without a click.
- apply_fix: the click. It publishes a new version with the one change, logs it, and replays the run.
"""

import json
from copy import deepcopy
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError as BadRequest
from app.core.errors import Conflict
from app.engine.graph import validate
from app.engine.nodes import NODE_TYPES, config_errors
from app.models import Connection, ConnectionStatus, Run, RunStatus, StepRun, StepStatus, User, Workflow, Workspace
from app.services import ai, audit
from app.services import runs as run_service
from app.services import workflows as wf_service

# ---- Generate ----------------------------------------------------------------------------

_SKIP_FIELD_KINDS = {"json"}


def catalogue() -> list[dict]:
    """The blocks, compact enough for a prompt."""
    out = []
    for nt in NODE_TYPES.values():
        d = nt.describe()
        fields = []
        for f in d["fields"]:
            if f["kind"] in _SKIP_FIELD_KINDS:
                continue
            item = {"key": f["key"], "kind": f["kind"]}
            if f.get("required"):
                item["required"] = True
            if f.get("options"):
                item["options"] = [o["value"] for o in f["options"]][:15]
            if f.get("provider"):
                item["provider"] = f["provider"]
            if f.get("operators"):
                item["operators"] = [o["value"] for o in f["operators"]]
            fields.append(item)
        exits = d["handles"]
        if d.get("dynamic_handles"):
            exits = ["<one per label, lowercase with _>", *d["dynamic_handles"]["extra"]]
        out.append({"type": d["type"], "does": d["description"], "exits": exits, "fields": fields})
    return out


GUIDE = """How FlowPilot workflows work:
- A workflow is JSON: {"nodes": [...], "edges": [...]}. Each node: {"id": "lower_snake_case", "type": "<block type>",
  "name": "<short plain-English step name>", "config": {<field key>: value}}.
- Exactly one trigger (a type starting with "trigger."), and it must be first. Every other step is reached by arrows.
- Edges: {"source": "<id>", "target": "<id>", "handle": "<exit>"}. Use "next" unless the block lists other exits.
  Every exit of a branching block should lead somewhere useful, or be left without an arrow to end that path.
- No circles. To repeat something per item use logic.loop ("each" path then "done").
- Values can use variables: {{ trigger.body.<field> }} for webhook data, {{ steps.<step id>.<output> }} for an earlier
  step's output, {{ now | datetime_ist }}, {{ today }}. Filters: inr (₹ format), phone_in, date_ist, default('x').
  AI classify outputs label, confidence, reason, urgency; AI summarise outputs summary and bullets; AI extract outputs
  each field by name plus missing; email outputs sent; sheets add_row outputs row.
- keyvalue fields are lists like [{"key": "Name", "value": "{{ trigger.body.name }}"}].
  rules fields are lists like [{"left": "{{ trigger.body.amount }}", "operator": "greater_than", "right": "5000"}].
- connection fields: use an id from the connections list for that provider, or "" if none fits (the person picks).
- Sheet ids, emails you don't know and similar: leave "" so the person fills them in; never invent them.
  The owner's email is given; use it when the request says "me" or "the owner".
- India: amounts in ₹, times in IST. Keep names short and clear. Use as few steps as do the job (2-12).
- For anything sent to customers that the AI wrote or decided, put a logic.approval step before the send if the
  person asked for review or approval."""


class GenNode(BaseModel):
    id: str = Field(max_length=64)
    type: str
    name: str = Field(default="", max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)


class GenEdge(BaseModel):
    source: str
    target: str
    handle: str = "next"


class GenAnswer(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=400)
    nodes: list[GenNode] = Field(min_length=2, max_length=25)
    edges: list[GenEdge] = Field(default_factory=list, max_length=60)
    notes: list[str] = Field(default_factory=list, max_length=6)


def _connections(db: Session, workspace: Workspace) -> list[dict]:
    rows = db.scalars(select(Connection).where(Connection.workspace_id == workspace.id,
                                               Connection.status == ConnectionStatus.healthy,
                                               Connection.provider != "secret")).all()  # fmt: skip
    return [{"id": str(c.id), "provider": c.provider, "name": c.account} for c in rows]


def _definition(a: GenAnswer) -> dict:
    return wf_service.with_defaults({"nodes": [n.model_dump() for n in a.nodes],
                                     "edges": [e.model_dump() for e in a.edges]})  # fmt: skip


def generate(
    db: Session, workspace: Workspace, user: User, prompt: str, ip: str | None = None
) -> tuple[Workflow, list]:
    prompt = prompt.strip()
    if len(prompt) < 8:
        raise BadRequest("Describe the workflow in a sentence or two.")
    conns = _connections(db, workspace)
    conn_ids = {c["id"] for c in conns}
    system = ("You design automation workflows for FlowPilot, a workflow tool for Indian small businesses. "
              "Turn the person's request into a workflow using ONLY the blocks listed. " + GUIDE +
              '\nReply with JSON: {"name": "...", "description": "<one sentence>", "nodes": [...], "edges": [...], '
              '"notes": ["<what the person still has to fill in or decide, in plain words>"]}.')  # fmt: skip
    user_msg = (f"Blocks:\n{json.dumps(catalogue(), ensure_ascii=False)}\n\n"
                f"Connections:\n{json.dumps(conns)}\nOwner email: {user.email}\n\n"
                f"Request:\n\"\"\"\n{ai.clip(ai.redact(prompt), 3000)}\n\"\"\"")  # fmt: skip
    tries = {"n": 0}

    def check(a: GenAnswer) -> str | None:
        tries["n"] += 1
        unknown = [n.type for n in a.nodes if n.type not in NODE_TYPES]
        if unknown:
            return f"these block types don't exist: {', '.join(sorted(set(unknown)))}. Use only listed types."
        bad_conn = [n.id for n in a.nodes for k, v in n.config.items()
                    if k == "connection_id" and v and str(v) not in conn_ids]  # fmt: skip
        if bad_conn:
            return f'connection_id must be one of the listed connection ids or "" (steps: {", ".join(bad_conn)})'
        _, issues = validate(_definition(a))
        structure = [i.message for i in issues if i.kind == "structure"]
        if structure:
            return "the workflow has problems: " + "; ".join(structure[:6])
        settings = [i.message for i in issues if i.kind == "settings" and "connection" not in i.message.lower()
                    and "channel" not in i.message.lower()]  # fmt: skip
        if settings and tries["n"] == 1:  # one chance to fix wrong option values; then leave them to the person
            return "some settings aren't valid: " + "; ".join(settings[:6])
        return None

    try:
        a = ai.ask(workspace_id=workspace.id, user_id=user.id, kind="generate", system=system, user=user_msg,
                   schema=GenAnswer, check=check, max_tokens=3500, temperature=0.2)  # fmt: skip
    except ai.AIError as exc:
        raise BadRequest(exc.message, code=exc.code) from exc
    definition = _definition(a)
    for n in definition["nodes"]:  # connection ids were checked above; strip anything else unexpected
        if n.get("config", {}).get("connection_id") and n["config"]["connection_id"] not in conn_ids:
            n["config"]["connection_id"] = ""
    wf = wf_service.create_workflow(db, workspace, user, name=a.name, definition=definition,
                                    description=a.description or None, ip=ip)  # fmt: skip
    audit.record(db, "workflow.generated", actor_id=user.id, workspace_id=workspace.id, object_type="workflow",
                 object_id=wf.id, summary={"name": wf.name, "prompt": prompt[:300], "steps": len(a.nodes)},
                 ip=ip)  # fmt: skip
    return wf, [n.strip() for n in a.notes if n.strip()]


# ---- Explain failure ---------------------------------------------------------------------


class FixChange(BaseModel):
    node_id: str
    field: str
    value: Any = None
    why: str = Field(default="", max_length=300)


class ExplainAnswer(BaseModel):
    cause: str = Field(min_length=1, max_length=600)
    fix: str = Field(min_length=1, max_length=800)
    category: str = Field(pattern=r"^(data|settings|connection|outside_service|flowpilot)$")
    retry_will_help: bool
    change: FixChange | None = None


_SAFE_KINDS = {"text", "textarea", "select", "number", "time", "toggle", "keyvalue", "rules", "multiselect"}
CATEGORY_LABEL = {
    "data": "The incoming data",
    "settings": "A step's settings",
    "connection": "A connected app",
    "outside_service": "An outside service",
    "flowpilot": "FlowPilot itself",
}


def _failed_step(db: Session, run: Run) -> StepRun | None:
    return db.scalar(select(StepRun).where(StepRun.run_id == run.id, StepRun.status == StepStatus.failed)
                     .order_by(StepRun.sequence.desc()).limit(1))  # fmt: skip


def _field_spec(node_type: str, key: str) -> dict | None:
    nt = NODE_TYPES.get(node_type)
    return next((f for f in nt.fields if f["key"] == key), None) if nt else None


def _validate_change(run: Run, change: FixChange | None) -> tuple[dict | None, str | None]:
    """A suggested change is offered only if it targets a real, safe field and the result is valid."""
    if change is None:
        return None, None
    node = next((n for n in (run.definition or {}).get("nodes", []) if n["id"] == change.node_id), None)
    if node is None:
        return None, f"no step with id {change.node_id}"
    spec = _field_spec(node["type"], change.field)
    if spec is None or spec["kind"] not in _SAFE_KINDS:
        return None, f"“{change.field}” isn't a setting of that step that can be changed this way"
    if spec.get("options") and change.value not in [o["value"] for o in spec["options"]]:
        return None, f"“{change.field}” must be one of {[o['value'] for o in spec['options']]}"
    new_config = {**node.get("config", {}), change.field: change.value}
    errs = config_errors(node["type"], new_config)
    if errs:
        return None, f"that value isn't valid: {errs[0]}"
    old = node.get("config", {}).get(change.field)
    if old == change.value:
        return None, "the suggested value is the same as the current one"
    return {"node_id": node["id"], "step_name": node.get("name") or node["id"], "field": change.field,
            "field_label": spec["label"], "old": old, "new": change.value, "why": change.why}, None  # fmt: skip


def _sanitise_config(config: dict, secrets: list[str]) -> dict:
    raw = json.dumps(config, ensure_ascii=False, default=str)
    return json.loads(ai.redact(raw, secrets)) if raw else {}


def explain(db: Session, run: Run, user: User, *, refresh: bool = False) -> dict:
    if run.status not in (RunStatus.failed, RunStatus.unknown) and not run.needs_attention:
        raise BadRequest("Only failed runs or runs that need attention can be explained.")
    if run.explanation and not refresh:
        return run.explanation
    from app.services import secrets as secret_service

    step = _failed_step(db, run)
    wf = db.get(Workflow, run.workflow_id)
    secret_values = list(secret_service.load(db, run.workspace_id).values())
    node = None
    if step is not None:
        node = next((n for n in (run.definition or {}).get("nodes", []) if n["id"] == step.node_id), None)
    nt = NODE_TYPES.get(node["type"]) if node else None
    context = {
        "workflow": wf.name if wf else "",
        "run_status": run.status.value,
        "attention_reason": run.attention_reason,
        "run_error": run.error,
        "failed_step": None
        if step is None
        else {
            "id": step.node_id,
            "name": step.node_name,
            "block": nt.label if nt else step.node_type,
            "block_type": step.node_type,
            "attempts": step.attempts,
            "error": step.error,
            "settings": _sanitise_config(node.get("config", {}), secret_values) if node else {},
            "settings_fields": [
                {
                    "key": f["key"],
                    "label": f["label"],
                    "kind": f["kind"],
                    **({"options": [o["value"] for o in f["options"]]} if f.get("options") else {}),
                }
                for f in (nt.fields if nt else [])
            ],
            "input_after_variables": step.input,
        },  # fmt: skip
        "trigger_data": run.input,
        "steps_before": [
            {"id": s.node_id, "name": s.node_name, "status": s.status.value}
            for s in sorted(run.steps, key=lambda s: s.sequence)
        ][:20],  # fmt: skip
    }
    blob = ai.clip(ai.redact(json.dumps(context, ensure_ascii=False, default=str), secret_values), 9000)
    system = (
        "You explain why a FlowPilot automation run failed, to a small-business owner who is not technical. "
        "Use plain words, no jargon, no blame. Base everything on the data given; if unsure, say what to check. "
        "category: data (the incoming data was wrong or missing), settings (a step's settings), connection (a "
        "connected app's access expired or was removed), outside_service (another website/app was down or refused), "
        "flowpilot (an internal problem). retry_will_help: true only if the same input could succeed later. "
        "If ONE settings change to the failed step would fix it and you are confident, give it as change "
        "{node_id, field (a key from settings_fields), value, why}; otherwise change is null. Never suggest "
        "changing credentials, connections or secrets. "
        'Reply with JSON: {"cause": "<1-2 sentences>", "fix": "<1-3 short sentences, what to do>", "category": "...", '
        '"retry_will_help": true|false, "change": null|{...}}.'
    )
    reasons = {}

    def check(a: ExplainAnswer) -> str | None:
        if a.change is None:
            return None
        ok, why = _validate_change(run, a.change)
        if ok is None:
            reasons["dropped"] = why
            return f"the suggested change can't be used ({why}); fix it or set change to null"
        return None

    try:
        a = ai.ask(workspace_id=run.workspace_id, user_id=user.id, run_id=run.id, node_id=step.node_id if step else None,
                   kind="explain", system=system, user=f"Run details:\n{blob}", schema=ExplainAnswer, check=check,
                   max_tokens=600)  # fmt: skip
    except ai.AIError as exc:
        raise BadRequest(exc.message, code=exc.code) from exc
    change, _ = _validate_change(run, a.change)
    result = {
        "cause": a.cause.strip(),
        "fix": a.fix.strip(),
        "category": a.category,
        "category_label": CATEGORY_LABEL[a.category],
        "retry_will_help": a.retry_will_help,
        "change": change,
        "step": {"id": step.node_id, "name": step.node_name} if step else None,
        "model": ai.current_model(),
    }
    run.explanation = result
    audit.record(db, "run.explained", actor_id=user.id, workspace_id=run.workspace_id, object_type="run",
                 object_id=run.id, summary={"run": run.short_id, "category": a.category})  # fmt: skip
    return result


def apply_fix(db: Session, run: Run, user: User, ip: str | None = None) -> Run:
    """Make the suggested one-field change, log it, and replay the run on it.

    A live run's fix is published as a new version (so the next live runs get it too). A test run, or a
    workflow that was never published, gets the fix in its draft and a new test run, like any other edit.
    """
    change = (run.explanation or {}).get("change")
    if not change:
        raise BadRequest("There's no suggested change to apply for this run.")
    wf = db.get(Workflow, run.workflow_id)
    if wf is None:
        raise BadRequest("The workflow was deleted.")
    publish = not run.is_test and wf.active_version_id is not None
    if publish and wf_service.workflow_detail(db, wf).get("has_unpublished_changes"):
        raise Conflict("This workflow has unpublished edits. Publish or discard them first, then apply the fix.")
    definition = deepcopy(wf.draft_definition)
    node = next((n for n in definition.get("nodes", []) if n["id"] == change["node_id"]), None)
    if node is None:
        raise Conflict("That step isn't in the workflow any more.")
    if node.get("config", {}).get(change["field"]) != change["old"]:
        raise Conflict("That setting has changed since the suggestion was made. Ask for a new explanation.")
    node.setdefault("config", {})[change["field"]] = change["new"]
    errs = config_errors(node["type"], node["config"])
    if errs:
        raise BadRequest(f"The change isn't valid any more: {errs[0]}")
    wf_service.update_draft(db, wf, user, definition=definition, name=None, description=None, ip=ip)
    if publish:
        note = f"Fix suggested by FlowPilot AI for {run.short_id}: {change['step_name']} → {change['field_label']}"
        wf_service.publish(db, wf, user, note=note[:200], ip=ip)
    audit.record(db, "workflow.ai_fix_applied", actor_id=user.id, workspace_id=wf.workspace_id,
                 object_type="workflow", object_id=wf.id,
                 summary={"name": wf.name, "run": run.short_id, "step": change["step_name"],
                          "field": change["field_label"], "old": _short(change["old"]), "new": _short(change["new"]),
                          "published": publish},
                 ip=ip)  # fmt: skip
    db.flush()
    new = run_service.replay(db, run, user, ip=ip)
    run.explanation = {**run.explanation, "applied": {"by": user.email, "new_run": new.short_id, "published": publish}}
    return new


def _short(v: Any) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= 200 else s[:200] + "…"
