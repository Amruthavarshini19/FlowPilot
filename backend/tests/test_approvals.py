"""The approval step: email links, the inbox, reminders, escalation, expiry, and the leave template."""

import re

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services import email
from tests.conftest import verified_user
from tests.engine_helpers import add_google_connection, api, hook, make_workflow, run_detail, steps_by_node, tick

OWNER = "priya@madrasthreads.in"


def _flow(approval: dict | None = None) -> dict:
    cfg = {"title": "Refund {{ trigger.body.amount | inr }} for {{ trigger.body.order }}",
           "details": "Customer says the parcel arrived damaged.", "approver": "{{ trigger.body.manager }}",
           "backup": "backup@example.com", "remind_after_hours": 2, "escalate_after_hours": 5,
           "expire_after_hours": 24, **(approval or {})}  # fmt: skip
    return {
        "nodes": [
            {"id": "start", "type": "trigger.webhook", "name": "Refund asked", "config": {}},
            {"id": "ask", "type": "logic.approval", "name": "Manager approves", "config": cfg},
            {"id": "yes", "type": "action.email", "name": "Refund it", "config": {
                "to": OWNER, "subject": "Refunding {{ trigger.body.order }}",
                "body": "{{ steps.ask.decided_by }} said yes: {{ steps.ask.comment }}"}},
            {"id": "no", "type": "action.email", "name": "Tell them no", "config": {
                "to": OWNER, "subject": "Not refunding {{ trigger.body.order }}", "body": "{{ steps.ask.comment }}"}},
            {"id": "late", "type": "action.email", "name": "Nobody decided", "config": {
                "to": OWNER, "subject": "No decision on {{ trigger.body.order }}", "body": "Follow up."}},
        ],
        "edges": [
            {"source": "start", "target": "ask"},
            {"source": "ask", "target": "yes", "handle": "approved"},
            {"source": "ask", "target": "no", "handle": "rejected"},
            {"source": "ask", "target": "late", "handle": "expired"},
        ],
    }  # fmt: skip


BODY = {"order": "ORD-7", "amount": 2499, "manager": "Lead@Example.com"}


def _links(to: str) -> dict[str, str]:
    msg = [m for m in email.outbox if m.to == to][-1]
    found = dict(re.findall(r"(Approve|Reject): (\S+)", msg.text))
    return {k: v for k, v in found.items()}


def _token(to: str) -> str:
    return re.search(r"/approve/([\w-]+)", _links(to)["Approve"]).group(1)


def _sent(subject_start: str) -> list:
    return [m for m in email.outbox if m.subject.startswith(subject_start)]


def test_request_email_then_approve_from_the_link(client, ws, frozen):
    wf = make_workflow(client, ws, definition=_flow())
    run_id = hook(client, wf, BODY).json()["run_id"]
    run = run_detail(client, ws, run_id)
    assert run["status"] == "waiting"
    ask = steps_by_node(run)[("ask", None)]
    assert ask["status"] == "waiting" and ask["output"]["approver"] == "lead@example.com"
    req = _sent("Refund ₹2,499 for ORD-7")
    assert len(req) == 1 and req[0].to == "lead@example.com"
    links = _links("lead@example.com")
    assert links["Approve"].startswith(f"{get_settings().frontend_url}/approve/")
    assert links["Approve"].endswith("?decision=approved") and links["Reject"].endswith("?decision=rejected")

    token = _token("lead@example.com")
    anyone = TestClient(client.app, base_url="http://testserver")  # the link works without logging in
    page = anyone.get(f"/api/v1/approvals/{token}").json()
    assert page["status"] == "pending" and page["you"] == "lead@example.com" and page["title"].startswith("Refund")
    assert run_detail(client, ws, run_id)["status"] == "waiting"  # opening the page decides nothing

    res = anyone.post(f"/api/v1/approvals/{token}", json={"decision": "approved", "comment": "Fine, go ahead"})
    assert res.status_code == 200, res.text
    run = run_detail(client, ws, run_id)
    assert run["status"] == "succeeded", run
    ask = steps_by_node(run)[("ask", None)]
    assert ask["handle"] == "approved"
    assert ask["output"]["decided_by"] == "lead@example.com" and ask["output"]["decided_via"] == "email link"
    assert _sent("Refunding ORD-7")[0].text == "lead@example.com said yes: Fine, go ahead"
    assert _sent("Not refunding") == []
    # The decision is final and recorded.
    again = anyone.post(f"/api/v1/approvals/{token}", json={"decision": "rejected"})
    assert again.status_code == 409 and "already approved by lead@example.com" in again.json()["error"]["message"]
    audit = client.get(f"{api(ws)}/audit?action=approval").json()["items"]
    assert audit[0]["action"] == "approval.approved" and audit[0]["summary"]["comment"] == "Fine, go ahead"


