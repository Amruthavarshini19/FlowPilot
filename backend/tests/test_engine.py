import hashlib
import hmac
import json

from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.engine import templating
from app.engine.executor import advance
from app.models import AttemptStatus, Run, StepAttempt, StepRun, Workflow
from app.services import email
from tests.engine_helpers import api, hook, make_workflow, run_detail, steps_by_node, tick

OWNER = "priya@madrasthreads.in"


# ---- Formatting -------------------------------------------------------------------------


def test_india_formatters():
    assert templating.inr(125000) == "₹1,25,000"
    assert templating.inr("8450.5") == "₹8,450.50"
    assert templating.inr_paise(845000) == "₹8,450"
    assert templating.lakh(12345678) == "1,23,45,678"
    assert templating.phone_in("98765 43210") == "+919876543210"
    assert templating.phone_in("+91-98765-43210") == "+919876543210"
    assert templating.date_ist("2026-12-17T20:00:00Z") == "18 Dec 2026"
    assert templating.datetime_ist("2026-12-18T10:35:00Z") == "18 Dec 2026, 4:05 PM IST"
    ctx = {"trigger": {"body": {"amount": 845000, "items": [1, 2]}}}
    assert templating.resolve("{{ trigger.body.amount | inr_paise }}", ctx) == "₹8,450"
    assert templating.resolve("{{ trigger.body.items }}", ctx) == [1, 2]  # keeps real types
    assert templating.resolve("{{ trigger.body.missing.deep }}", ctx) is None


def test_templates_cannot_reach_python():
    ctx = {"trigger": {}}
    assert templating.resolve("{{ ''.__class__ }}", ctx) in ("", None)


# ---- Validation -------------------------------------------------------------------------


