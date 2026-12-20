"""Step tests, the variable picker, workflow health, time saved and the weekly summary."""

from app.services import email
from tests.engine_helpers import api, hook, make_workflow, run_detail

FLOW = {
    "nodes": [
        {"id": "start", "type": "trigger.webhook", "name": "Order", "config": {}},
        {"id": "tidy", "type": "data.set", "name": "Tidy", "config": {"fields": [
            {"key": "amount", "value": "{{ trigger.body.amount | inr }}"}]}},
        {"id": "tell", "type": "action.email", "name": "Tell me", "config": {
            "to": "owner@example.com", "subject": "Order {{ trigger.body.order }} for {{ steps.tidy.amount }}",
            "body": "New order"}},
        {"id": "wait", "type": "logic.delay", "name": "Wait", "config": {"amount": 5, "unit": "minutes"}},
    ],
    "edges": [{"source": "start", "target": "tidy"}, {"source": "tidy", "target": "tell"},
              {"source": "tell", "target": "wait"}],
}  # fmt: skip


def _wf(client, ws):
    wf = make_workflow(client, ws, definition=FLOW)
    run_id = hook(client, wf, {"order": "ORD-9", "amount": 125000}).json()["run_id"]
    return wf, run_id


def _draft_with_sample(client, ws, body):
    wf = make_workflow(client, ws, definition=FLOW, publish=False)
    client.post(f"{api(ws)}/workflows/{wf['id']}/listen")
    hook(client, wf, body)  # a test event: saved as the sample data and run once as a test
    return wf


def test_a_step_runs_alone_with_sample_data_and_earlier_outputs(client, ws):
    wf = _draft_with_sample(client, ws, {"order": "ORD-10", "amount": 5400})
    hook(client, wf, {"order": "ORD-10", "amount": 5400})  # becomes the sample data
    n = len(email.outbox)
    res = client.post(f"{api(ws)}/workflows/{wf['id']}/steps/tell/test", json={}).json()
    assert res["ok"] is True, res
    sent = email.outbox[n]
    assert sent.to == "priya@madrasthreads.in" and sent.subject.startswith("[TEST] Order ORD-10 for ₹")
    assert res["used"]["steps_from_run"] is not None
    # Unsaved settings can be tried before saving.
    cfg = dict(FLOW["nodes"][2]["config"], subject="{{ trigger.body.nope.deeper }}")
    bad = client.post(f"{api(ws)}/workflows/{wf['id']}/steps/tell/test", json={"config": cfg}).json()
    assert bad["ok"] is False and bad["error"]["code"] in ("TEMPLATE_ERROR", "BAD_SETTINGS")
    tidy = client.post(f"{api(ws)}/workflows/{wf['id']}/steps/tidy/test", json={"body": {"amount": 250000}}).json()
    assert tidy["output"]["amount"] == "₹2,50,000"
    wait = client.post(f"{api(ws)}/workflows/{wf['id']}/steps/wait/test", json={})
    assert wait.status_code == 400 and "full test run" in wait.json()["error"]["message"]
    assert len(client.get(f"{api(ws)}/runs?workflow_id={wf['id']}").json()["items"]) == 1  # no run was added


def test_variables_list_real_example_values(client, ws):
    wf = _draft_with_sample(client, ws, {"order": "ORD-10", "amount": 10, "customer": {"name": "Kavya"}})
    v = client.get(f"{api(ws)}/workflows/{wf['id']}/variables").json()
    paths = {x["path"]: x["example"] for x in v["trigger"]}
    assert paths["trigger.body.order"] == "ORD-10" and paths["trigger.body.customer.name"] == "Kavya"
    tidy = next(s for s in v["steps"] if s["id"] == "tidy")
    assert tidy["fields"][0]["path"] == "steps.tidy.amount"


def test_health_time_saved_and_weekly_summary(client, ws):
    wf, run_id = _wf(client, ws)
    card = next(w for w in client.get(f"{api(ws)}/workflows").json() if w["id"] == wf["id"])
    assert card["health"] in ("healthy", "idle") and card["last_failure_at"] is None
    imp = client.get(f"{api(ws)}/stats").json()["impact"]
    assert imp["tasks"] == 1 and imp["minutes_saved"] == 3 and imp["by_type"] == {"action.email": 1}
    n = len(email.outbox)
    assert client.post(f"{api(ws)}/weekly-summary/send").json()["sent_to"] == "priya@madrasthreads.in"
    msg = email.outbox[n]
    assert "your week on FlowPilot" in msg.subject and "1 live runs this week" in msg.text
    assert "FlowPilot did 1 tasks" in msg.text and "/dashboard" in msg.text
    assert run_detail(client, ws, run_id)["status"] in ("waiting", "succeeded")