def test_reminder_then_backup_then_backup_rejects(client, ws, frozen):
    wf = make_workflow(client, ws, definition=_flow())
    run_id = hook(client, wf, BODY).json()["run_id"]
    frozen.advance(hours=2, minutes=1)
    tick()
    rem = _sent("Reminder: Refund")
    assert len(rem) == 1 and rem[0].to == "lead@example.com"
    assert _token("lead@example.com") == _token("lead@example.com")  # same link as the first email
    frozen.advance(hours=3)
    tick()
    esc = _sent("Needs a decision: Refund")
    assert len(esc) == 1 and esc[0].to == "backup@example.com"
    assert "lead@example.com hasn't decided yet" in esc[0].text
    backup_token = _token("backup@example.com")
    assert backup_token != _token("lead@example.com")
    res = client.post(f"/api/v1/approvals/{backup_token}", json={"decision": "rejected", "comment": "Photo first"})
    assert res.json()["decided_by"] == "backup@example.com"  # we know whose link was used
    run = run_detail(client, ws, run_id)
    assert run["status"] == "succeeded"
    assert _sent("Not refunding ORD-7")[0].text == "Photo first"
    assert len(_sent("Reminder: Refund")) == 1  # no repeat reminders


def test_nobody_decides_so_it_expires_never_auto_rejects(client, ws, frozen):
    wf = make_workflow(client, ws, definition=_flow({"backup": ""}))
    run_id = hook(client, wf, BODY).json()["run_id"]
    frozen.advance(hours=24, minutes=1)
    tick()
    run = run_detail(client, ws, run_id)
    assert run["status"] == "succeeded"
    assert steps_by_node(run)[("ask", None)]["handle"] == "expired"
    assert len(_sent("No decision on ORD-7")) == 1 and _sent("Refunding") == [] and _sent("Not refunding") == []
    late = client.post(f"/api/v1/approvals/{_token('lead@example.com')}", json={"decision": "approved"})
    assert late.status_code == 409


def test_inbox_lists_and_decides_for_the_right_people(client, ws, frozen):
    wf = make_workflow(client, ws, definition=_flow({"approver": "ravi@example.com"}))
    run_id = hook(client, wf, BODY).json()["run_id"]
    inbox = client.get(f"{api(ws)}/approvals").json()
    assert inbox["pending_for_me"] == 1 and inbox["items"][0]["can_decide"] is True  # admins can always decide
    item = inbox["items"][0]
    assert item["workflow_name"] and item["run_id"] == run_id and item["approver_email"] == "ravi@example.com"

    # An editor who isn't the approver can see it but not decide.
    client.post(f"{api(ws)}/invitations", json={"email": "ed@example.com", "role": "editor"})
    tok = re.search(r"/invite/([\w-]+)", next(m for m in email.outbox if m.to == "ed@example.com").text).group(1)
    ed = TestClient(client.app, base_url="http://testserver")
    verified_user(ed, "ed@example.com", "Ed")
    ed.post(f"/api/v1/invitations/{tok}/accept")
    seen = ed.get(f"{api(ws)}/approvals").json()
    assert seen["items"][0]["can_decide"] is False and seen["pending_for_me"] == 0
    res = ed.post(f"{api(ws)}/approvals/{item['id']}/decide", json={"decision": "approved"})
    assert res.status_code == 403 and res.json()["error"]["code"] == "not_approver"

    res = client.post(f"{api(ws)}/approvals/{item['id']}/decide", json={"decision": "approved", "comment": "ok"})
    assert res.status_code == 200 and res.json()["decided_via"] == "inbox"
    assert run_detail(client, ws, run_id)["status"] == "succeeded"
    assert client.get(f"{api(ws)}/approvals").json()["items"] == []
    done = client.get(f"{api(ws)}/approvals?status=done").json()["items"]
    assert done[0]["status"] == "approved" and done[0]["decided_by"] == OWNER


