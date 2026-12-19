"""The public webhook endpoint: other apps and forms POST here to start a workflow.

Research doc §3.1: unique URL per workflow, optional signature check, accepts JSON (and forms),
answers quickly, then processes in the background; the raw payload is stored for replay.
"""

import hashlib
import hmac
import json
from urllib.parse import parse_qsl

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.core import crypto, ratelimit
from app.core.errors import AppError, NotFound
from app.db.session import SessionLocal
from app.engine import clock
from app.engine.graph import Graph
from app.engine.nodes import WebhookConfig
from app.models import Workflow, WorkflowStatus, WorkflowVersion
from app.services import runs as run_service

router = APIRouter(prefix="/hooks", tags=["webhooks"])

MAX_BODY_BYTES = 256 * 1024
KEEP_HEADERS = ("content-type", "user-agent", "x-")
SECRET_HEADERS = ("authorization", "cookie", "x-flowpilot-signature", "x-api-key")


def _parse_body(raw: bytes, content_type: str) -> object:
    if not raw:
        return {}
    text = raw.decode("utf-8", errors="replace")
    if "json" in content_type or text.lstrip()[:1] in ("{", "["):
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise AppError(f"The body isn't valid JSON: {exc.msg} (line {exc.lineno}).", code="invalid_json") from exc
    if "x-www-form-urlencoded" in content_type:
        return dict(parse_qsl(text, keep_blank_values=True))
    return {"text": text}


def _dig(data: dict, path: str):
    cur: object = data
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


@router.post("/{token}", status_code=status.HTTP_202_ACCEPTED)
async def receive(token: str, request: Request):
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise AppError("The request body is larger than 256 KB.", code="payload_too_large", status_code=413)
    # The database work is blocking: do it in the thread pool so one slow insert doesn't hold up every other
    # incoming event (load test: this cut webhook latency under concurrency several times over).
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(_store_event, token, request, raw)


def _store_event(token: str, request: Request, raw: bytes):
    with SessionLocal() as db:
        wf = db.scalar(select(Workflow).where(Workflow.webhook_token == token))
        if wf is None:
            raise NotFound("No workflow uses this webhook address.")
        ratelimit.hit(f"hook:{wf.id}", limit=300, window_seconds=60,
                      message="Too many events for this workflow. Slow down and retry.")  # fmt: skip

        now = clock.now()
        listening = wf.listen_until is not None and wf.listen_until > now
        live = wf.status == WorkflowStatus.active and wf.trigger_type == "webhook" and wf.active_version_id
        if not live and not listening:
            msg = (
                "This workflow is paused."
                if wf.status == WorkflowStatus.paused
                else "This workflow isn't switched on yet. Publish it, or click “Listen for a test event”."
            )
            raise AppError(msg, code="workflow_not_live", status_code=409)

        version = db.get(WorkflowVersion, wf.active_version_id) if live else None
        definition = version.definition if live else wf.draft_definition
        trigger = Graph.load(definition).trigger
        cfg = WebhookConfig.model_validate(trigger.config if trigger else {})

        if cfg.signature_required:
            secret = crypto.decrypt(wf.webhook_secret_enc).encode()
            expected = "sha256=" + hmac.new(secret, raw, hashlib.sha256).hexdigest()
            given = request.headers.get("x-flowpilot-signature", "")
            if not hmac.compare_digest(expected, given):
                raise AppError("Signature missing or wrong.", code="bad_signature", status_code=401)

        body = _parse_body(raw, request.headers.get("content-type", "").lower())
        headers = {k: v for k, v in request.headers.items()
                   if k.startswith(KEEP_HEADERS) and k not in SECRET_HEADERS}  # fmt: skip
        payload = {"body": body, "query": dict(request.query_params), "headers": headers, "method": "POST",
                   "received_at": now.isoformat()}  # fmt: skip

        key = request.headers.get("idempotency-key")
        if not key and cfg.idempotency_field:
            value = _dig(payload, cfg.idempotency_field)
            key = f"{cfg.idempotency_field}:{value}" if value not in (None, "") else None

        if live:
            run, created = run_service.create_run(
                db, wf, trigger_type="webhook", input=payload, is_test=False,
                definition=definition, version=version, idempotency_key=key,
            )  # fmt: skip
        else:
            # Test event: saved as this workflow's sample data and run once as a test.
            wf.sample_input = {k: payload[k] for k in ("body", "query", "headers")}
            wf.listen_until = None
            run, created = run_service.create_run(db, wf, trigger_type="webhook", input=payload, is_test=True,
                                                  definition=definition, version=None,
                                                  started_by=wf.listen_by_id)  # fmt: skip
        db.commit()
        if created:
            run_service.enqueue(run)
        result = {"run_id": run.short_id, "status": run.status.value, "duplicate": not created, "test": run.is_test}
    return JSONResponse(result, status_code=202 if created else 200)
