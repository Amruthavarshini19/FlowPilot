"""Plans, usage metering and limits: runs per month, active workflows, seats, warnings, plan change, retention."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.models import Plan, Run
from app.services import email, plans
from tests.conftest import create_workspace, verified_user
from tests.engine_helpers import api, hook, make_workflow

FLOW = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "In", "config": {}},
                  {"id": "set", "type": "data.set", "name": "Set", "config": {"fields": [{"key": "a", "value": "1"}]}}],
        "edges": [{"source": "start", "target": "set"}]}  # fmt: skip


@pytest.fixture
def starter(client, monkeypatch):
    monkeypatch.setitem(plans.PLANS, Plan.starter, replace(plans.PLANS[Plan.starter], runs=5))
    verified_user(client)
    return create_workspace(client, plan="starter")["id"]


def _notices(subject_part: str) -> list:
    return [m for m in email.outbox if subject_part in m.subject]


def test_runs_warn_at_80_percent_and_stop_at_the_limit(client, starter):
    wf = make_workflow(client, starter, definition=FLOW)
    for i in range(4):
        assert hook(client, wf, {"n": i}).status_code == 202
    [warn] = _notices("80% of its runs")
    assert "4 of 5 runs" in warn.text and "/billing" in warn.text
    assert hook(client, wf, {"n": 4}).status_code == 202
    res = hook(client, wf, {"n": 5})
    assert res.status_code == 429 and res.json()["error"]["code"] == "plan_limit"
    assert "used all 5 runs on the Starter plan" in res.json()["error"]["message"]
    assert len(_notices("all 5 runs")) == 1
    hook(client, wf, {"n": 6})
    assert len(_notices("all 5 runs")) == 1 and len(_notices("80%")) == 1  # once per month, not per event
    # Test runs don't count and still work.
    assert client.post(f"{api(starter)}/workflows/{wf['id']}/test", json={"body": {}}).status_code == 202
    u = client.get(f"{api(starter)}/usage").json()
    assert u["meters"]["runs"] == {"used": 5, "limit": 5, "percent": 100.0, "state": "full"}
    assert sum(d["runs"] for d in u["daily_runs"]) == 5


def test_active_workflow_limit_counts_only_switched_on_ones(client, starter):
    wfs = [make_workflow(client, starter, definition=FLOW, name=f"W{i}") for i in range(3)]
    fourth = make_workflow(client, starter, definition=FLOW, name="W3", publish=False)
    res = client.post(f"{api(starter)}/workflows/{fourth['id']}/publish", json={})
    assert res.status_code == 409 and "allows 3 active workflows" in res.json()["error"]["message"]
    # Publishing changes to an already-live workflow is always fine.
    assert client.post(f"{api(starter)}/workflows/{wfs[0]['id']}/publish", json={}).status_code == 200
    client.post(f"{api(starter)}/workflows/{wfs[0]['id']}/pause")
    assert client.post(f"{api(starter)}/workflows/{fourth['id']}/publish", json={}).status_code == 200
    assert client.post(f"{api(starter)}/workflows/{wfs[0]['id']}/resume").status_code == 409


def test_seats_include_pending_invitations(client, starter):
    assert (
        client.post(f"{api(starter)}/invitations", json={"email": "a@example.com", "role": "viewer"}).status_code == 201
    )
    # Re-sending to the same person doesn't use another seat.
    assert (
        client.post(f"{api(starter)}/invitations", json={"email": "a@example.com", "role": "editor"}).status_code == 201
    )
    res = client.post(f"{api(starter)}/invitations", json={"email": "b@example.com", "role": "viewer"})
    assert res.status_code == 409 and "includes 2 team members" in res.json()["error"]["message"]


def test_admins_change_plan_and_it_is_audited(client, starter):
    u = client.get(f"{api(starter)}/usage").json()
    assert u["plan"]["key"] == "starter" and [p["key"] for p in u["plans"]] == ["starter", "pro", "business"]
    pro = next(p for p in u["plans"] if p["key"] == "pro")
    assert pro["price_paise"] == 79_900 and pro["gst_paise"] == 14_382 and pro["total_paise"] == 94_282
    res = client.put(f"{api(starter)}/plan", json={"plan": "pro"})
    assert res.status_code == 200 and res.json()["plan"]["key"] == "pro"
    assert res.json()["meters"]["active_workflows"]["limit"] is None
    entry = client.get(f"{api(starter)}/audit?action=workspace.plan_changed").json()["items"][0]
    assert entry["summary"] == {"from": "starter", "to": "pro"}
    assert client.put(f"{api(starter)}/plan", json={"plan": "gold"}).status_code == 400


def test_old_finished_runs_are_deleted_by_plan_retention(client, starter):
    wf = make_workflow(client, starter, definition=FLOW)
    old_id = hook(client, wf, {"n": 1}).json()["run_id"]
    hook(client, wf, {"n": 2})
    with SessionLocal() as db:
        runs = db.scalars(select(Run).where(Run.workspace_id == uuid.UUID(starter)).order_by(Run.created_at)).all()
        db.execute(update(Run).where(Run.id == runs[0].id).values(created_at=datetime.now(UTC) - timedelta(days=8)))
        db.commit()
        assert plans.apply_retention(db) == 1
    assert client.get(f"{api(starter)}/runs/{old_id}").status_code == 404
    assert len(client.get(f"{api(starter)}/runs").json()["items"]) == 1


def test_platform_metrics_and_error_tracking(client, starter, monkeypatch):
    from pydantic import SecretStr

    from app.core.config import get_settings
    from app.core.observe import record_error

    wf = make_workflow(client, starter, definition=FLOW)
    hook(client, wf, {"n": 1})
    record_error("api", "GET /boom", ValueError("boom"))
    m = client.get("/api/v1/health/metrics").json()
    assert m["runs_last_hour"].get("succeeded") == 1 and m["failure_rate_last_hour"] == 0.0
    assert m["queue_depth"] >= 0 and m["run_seconds_p95"] is not None
    assert m["errors"]["totals"]["api"] >= 1 and m["errors"]["recent"][0]["error"] == "ValueError"
    text = client.get("/api/v1/health/metrics?format=prometheus").text
    assert 'flowpilot_runs_last_hour{status="succeeded"} 1' in text and "flowpilot_queue_depth" in text
    monkeypatch.setattr(get_settings(), "metrics_token", SecretStr("m-token-123"))
    assert client.get("/api/v1/health/metrics").status_code == 401
    ok = client.get("/api/v1/health/metrics", headers={"Authorization": "Bearer m-token-123"})
    assert ok.status_code == 200
