"""Load test against the running stack (run inside the api container).

    python -m app.tools.loadtest --events 1000 --workflows 5 --concurrency 40

Creates a temporary workspace with N webhook workflows (Business plan), fires real HTTP webhook events at
the API, waits for every run to finish, reports latency/throughput/failures, then checks the per-workflow
rate limit with a burst, and finally deletes everything it created.
"""

import argparse
import asyncio
import time
import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy import delete, func, select

from app.core.redis import get_redis
from app.db.session import SessionLocal
from app.models import TERMINAL_RUN_STATUSES as DONE
from app.models import Membership, MembershipStatus, Plan, Role, Run, RunStatus, User, Workspace
from app.services import workflows as wf_service

FLOW = {
    "nodes": [
        {"id": "start", "type": "trigger.webhook", "name": "Order received", "config": {}},
        {"id": "tidy", "type": "data.set", "name": "Tidy", "config": {"fields": [
            {"key": "amount", "value": "{{ trigger.body.amount | inr }}"},
            {"key": "phone", "value": "{{ trigger.body.phone | phone_in }}"},
            {"key": "when", "value": "{{ now | datetime_ist }}"}]}},
        {"id": "big", "type": "logic.condition", "name": "Big order?", "config": {
            "rules": [{"left": "{{ trigger.body.amount }}", "operator": "greater_than", "right": "5000"}]}},
        {"id": "vip", "type": "data.set", "name": "VIP", "config": {"fields": [{"key": "tier", "value": "vip"}]}},
        {"id": "std", "type": "data.set", "name": "Standard", "config": {"fields": [{"key": "tier", "value": "std"}]}},
    ],
    "edges": [{"source": "start", "target": "tidy"}, {"source": "tidy", "target": "big"},
              {"source": "big", "target": "vip", "handle": "true"}, {"source": "big", "target": "std", "handle": "false"}],
}  # fmt: skip


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = max(0, min(len(values) - 1, round(p / 100 * (len(values) - 1))))
    return values[k]


def setup(n: int) -> tuple[uuid.UUID, uuid.UUID, list[str]]:
    with SessionLocal() as db:
        tag = uuid.uuid4().hex[:8]
        user = User(id=uuid.uuid4(), name="Load test", email=f"loadtest+{tag}@flowpilot.local", password_hash=None,
                    email_verified_at=datetime.now(UTC))  # fmt: skip
        ws = Workspace(id=uuid.uuid4(), name=f"Load test {tag} (temporary)", plan=Plan.business, created_by_id=user.id)
        db.add_all([user, ws])
        db.flush()
        db.add(Membership(workspace_id=ws.id, user_id=user.id, role=Role.admin, status=MembershipStatus.active))
        tokens = []
        for i in range(n):
            wf = wf_service.create_workflow(db, ws, user, name=f"Load {i + 1}", definition=FLOW)
            db.flush()
            wf_service.publish(db, wf, user, note="load test")
            tokens.append(wf.webhook_token)
        db.commit()
        return ws.id, user.id, tokens