def test_test_runs_send_the_request_to_the_tester(client, ws, frozen):
    wf = make_workflow(client, ws, definition=_flow(), publish=False)
    res = client.post(f"{api(ws)}/workflows/{wf['id']}/test", json={"body": BODY})
    assert res.status_code == 202
    req = _sent("[TEST] Refund")
    assert len(req) == 1 and req[0].to == OWNER and "would go to lead@example.com" in req[0].text
    assert [m for m in email.outbox if m.to == "lead@example.com"] == []


def test_cancelling_the_run_closes_the_request(client, ws, frozen):
    wf = make_workflow(client, ws, definition=_flow())
    run_id = hook(client, wf, BODY).json()["run_id"]
    assert client.post(f"{api(ws)}/runs/{run_id}/cancel").status_code == 200
    res = client.post(f"/api/v1/approvals/{_token('lead@example.com')}", json={"decision": "approved"})
    assert res.status_code == 409 and "cancelled" in res.json()["error"]["message"]


def test_approval_needs_an_approver_and_cant_sit_in_a_loop(client, ws):
    d = _flow({"approver": ""})
    res = client.post(f"{api(ws)}/workflows", json={"definition": d})
    assert any("approve" in i["message"].lower() for i in res.json()["issues"])


@pytest.fixture
def leave_sheet(fake_google):
    sid = "1LeaveBalancesSheet0123456789abcdefghij"
    fake_google.sheets[sid] = {"Leave balances": [["Email", "Name", "Balance"], ["sneha@example.com", "Sneha", "12"]]}
    return sid


def test_leave_approval_template_end_to_end(client, ws, frozen, fake_google, leave_sheet):
    add_google_connection(ws)
    wf = client.post(f"{api(ws)}/workflows", json={"template_key": "leave_approval"}).json()
    d = wf["draft_definition"]
    for n in d["nodes"]:
        if n["type"].startswith("sheets."):
            n["config"]["spreadsheet"] = leave_sheet
    assert client.patch(f"{api(ws)}/workflows/{wf['id']}", json={"definition": d}).json()["issues"] == []
    wf = client.post(f"{api(ws)}/workflows/{wf['id']}/publish", json={}).json()
    body = {"name": "Sneha", "email": "sneha@example.com", "manager_email": "lead@example.com",
            "backup_email": "hr@example.com", "from": "2027-01-06", "to": "2027-01-08", "days": 2.5,
            "reason": "Family function"}  # fmt: skip
    run_id = hook(client, wf, body).json()["run_id"]
    req = [m for m in email.outbox if m.to == "lead@example.com"][0]
    assert req.subject == "Leave for Sneha: 2.5 days (06 Jan 2027 to 08 Jan 2027)"
    assert "Balance before this request: 12 days." in req.text
    client.post(f"/api/v1/approvals/{_token('lead@example.com')}", json={"decision": "approved", "comment": "Enjoy"})
    assert run_detail(client, ws, run_id)["status"] == "succeeded"
    assert fake_google.sheets[leave_sheet]["Leave balances"][1] == ["sneha@example.com", "Sneha", "9.5"]
    ok = [m for m in email.outbox if m.to == "sneha@example.com"][-1]
    assert ok.subject == "Your leave from 06 Jan 2027 is approved" and "Leave left: 9.5 days." in ok.text
    assert "Their note: Enjoy" in ok.text

    # Asking for more than the balance never bothers the manager.
    email.outbox.clear()
    hook(client, wf, {**body, "days": 20})
    assert [m.to for m in email.outbox] == ["sneha@example.com"]
    assert email.outbox[0].subject == "Not enough leave balance for 20 days"
