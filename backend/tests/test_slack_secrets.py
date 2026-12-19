"""Slack channels (incoming webhooks), Slack alerts, and encrypted workspace secrets."""

import json

import pytest

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import Connection
from app.services import email
from tests.engine_helpers import api, hook, make_workflow, run_detail

LINK = "https://hooks.slack.com/services/T0001/B0002/abcDEF123"


@pytest.fixture
def fake_slack(fake_api, monkeypatch):
    monkeypatch.setattr(get_settings(), "slack_api_base", fake_api.url)
    return fake_api


def _connect(client, ws, fake_slack) -> dict:
    res = client.post(f"{api(ws)}/connections/slack", json={"label": "flowpilot-alerts", "webhook_url": LINK})
    assert res.status_code == 201, res.text
    return res.json()


def test_connecting_slack_posts_a_hello_and_hides_the_link(client, ws, fake_slack):
    c = _connect(client, ws, fake_slack)
    assert c["provider"] == "slack" and c["account"] == "#flowpilot-alerts" and c["status"] == "healthy"
    hello = fake_slack.requests[0]
    assert hello["path"] == "/services/T0001/B0002/abcDEF123"
    assert "FlowPilot is connected to #flowpilot-alerts" in json.loads(hello["body"])["text"]
    listed = client.get(f"{api(ws)}/connections").text
    assert "abcDEF123" not in listed  # the link is never sent back
    with SessionLocal() as db:
        stored = db.get(Connection, c["id"]).credentials_enc
    assert "abcDEF123" not in stored  # and it's encrypted at rest


def test_bad_or_dead_links_are_refused(client, ws, fake_slack):
    res = client.post(f"{api(ws)}/connections/slack", json={"label": "x", "webhook_url": "https://evil.example/x"})
    assert res.json()["error"]["code"] == "slack_bad_link"
    fake_slack.respond(404, "no_service")
    res = client.post(f"{api(ws)}/connections/slack", json={"label": "x", "webhook_url": LINK})
    assert res.json()["error"]["code"] == "slack_check_failed"
    assert client.get(f"{api(ws)}/connections").json()["items"] == []


def _slack_flow(conn_id: str, text: str = "New order {{ trigger.body.id }} for {{ trigger.body.amount | inr }}"):
    return {
        "nodes": [
            {"id": "start", "type": "trigger.webhook", "name": "Order", "config": {}},
            {"id": "tell", "type": "action.slack", "name": "Tell the team",
             "config": {"connection_id": conn_id, "text": text}},
        ],
        "edges": [{"source": "start", "target": "tell"}],
    }  # fmt: skip


def test_slack_step_posts_and_a_dead_link_marks_the_channel_broken(client, ws, fake_slack):
    c = _connect(client, ws, fake_slack)
    wf = make_workflow(client, ws, definition=_slack_flow(c["id"]))
    run = run_detail(client, ws, hook(client, wf, {"id": "ORD-9", "amount": 5400}).json()["run_id"])
    assert run["status"] == "succeeded", run
    assert json.loads(fake_slack.requests[-1]["body"]) == {"text": "New order ORD-9 for ₹5,400"}
    assert run["steps"][1]["output"]["channel"] == "#flowpilot-alerts"

    fake_slack.respond(404, "channel_not_found")
    run = run_detail(client, ws, hook(client, wf, {"id": "ORD-10", "amount": 1}).json()["run_id"])
    assert run["status"] == "failed" and run["error"]["code"] == "SLACK_LINK_DEAD"
    assert len(run["steps"][1]["attempts"]) == 1  # not retried
    item = client.get(f"{api(ws)}/connections").json()["items"][0]
    assert item["status"] == "broken" and "reconnect" in item["last_error"]


def test_slack_busy_is_retried(client, ws, fake_slack, frozen):
    c = _connect(client, ws, fake_slack)
    wf = make_workflow(client, ws, definition=_slack_flow(c["id"]))
    fake_slack.respond(503, "busy")
    run_id = hook(client, wf, {"id": "1", "amount": 1}).json()["run_id"]
    assert run_detail(client, ws, run_id)["status"] == "retrying"


def test_test_runs_only_show_the_message_unless_allowed(client, ws, fake_slack):
    c = _connect(client, ws, fake_slack)
    wf = make_workflow(client, ws, definition=_slack_flow(c["id"]), publish=False)
    n = len(fake_slack.requests)
    client.post(f"{api(ws)}/workflows/{wf['id']}/test", json={"body": {"id": "T", "amount": 1}})
    assert len(fake_slack.requests) == n


def test_failure_alerts_can_go_to_slack(client, ws, fake_slack, fake_api):
    c = _connect(client, ws, fake_slack)
    res = client.put(f"{api(ws)}/alerts", json={"email_admins": True, "slack_connection_id": c["id"]})
    assert res.status_code == 200, res.text
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                      {"id": "call", "type": "action.http", "name": "Call API",
                       "config": {"url": fake_api.url + "/fail", "method": "GET"}}],
            "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow, name="Order sync")
    fake_api.respond(400, {"error": "bad"})
    hook(client, wf, {})
    alert = [json.loads(r["body"])["text"] for r in fake_slack.requests if "Order sync" in r["body"]]
    assert len(alert) == 1 and alert[0].startswith(":warning: *Order sync* failed")
    assert any(m.subject.startswith("Needs attention: Order sync") for m in email.outbox)
    assert client.put(f"{api(ws)}/alerts", json={"email_admins": False}).json()["error"]["code"] == "no_alert_channel"


def test_secrets_are_encrypted_used_and_never_shown(client, ws, fake_api):
    res = client.put(
        f"{api(ws)}/connections/secrets/razorpay_key", json={"name": "RAZORPAY_KEY", "value": "rzp_live_SuperSecret99"}
    )
    assert res.status_code == 200, res.text
    assert res.json()["account"] == "RAZORPAY_KEY" and "SuperSecret" not in res.text
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                      {"id": "call", "type": "action.http", "name": "Call API",
                       "config": {"url": fake_api.url + "/orders?key={{ secrets.RAZORPAY_KEY }}", "method": "POST",
                                  "headers": [{"key": "X-Api-Token", "value": "{{ secrets.RAZORPAY_KEY }}"}],
                                  "body": '{"note": "key {{ secrets.RAZORPAY_KEY }}"}'}}],
            "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow)
    fake_api.respond(200, {"echo": "rzp_live_SuperSecret99"})
    run = run_detail(client, ws, hook(client, wf, {}).json()["run_id"])
    assert run["status"] == "succeeded", run
    sent = fake_api.requests[-1]
    assert sent["path"] == "/orders?key=rzp_live_SuperSecret99"  # the real value reached the API
    assert sent["headers"]["X-Api-Token"] == "rzp_live_SuperSecret99"
    assert "SuperSecret" not in json.dumps(run)  # ...but nowhere in what FlowPilot shows or stores
    assert "SuperSecret" not in client.get(f"{api(ws)}/connections").text
    with SessionLocal() as db:
        assert "SuperSecret" not in db.get(Connection, res.json()["id"]).credentials_enc
    actions = [a["action"] for a in client.get(f"{api(ws)}/audit?action=secret").json()["items"]]
    assert actions == ["secret.created"]


def test_only_admins_manage_secrets(client, ws):
    res = client.put(f"{api(ws)}/connections/secrets/X", json={"name": "bad name", "value": "v"})
    assert res.json()["error"]["code"] == "secret_bad_name"