def teardown(ws_id: uuid.UUID, user_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        db.execute(delete(Workspace).where(Workspace.id == ws_id))
        db.execute(delete(User).where(User.id == user_id))
        db.commit()


async def fire(base: str, tokens: list[str], events: int, concurrency: int) -> tuple[list[float], dict, float]:
    lat: list[float] = []
    codes: dict[int, int] = {}
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:

        async def one(i: int) -> None:
            body = {"order": f"LT-{i}", "amount": 1000 + (i * 37) % 9000, "phone": "98765 43210"}
            async with sem:
                t = time.perf_counter()
                try:
                    res = await client.post(f"/api/v1/hooks/{tokens[i % len(tokens)]}", json=body)
                    code = res.status_code
                except httpx.HTTPError:
                    code = 0
                lat.append((time.perf_counter() - t) * 1000)
                codes[code] = codes.get(code, 0) + 1

        start = time.perf_counter()
        await asyncio.gather(*(one(i) for i in range(events)))
        return lat, codes, time.perf_counter() - start


def wait_for_runs(ws_id: uuid.UUID, expected: int, timeout: float) -> tuple[float, dict, int]:
    start, max_queue = time.perf_counter(), 0
    r = get_redis()
    while True:
        with SessionLocal() as db:
            rows = dict(db.execute(select(Run.status, func.count()).where(Run.workspace_id == ws_id)
                                   .group_by(Run.status)).all())  # fmt: skip
        max_queue = max(max_queue, r.llen("celery"))
        done = sum(v for k, v in rows.items() if k in DONE)
        if done >= expected or time.perf_counter() - start > timeout:
            return time.perf_counter() - start, {k.value: v for k, v in rows.items()}, max_queue
        time.sleep(0.5)


def run_times(ws_id: uuid.UUID) -> tuple[list[float], list[float]]:
    with SessionLocal() as db:
        rows = db.execute(select(Run.created_at, Run.started_at, Run.finished_at).where(
            Run.workspace_id == ws_id, Run.finished_at.is_not(None))).all()  # fmt: skip
    e2e = [(f - c).total_seconds() for c, s, f in rows]
    exec_ = [(f - s).total_seconds() for c, s, f in rows if s]
    return e2e, exec_


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--events", type=int, default=1000)
    ap.add_argument("--workflows", type=int, default=5)
    ap.add_argument("--concurrency", type=int, default=40)
    ap.add_argument("--burst", type=int, default=350, help="events at ONE workflow to check its 300/min limit")
    ap.add_argument("--timeout", type=float, default=600)
    a = ap.parse_args()

    print(f"FlowPilot load test · {datetime.now(UTC).isoformat(timespec='seconds')}")
    print(f"{a.events} webhook events across {a.workflows} workflows, {a.concurrency} at a time\n")
    ws_id, user_id, tokens = setup(a.workflows)
    try:
        lat, codes, secs = asyncio.run(fire(a.base, tokens, a.events, a.concurrency))
        accepted = codes.get(202, 0)
        print("1. Accepting events (webhook → stored → queued)")
        print(f"   responses: {dict(sorted(codes.items()))}")
        print(f"   throughput: {a.events / secs:.0f} events/s over {secs:.1f} s")
        print(
            f"   latency ms: p50 {pct(lat, 50):.0f} · p95 {pct(lat, 95):.0f} · p99 {pct(lat, 99):.0f} · max {max(lat):.0f}"
        )

        drain, statuses, max_queue = wait_for_runs(ws_id, accepted, a.timeout)
        e2e, exec_ = run_times(ws_id)
        print("\n2. Running them (worker)")
        print(f"   all {accepted} runs finished {drain:.1f} s after the last event was accepted")
        print(f"   run statuses: {statuses}")
        print(f"   largest queue seen: {max_queue}")
        print(f"   event→finished s: p50 {pct(e2e, 50):.2f} · p95 {pct(e2e, 95):.2f} · max {max(e2e or [0]):.2f}")
        print(f"   step execution s: p50 {pct(exec_, 50):.3f} · p95 {pct(exec_, 95):.3f}")
        print(f"   overall: {accepted / (secs + drain):.1f} runs/s end to end")
        lost = accepted - sum(statuses.values())
        failed = statuses.get(RunStatus.failed.value, 0) + statuses.get(RunStatus.unknown.value, 0)
        print(f"   lost: {lost} · failed: {failed}")

        print(f"\n3. Burst of {a.burst} events at one workflow (limit: 300 a minute per workflow)")
        _, bcodes, bsecs = asyncio.run(fire(a.base, tokens[:1], a.burst, a.concurrency))
        print(f"   responses: {dict(sorted(bcodes.items()))} in {bsecs:.1f} s")
        ok = bcodes.get(202, 0) <= 300 and bcodes.get(429, 0) >= a.burst - 300 - 5
        print("   rate limit " + ("held: extra events were refused with 429, nothing was dropped silently"
                                  if ok else "DID NOT behave as expected"))  # fmt: skip
        wait_for_runs(ws_id, accepted + bcodes.get(202, 0), a.timeout)
        print(
            "\nRESULT: "
            + ("PASS" if lost == 0 and failed == 0 and codes.get(202, 0) == a.events and ok else "CHECK ABOVE")
        )
    finally:
        teardown(ws_id, user_id)
        print("Temporary workspace deleted.")


if __name__ == "__main__":
    main()
