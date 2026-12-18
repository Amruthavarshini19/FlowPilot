"""Server-sent events: the run page and runs list update the moment a step finishes, without polling.

The browser opens an EventSource; we check the login once, then forward Redis messages published by
app.services.live. No database connection is held while a stream is open: each update reads the run
with a short-lived session.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator

import redis.asyncio as aioredis
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import ACCESS_COOKIE
from app.core import security
from app.core.config import get_settings
from app.core.errors import Forbidden, NotFound, Unauthorized
from app.db.session import SessionLocal
from app.models import TERMINAL_RUN_STATUSES, Membership, MembershipStatus, User, Workspace
from app.services import live
from app.services import runs as run_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["live"])

PING_SECONDS = 15  # keeps proxies from closing an idle stream
MAX_STREAM_SECONDS = 600  # then the browser reconnects, which re-checks the login and membership
DEBOUNCE_SECONDS = 0.15  # a burst of commits becomes one update
HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


def _check_member(token: str | None, workspace_id: uuid.UUID) -> None:
    if not token:
        raise Unauthorized("Please log in.", code="not_authenticated")
    try:
        user_id = security.decode_access_token(token)
    except security.TokenError as exc:
        raise Unauthorized("Please log in again.", code=exc.code) from exc
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            raise Unauthorized("Please log in again.", code="not_authenticated")
        if not user.is_verified:
            raise Forbidden("Verify your email to continue.", code="email_not_verified")
        member = db.scalar(
            select(Membership.id)
            .join(Workspace, Workspace.id == Membership.workspace_id)
            .where(Membership.workspace_id == workspace_id, Membership.user_id == user.id,
                   Membership.status == MembershipStatus.active)
        )  # fmt: skip
        if member is None:
            raise NotFound("Workspace not found.")


def _run_snapshot(workspace_id: uuid.UUID, run_id: str) -> dict:
    with SessionLocal() as db:
        workspace = db.get(Workspace, workspace_id)
        if workspace is None:
            raise NotFound("Workspace not found.")
        run = run_service.get_run(db, workspace, run_id)
        return run_service.run_detail(db, run)


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, separators=(',', ':'))}\n\n"


async def _messages(request: Request, channel: str) -> AsyncIterator[list[dict] | None]:
    """Yields a batch of messages after each burst, or None when it's time to send a keep-alive."""
    client = aioredis.from_url(get_settings().redis_url, decode_responses=True)
    pubsub = client.pubsub()
    await pubsub.subscribe(channel)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + MAX_STREAM_SECONDS
    last_sent = loop.time()
    try:
        yield []  # subscribed: safe to take the first snapshot now without missing anything
        while loop.time() < deadline:
            if await request.is_disconnected():
                return
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg is None:
                if loop.time() - last_sent >= PING_SECONDS:
                    last_sent = loop.time()
                    yield None
                continue
            batch = [json.loads(msg["data"])]
            await asyncio.sleep(DEBOUNCE_SECONDS)
            while (more := await pubsub.get_message(ignore_subscribe_messages=True, timeout=0)) is not None:
                batch.append(json.loads(more["data"]))
            last_sent = loop.time()
            yield batch
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
        await client.aclose()


@router.get("/runs/{run_id}/events")
async def run_events(workspace_id: uuid.UUID, run_id: str, request: Request) -> StreamingResponse:
    """`event: run` carries the full run (same shape as GET /runs/{id}); `event: end` means it has finished."""
    await run_in_threadpool(_check_member, request.cookies.get(ACCESS_COOKIE), workspace_id)
    first = await run_in_threadpool(_run_snapshot, workspace_id, run_id)  # 404s before the stream starts
    channel = live.run_channel(first["id"])

    async def stream() -> AsyncIterator[str]:
        yield "retry: 3000\n\n"
        async for batch in _messages(request, channel):
            if batch is None:
                yield ": ping\n\n"
                continue
            detail = await run_in_threadpool(_run_snapshot, workspace_id, run_id)
            yield _sse("run", detail)
            if detail["status"] in {s.value for s in TERMINAL_RUN_STATUSES}:
                yield _sse("end", {"status": detail["status"]})
                return

    return StreamingResponse(stream(), media_type="text/event-stream", headers=HEADERS)


@router.get("/events")
async def workspace_events(workspace_id: uuid.UUID, request: Request) -> StreamingResponse:
    """`event: runs` lists runs that just changed, so the runs list and dashboard can refresh."""
    await run_in_threadpool(_check_member, request.cookies.get(ACCESS_COOKIE), workspace_id)
    channel = live.workspace_channel(workspace_id)

    async def stream() -> AsyncIterator[str]:
        yield "retry: 3000\n\n"
        async for batch in _messages(request, channel):
            if batch is None:
                yield ": ping\n\n"
            elif batch:
                latest = {m["run_id"]: m["status"] for m in batch}
                yield _sse("runs", [{"run_id": k, "status": v} for k, v in latest.items()])
            else:
                yield _sse("ready", {})

    return StreamingResponse(stream(), media_type="text/event-stream", headers=HEADERS)