def test_publish_rejects_broken_workflows(client, ws):
    bad = {
        "nodes": [
            {"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
            {"id": "mail", "type": "action.email", "name": "Mail", "config": {"subject": "Hi"}},
            {"id": "orphan", "type": "logic.condition", "name": "Lonely", "config": {}},
        ],
        "edges": [{"source": "start", "target": "mail"}],
    }
    wf = make_workflow(client, ws, definition=bad, publish=False)
    assert wf["issues"]
    res = client.post(f"{api(ws)}/workflows/{wf['id']}/publish", json={})
    assert res.status_code == 422
    messages = " ".join(d["message"] for d in res.json()["error"]["details"])
    assert "fill in “To”" in messages and "isn't connected" in messages


def test_cycles_are_rejected(client, ws):
    cyc = {
        "nodes": [
            {"id": "start", "type": "trigger.manual", "name": "Go", "config": {}},
            {"id": "a", "type": "data.set", "name": "A", "config": {}},
            {"id": "b", "type": "data.set", "name": "B", "config": {}},
        ],
        "edges": [{"source": "start", "target": "a"}, {"source": "a", "target": "b"}, {"source": "b", "target": "a"}],
    }
    wf = make_workflow(client, ws, definition=cyc, publish=False)
    assert any("circle" in i["message"] for i in wf["issues"])


def test_viewers_cannot_create_workflows(client, ws):
    from app.models import Membership, Role
    from tests.conftest import verified_user

    client.cookies.clear()
    viewer = verified_user(client, "sneha@example.com", "Sneha")
    with SessionLocal() as db:
        db.add(Membership(workspace_id=ws, user_id=viewer["user"]["id"], role=Role.viewer))
        db.commit()
    assert client.get(f"{api(ws)}/workflows").status_code == 200
    assert client.post(f"{api(ws)}/workflows", json={"template_key": "enquiry_alert"}).status_code == 403


# ---- Webhook → real run → real emails ------------------------------------------------------


def test_enquiry_template_end_to_end(client, ws):
    wf = make_workflow(client, ws, template="enquiry_alert")
    assert wf["status"] == "active" and wf["active_version"] == 1
    email.outbox.clear()
    res = hook(client, wf, {"name": "Kavya", "email": "kavya@example.com", "phone": "98765 43210",
                            "message": "URGENT: 40 kurtas needed"})  # fmt: skip
    assert res.status_code == 202, res.text
    run = run_detail(client, ws, res.json()["run_id"])
    assert run["status"] == "succeeded", run
    steps = steps_by_node(run)
    assert steps[("is_urgent", None)]["handle"] == "true"
    assert ("alert_normal", None) not in steps  # the No branch never ran
    assert steps[("lead", None)]["output"]["phone"] == "+919876543210"
    sent = {m.to: m for m in email.outbox}
    assert sent[OWNER].subject == "Urgent enquiry from Kavya"
    assert "+919876543210" in sent[OWNER].text
    assert sent["kavya@example.com"].subject == "Thanks for reaching out, Kavya"
    assert len(email.outbox) == 2


def test_filter_stops_run_with_logged_reason(client, ws):
    wf = make_workflow(client, ws, template="enquiry_alert")
    email.outbox.clear()
    run_id = hook(client, wf, {"name": "Anon", "message": "hi"}).json()["run_id"]
    run = run_detail(client, ws, run_id)
    assert run["status"] == "succeeded"
    step = steps_by_node(run)[("has_contact", None)]
    assert step["output"]["passed"] is False and "no email or phone" in step["output"]["stopped"]
    assert email.outbox == []


def test_html_form_posts_work(client, ws):
    wf = make_workflow(client, ws, template="enquiry_alert")
    res = hook(client, wf, raw=b"name=Ravi&email=ravi%40example.com&message=Price%3F",
               headers={"content-type": "application/x-www-form-urlencoded"})  # fmt: skip
    run = run_detail(client, ws, res.json()["run_id"])
    assert run["input"]["body"]["email"] == "ravi@example.com"
    assert run["status"] == "succeeded"


def test_same_payment_never_creates_two_runs(client, ws):
    wf = make_workflow(client, ws, template="payment_receipt")
    payment = {"payment_id": "pay_1", "order_id": "ORD-1", "status": "captured", "amount": 845000,
               "customer": {"name": "Kavya", "email": "kavya@example.com"}}  # fmt: skip
    email.outbox.clear()
    first = hook(client, wf, payment)
    again = hook(client, wf, payment)
    assert first.status_code == 202 and again.status_code == 200
    assert again.json()["duplicate"] is True and again.json()["run_id"] == first.json()["run_id"]
    receipts = [m for m in email.outbox if m.to == "kavya@example.com"]
    assert len(receipts) == 1
    assert receipts[0].subject == "Payment received: ₹8,450"
    # ₹8,450 is above ₹5,000, so the owner hears about it too.
    assert any(m.to == OWNER and "₹8,450" in m.subject for m in email.outbox)


def test_webhook_signature(client, ws):
    tpl = {
        "nodes": [{"id": "hook", "type": "trigger.webhook", "name": "Hook", "config": {"signature_required": True}},
                  {"id": "s", "type": "data.set", "name": "S", "config": {"fields": [{"key": "a", "value": "1"}]}}],
        "edges": [{"source": "hook", "target": "s"}],
    }  # fmt: skip
    wf = make_workflow(client, ws, definition=tpl)
    body = json.dumps({"x": 1}).encode()
    assert hook(client, wf, raw=body, headers={"content-type": "application/json"}).status_code == 401
    secret = client.get(f"{api(ws)}/workflows/{wf['id']}/webhook-secret").json()["secret"]
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    ok = hook(client, wf, raw=body, headers={"content-type": "application/json", "x-flowpilot-signature": sig})
    assert ok.status_code == 202


def test_draft_workflow_webhook_is_refused_until_listening(client, ws):
    wf = make_workflow(client, ws, template="enquiry_alert", publish=False)
    assert hook(client, wf, {"name": "x"}).status_code == 409
    client.post(f"{api(ws)}/workflows/{wf['id']}/listen")
    email.outbox.clear()
    res = hook(client, wf, {"name": "Kavya", "email": "kavya@example.com", "message": "hello"})
    assert res.json()["test"] is True
    # The event becomes the workflow's sample data, and test emails go only to the tester.
    detail = client.get(f"{api(ws)}/workflows/{wf['id']}").json()
    assert detail["sample_input"]["body"]["name"] == "Kavya"
    assert {m.to for m in email.outbox} == {OWNER}
    assert all(m.subject.startswith("[TEST]") for m in email.outbox)


# ---- HTTP: retries, permanent errors, unknown outcome ---------------------------------------


def _http_workflow(client, ws, url, method="GET", retries=3, timeout=15, safe=False):
    d = {
        "nodes": [
            {"id": "start", "type": "trigger.manual", "name": "Go", "config": {}},
            {"id": "call", "type": "action.http", "name": "Call the API",
             "config": {"method": method, "url": url, "retries": retries, "timeout_seconds": timeout,
                        "body_type": "json", "body": '{"a": 1}', "safe_to_repeat": safe}},
        ],
        "edges": [{"source": "start", "target": "call"}],
    }  # fmt: skip
    return make_workflow(client, ws, definition=d)


def _run_now(client, ws, wf, body=None):
    res = client.post(f"{api(ws)}/workflows/{wf['id']}/run", json={"body": body or {}})
    assert res.status_code == 202, res.text
    return res.json()["short_id"]


def test_server_errors_are_retried_with_backoff(client, ws, fake_api, frozen):
    wf = _http_workflow(client, ws, fake_api.url + "/orders")
    fake_api.respond(503, {"error": "busy"})
    fake_api.respond(502, {"error": "busy"})
    fake_api.respond(200, {"orders": 3})
    run_id = _run_now(client, ws, wf)
    run = run_detail(client, ws, run_id)
    assert run["status"] == "retrying"
    assert run["steps"][1]["attempts"][0]["wait_seconds"] == 30

    tick()  # too early: nothing happens
    assert run_detail(client, ws, run_id)["status"] == "retrying"
    frozen.advance(seconds=31)
    tick()
    run = run_detail(client, ws, run_id)
    assert run["status"] == "retrying" and run["steps"][1]["attempts"][1]["wait_seconds"] == 120
    frozen.advance(seconds=121)
    tick()
    run = run_detail(client, ws, run_id)
    assert run["status"] == "succeeded"
    step = run["steps"][1]
    assert step["output"]["body"] == {"orders": 3}
    assert [a["status"] for a in step["attempts"]] == ["failed", "failed", "succeeded"]
    assert len(fake_api.requests) == 3


def test_client_errors_are_not_retried_and_alert_admins(client, ws, fake_api):
    wf = _http_workflow(client, ws, fake_api.url + "/orders", method="POST")
    fake_api.respond(400, {"error": "phone is required"})
    email.outbox.clear()
    run = run_detail(client, ws, _run_now(client, ws, wf))
    assert run["status"] == "failed" and run["needs_attention"] is True
    assert run["error"]["code"] == "HTTP_400"
    assert run["steps"][1]["error"]["details"]["body"] == {"error": "phone is required"}
    assert len(fake_api.requests) == 1
    alert = next(m for m in email.outbox if m.subject.startswith("Needs attention"))
    assert alert.to == OWNER and run["short_id"] in alert.text
    assert client.get(f"{api(ws)}/runs/counts").json()["needs_attention"] == 1


def test_post_timeout_is_unknown_outcome_not_retried(client, ws, fake_api):
    wf = _http_workflow(client, ws, fake_api.url + "/charge", method="POST", timeout=1)
    fake_api.respond(200, {"ok": True}, delay=2.5)
    run = run_detail(client, ws, _run_now(client, ws, wf))
    assert run["status"] == "unknown"
    assert run["steps"][1]["status"] == "unknown"
    assert run["error"]["code"] == "HTTP_TIMEOUT_AFTER_SEND"
    assert len(fake_api.requests) == 1


def test_crash_mid_send_is_never_resent(client, ws, fake_api):
    """Simulate a worker dying after it started sending: the step must become Unknown, not resend."""
    wf = _http_workflow(client, ws, fake_api.url + "/charge", method="POST")
    with SessionLocal() as db:
        from app.services import runs as run_service

        workflow = db.get(Workflow, wf["id"])
        from app.models import WorkflowVersion

        version = db.get(WorkflowVersion, workflow.active_version_id)
        run, _ = run_service.create_run(db, workflow, trigger_type="manual", input={"body": {}}, is_test=False,
                                        definition=version.definition, version=version)  # fmt: skip
        db.commit()
        run_id = run.id
    advance(run_id)  # first pass: runs normally...
    with SessionLocal() as db:  # ...now pretend the second attempt crashed half way
        step = db.scalar(select(StepRun).where(StepRun.run_id == run_id, StepRun.node_id == "call"))
        db.add(StepAttempt(step_run_id=step.id, number=step.attempts + 1, status=AttemptStatus.dispatching,
                           started_at=step.started_at))  # fmt: skip
        step.attempts += 1
        db.execute(update(Run).where(Run.id == run_id).values(status="running", frontier=["call"]))
        db.commit()
    before = len(fake_api.requests)
    advance(run_id)
    with SessionLocal() as db:
        run = db.get(Run, run_id)
        assert run.status.value == "unknown" and run.needs_attention
        assert run.error["code"] == "OUTCOME_UNKNOWN"
    assert len(fake_api.requests) == before


def test_replay_after_fix(client, ws, fake_api):
    wf = _http_workflow(client, ws, fake_api.url + "/x", retries=0)
    fake_api.respond(500, {"error": "down"})
    failed = run_detail(client, ws, _run_now(client, ws, wf, {"order": 7}))
    assert failed["status"] == "failed"
    res = client.post(f"{api(ws)}/runs/{failed['short_id']}/replay")
    assert res.status_code == 202
    new = run_detail(client, ws, res.json()["short_id"])
    assert new["status"] == "succeeded" and new["replay_of"] == failed["short_id"]
    assert new["input"]["body"] == {"order": 7}
    assert run_detail(client, ws, failed["short_id"])["needs_attention"] is False


# ---- Delays, loops, schedules ----------------------------------------------------------------


def test_delay_waits_durably(client, ws, frozen):
    wf = make_workflow(client, ws, template="lead_followup")
    email.outbox.clear()
    run_id = hook(client, wf, {"name": "Arjun", "email": "arjun@example.com"}).json()["run_id"]
    run = run_detail(client, ws, run_id)
    assert run["status"] == "waiting"
    assert [m.subject for m in email.outbox] == ["Hello Arjun!"]
    frozen.advance(days=1)
    tick()
    assert run_detail(client, ws, run_id)["status"] == "waiting"
    frozen.advance(days=1, minutes=1)
    tick()
    run = run_detail(client, ws, run_id)
    assert run["status"] == "succeeded"
    assert [m.subject for m in email.outbox] == ["Hello Arjun!", "Following up, Arjun"]


def test_loop_isolates_failures(client, ws, frozen):
    wf = make_workflow(client, ws, template="event_reminders")
    email.outbox.clear()
    people = [{"name": "Kavya", "email": "kavya@example.com"}, {"name": "Typo", "email": "typo@example,com"},
              {"name": "Arjun", "email": "arjun@example.com"}]  # fmt: skip
    run_id = _run_now(client, ws, wf, {"event": "Diwali Mela", "date": "2026-12-24T17:00:00+05:30",
                                       "attendees": people})  # fmt: skip
    run = run_detail(client, ws, run_id)
    assert run["status"] == "succeeded" and run["needs_attention"] is True
    loop = steps_by_node(run)[("each_attendee", None)]["output"]
    assert (loop["succeeded"], loop["failed"]) == (2, 1)
    assert loop["results"][1]["error"]["code"] == "EMAIL_ADDRESS_INVALID"
    reminders = [m for m in email.outbox if m.subject == "Reminder: Diwali Mela"]
    assert {m.to for m in reminders} == {"kavya@example.com", "arjun@example.com"}
    report = next(m for m in email.outbox if m.subject.startswith("Reminders sent"))
    assert "Sent 2 of 3" in report.text
    assert "24 Dec 2026, 5:00 PM IST" in reminders[0].text


def test_schedule_fires_once_per_slot(client, ws, fake_api, frozen):
    d = {
        "nodes": [
            {"id": "tick", "type": "trigger.schedule", "name": "Every 5 min",
             "config": {"frequency": "every_minutes", "every_minutes": 5}},
            {"id": "check", "type": "action.http", "name": "Check", "config": {"url": fake_api.url + "/health"}},
        ],
        "edges": [{"source": "tick", "target": "check"}],
    }  # fmt: skip
    wf = make_workflow(client, ws, definition=d)
    assert wf["next_run_at"]
    assert tick()["scheduled"] == 0
    frozen.advance(minutes=5, seconds=1)
    assert tick()["scheduled"] == 1
    assert tick()["scheduled"] == 0  # the same slot can't fire twice
    runs = client.get(f"{api(ws)}/runs").json()["items"]
    assert len(runs) == 1 and runs[0]["trigger_type"] == "schedule" and runs[0]["status"] == "succeeded"
    client.post(f"{api(ws)}/workflows/{wf['id']}/pause")
    frozen.advance(minutes=10)
    assert tick()["scheduled"] == 0  # paused workflows don't fire


# ---- Test runs, versions, stats ------------------------------------------------------------


def test_test_run_emails_only_the_tester(client, ws):
    wf = make_workflow(client, ws, template="payment_receipt", publish=False)
    email.outbox.clear()
    res = client.post(f"{api(ws)}/workflows/{wf['id']}/test", json={})
    run = run_detail(client, ws, res.json()["short_id"])
    assert run["is_test"] is True and run["status"] == "succeeded"
    assert {m.to for m in email.outbox} == {OWNER}
    assert "in a live run this goes to kavya@example.com" in email.outbox[0].text


def test_versions_and_restore(client, ws):
    wf = make_workflow(client, ws, template="enquiry_alert")
    d = wf["draft_definition"]
    d["nodes"][-1]["config"]["subject"] = "Changed subject"
    client.patch(f"{api(ws)}/workflows/{wf['id']}", json={"definition": d})
    detail = client.get(f"{api(ws)}/workflows/{wf['id']}").json()
    assert detail["has_unpublished_changes"] is True
    client.post(f"{api(ws)}/workflows/{wf['id']}/publish", json={})
    restored = client.post(f"{api(ws)}/workflows/{wf['id']}/versions/1/restore").json()
    assert restored["active_version"] == 3
    assert restored["draft_definition"]["nodes"][-1]["config"]["subject"].startswith("Thanks for reaching out")


def test_dashboard_stats_are_real(client, ws, fake_api):
    wf = _http_workflow(client, ws, fake_api.url, retries=0)
    fake_api.respond(200, {})
    fake_api.respond(500, {})
    _run_now(client, ws, wf)
    _run_now(client, ws, wf)
    s = client.get(f"{api(ws)}/stats").json()
    assert s["runs"]["total"] == 2 and s["runs"]["failed"] == 1 and s["runs"]["success_rate"] == 50.0
    assert s["needs_attention"] == 1 and s["active_workflows"] == 1
    assert sum(d["runs"] for d in s["series"]) == 2 and len(s["series"]) == 7
    [row] = s["by_workflow"]
    assert row["runs"] == 2 and row["failed"] == 1 and row["success_rate"] == 50.0 and row["id"] == wf["id"]
    assert (
        s["duration"]["median_seconds"] is not None and s["duration"]["p95_seconds"] >= s["duration"]["median_seconds"]
    )
    assert s["ai_calls"] == 0
    # The dashboard sends days as a query string, exactly like this.
    month = client.get(f"{api(ws)}/stats?days=30")
    assert month.status_code == 200 and len(month.json()["series"]) == 30


def test_http_keeps_the_query_already_in_the_url(client, ws, fake_api):
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                      {"id": "call", "type": "action.http", "name": "Call",
                       "config": {"url": fake_api.url + "/search?city=Kochi&page=2",
                                  "query": [{"key": "q", "value": "saree"}]}}],
            "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow)
    assert run_detail(client, ws, hook(client, wf, {}).json()["run_id"])["status"] == "succeeded"
    assert fake_api.requests[-1]["path"] == "/search?city=Kochi&page=2&q=saree"
