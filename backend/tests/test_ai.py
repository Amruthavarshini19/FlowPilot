"""FlowPilot AI: classify / summarise / extract steps, generate-from-text, explain failure and apply fix.

A local stand-in for Groq's OpenAI-compatible API answers with queued JSON, so every rule is checked:
validation and corrective retry, routing by label and confidence, redaction, limits, and the logged calls.
"""

import json

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import AiCall, Workspace
from app.services import ai
from tests.engine_helpers import FakeApi, api, hook, make_workflow, run_detail


class FakeGroq(FakeApi):
    def answer(self, obj: dict | str, status: int = 200) -> None:
        content = obj if isinstance(obj, str) else json.dumps(obj)
        if status != 200:
            self.respond(status, {"error": {"message": content, "code": ""}})
            return
        self.respond(200, {"choices": [{"message": {"content": content}}],
                           "usage": {"prompt_tokens": 120, "completion_tokens": 30}})  # fmt: skip

    def sent(self, i: int = -1) -> dict:
        return json.loads(self.requests[i]["body"])


@pytest.fixture
def groq(monkeypatch):
    g = FakeGroq()
    s = get_settings()
    monkeypatch.setattr(s, "groq_base_url", g.url)
    monkeypatch.setattr(s, "groq_api_key", SecretStr("gsk_test_key"))
    yield g
    g.close()


def _calls(kind: str | None = None) -> list[AiCall]:
    with SessionLocal() as db:
        q = select(AiCall).order_by(AiCall.created_at)
        if kind:
            q = q.where(AiCall.kind == kind)
        return list(db.scalars(q))


def _router_flow(**cfg) -> dict:
    return {
        "nodes": [
            {"id": "start", "type": "trigger.webhook", "name": "Enquiry", "config": {}},
            {"id": "sort", "type": "ai.classify", "name": "Sort", "config": {
                "text": "{{ trigger.body.message }}",
                "labels": [{"key": "Sales", "value": "wants to buy"}, {"key": "Support", "value": "has a problem"},
                           {"key": "Spam", "value": "ads"}], **cfg}},
            {"id": "sales", "type": "data.set", "name": "Sales path", "config": {"fields": [{"key": "p", "value": "s"}]}},
            {"id": "review", "type": "data.set", "name": "Review path", "config": {"fields": [{"key": "p", "value": "r"}]}},
        ],
        "edges": [{"source": "start", "target": "sort"},
                  {"source": "sort", "target": "sales", "handle": "sales"},
                  {"source": "sort", "target": "review", "handle": "needs_review"}],
    }  # fmt: skip


def test_classify_routes_by_label_and_logs_the_call(client, ws, groq):
    wf = make_workflow(client, ws, definition=_router_flow())
    groq.answer({"label": "Sales", "confidence": 92, "reason": "Asks for a bulk price.", "urgency": "high"})
    run = run_detail(client, ws, hook(client, wf, {"message": "Price for 40 kurtas by 28 Dec?"}).json()["run_id"])
    assert run["status"] == "succeeded", [(s["node_id"], s["error"]) for s in run["steps"]]
    sort = next(s for s in run["steps"] if s["node_id"] == "sort")
    assert sort["handle"] == "sales" and sort["output"]["label"] == "Sales" and sort["output"]["confidence"] == 92
    assert [s["node_id"] for s in run["steps"]] == ["start", "sort", "sales"]
    sent = groq.sent()
    assert sent["response_format"] == {"type": "json_object"} and sent["max_tokens"] == 200
    assert "40 kurtas" in sent["messages"][1]["content"]
    [call] = _calls("classify")
    assert call.status == "ok" and call.input_tokens == 120 and call.run_id is not None and call.node_id == "sort"


def test_low_confidence_goes_to_review_and_bad_labels_are_corrected(client, ws, groq):
    wf = make_workflow(client, ws, definition=_router_flow(min_confidence=70))
    groq.answer({"label": "Enquiry", "confidence": 80, "reason": "x"})  # not one of the labels
    groq.answer({"label": "sales", "confidence": 55, "reason": "Could be a reseller."})
    run = run_detail(client, ws, hook(client, wf, {"message": "hello, interested"}).json()["run_id"])
    sort = next(s for s in run["steps"] if s["node_id"] == "sort")
    assert sort["handle"] == "needs_review" and sort["output"]["needs_review"] is True
    assert sort["output"]["label"] == "Sales"  # best guess kept, in the label's own spelling
    assert "label must be exactly one of" in groq.sent()["messages"][-1]["content"]
    assert _calls("classify")[0].attempts == 2


def test_invalid_answers_twice_fail_the_step_without_retrying(client, ws, groq):
    wf = make_workflow(client, ws, definition=_router_flow())
    groq.answer("not json at all")
    groq.answer({"label": "Nope", "confidence": 101, "reason": "x"})
    run = run_detail(client, ws, hook(client, wf, {"message": "hi"}).json()["run_id"])
    assert run["status"] == "failed" and run["error"]["code"] == "AI_INVALID_OUTPUT"
    assert _calls("classify")[0].status == "invalid"


def test_secrets_cards_and_aadhaar_never_reach_the_model(client, ws, groq):
    client.put(f"{api(ws)}/connections/secrets/SHOP_TOKEN", json={"value": "tok_live_9f8e7d6c"})
    wf = make_workflow(client, ws, definition=_router_flow(text="{{ trigger.body.message }} {{ secrets.SHOP_TOKEN }}"))
    groq.answer({"label": "Support", "confidence": 90, "reason": "Payment problem."})
    msg = "Card 4111 1111 1111 1111 was charged twice, Aadhaar 2345 6789 0123, OTP 482913"
    hook(client, wf, {"message": msg})
    content = groq.sent()["messages"][1]["content"]
    for leaked in ("tok_live_9f8e7d6c", "4111 1111 1111 1111", "2345 6789 0123", "482913"):
        assert leaked not in content
    assert "[card number removed]" in content and "[Aadhaar number removed]" in content


def test_busy_ai_is_retried_later(client, ws, groq, frozen):
    wf = make_workflow(client, ws, definition=_router_flow())
    groq.answer("rate limited", status=429)
    run = run_detail(client, ws, hook(client, wf, {"message": "hi"}).json()["run_id"])
    assert run["status"] == "retrying"


def test_monthly_limit_and_missing_key(client, ws, groq, monkeypatch):
    wf = make_workflow(client, ws, definition=_router_flow())
    monkeypatch.setitem(ai.MONTHLY_LIMIT, next(iter(ai.MONTHLY_LIMIT)), 0)
    with SessionLocal() as db:
        db.get(Workspace, __import__("uuid").UUID(ws)).plan = next(iter(ai.MONTHLY_LIMIT))
        db.commit()
    run = run_detail(client, ws, hook(client, wf, {"message": "hi"}).json()["run_id"])
    assert run["error"]["code"] == "AI_LIMIT" and groq.requests == []
    status = client.get(f"{api(ws)}/ai/status").json()
    assert status["used"] == 0 and status["limit"] == 0 and status["configured"] is True

    monkeypatch.setattr(get_settings(), "groq_api_key", None)
    run = run_detail(client, ws, hook(client, wf, {"message": "hi"}).json()["run_id"])
    assert run["error"]["code"] == "AI_NOT_CONFIGURED"


def test_classify_exits_follow_the_labels(client, ws):
    flow = _router_flow()
    flow["edges"].append({"source": "sort", "target": "review", "handle": "billing"})
    wf = client.post(f"{api(ws)}/workflows", json={"definition": flow}).json()
    assert any("no “billing” exit" in i["message"] for i in wf["issues"])


def test_summary_with_invented_numbers_is_sent_back(client, ws, groq):
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "In", "config": {}},
                      {"id": "brief", "type": "ai.summarize", "name": "Brief",
                       "config": {"text": "{{ trigger.body.message }}", "max_words": 30}}],
            "edges": [{"source": "start", "target": "brief"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow)
    groq.answer({"summary": "Wants 50 kurtas by 28 Dec for ₹20,000.", "detected_language": "English"})
    groq.answer({"summary": "Wants 40 kurtas delivered to Kochi by 28 Dec.", "detected_language": "Hinglish"})
    msg = "Bhaiya 40 kurtas chahiye, 28 Dec tak Kochi delivery ho jayegi?"
    run = run_detail(client, ws, hook(client, wf, {"message": msg}).json()["run_id"])
    out = run["steps"][1]["output"]
    assert out["summary"].startswith("Wants 40 kurtas") and out["detected_language"] == "Hinglish"
    assert (
        "aren't in the text" in groq.sent()["messages"][-1]["content"]
        and "50" in groq.sent()["messages"][-1]["content"]
    )


def test_extract_flags_missing_fields(client, ws, groq):
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "In", "config": {}},
                      {"id": "read", "type": "ai.extract", "name": "Read",
                       "config": {"text": "{{ trigger.body.message }}",
                                  "fields": [{"key": "order_id", "value": "order no"},
                                             {"key": "amount", "value": "rupees"}]}},
                      {"id": "ask", "type": "data.set", "name": "Ask for it", "config": {"fields": [{"key": "a", "value": "1"}]}}],
            "edges": [{"source": "start", "target": "read"},
                      {"source": "read", "target": "ask", "handle": "incomplete"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow)
    groq.answer({"fields": {"order_id": {"value": "ORD-1042", "confidence": 97}}})  # amount left out
    groq.answer({"fields": {"order_id": {"value": "ORD-1042", "confidence": 97},
                            "amount": {"value": None, "confidence": 0}}})  # fmt: skip
    run = run_detail(client, ws, hook(client, wf, {"message": "Return ORD-1042 please"}).json()["run_id"])
    read = run["steps"][1]
    assert read["handle"] == "incomplete" and read["output"]["missing"] == ["amount"]
    assert read["output"]["order_id"] == "ORD-1042"
    assert [s["node_id"] for s in run["steps"]] == ["start", "read", "ask"]


GENERATED = {
    "name": "Sort support emails",
    "description": "Classifies each request and tells the right person.",
    "nodes": [
        {"id": "start", "type": "trigger.webhook", "name": "Request received", "config": {}},
        {"id": "sort", "type": "ai.classify", "name": "AI: urgency", "config": {
            "text": "{{ trigger.body.message }}", "labels": [{"key": "Urgent", "value": "now"},
                                                              {"key": "Normal", "value": "later"}]}},
        {"id": "alert", "type": "action.email", "name": "Alert me", "config": {
            "to": "OWNER", "subject": "Urgent: {{ trigger.body.subject }}", "body": "{{ trigger.body.message }}"}},
    ],
    "edges": [{"source": "start", "target": "sort"}, {"source": "sort", "target": "alert", "handle": "urgent"}],
    "notes": ["Choose who gets normal requests."],
}  # fmt: skip


def test_generate_validates_against_real_blocks_and_retries_once(client, ws, groq):
    bad = json.loads(json.dumps(GENERATED))
    bad["nodes"][2]["type"] = "action.whatsapp_magic"
    groq.answer(bad)
    good = json.loads(json.dumps(GENERATED))
    good["nodes"][2]["config"]["to"] = "me@example.com"
    groq.answer(good)
    res = client.post(f"{api(ws)}/ai/generate", json={"prompt": "Sort incoming support emails by urgency and "
                                                                  "tell the right person."})  # fmt: skip
    assert res.status_code == 201, res.text
    body = res.json()
    wf = body["workflow"]
    assert wf["name"] == "Sort support emails" and body["notes"] == ["Choose who gets normal requests."]
    assert [n["type"] for n in wf["draft_definition"]["nodes"]] == ["trigger.webhook", "ai.classify", "action.email"]
    assert wf["draft_definition"]["nodes"][1]["config"]["min_confidence"] == 70  # defaults filled in
    assert "don't exist: action.whatsapp_magic" in groq.sent()["messages"][-1]["content"]
    catalogue = groq.sent(0)["messages"][1]["content"]
    assert "ai.classify" in catalogue and "sheets.add_row" in catalogue
    audit = client.get(f"{api(ws)}/audit?action=workflow.generated").json()["items"]
    assert audit and audit[0]["summary"]["steps"] == 3


def test_generate_refuses_after_two_bad_answers(client, ws, groq):
    bad = json.loads(json.dumps(GENERATED))
    bad["edges"].append({"source": "alert", "target": "start"})
    groq.answer(bad)
    groq.answer(bad)
    res = client.post(f"{api(ws)}/ai/generate", json={"prompt": "Sort support emails by urgency please"})
    assert res.status_code == 400 and res.json()["error"]["code"] == "AI_INVALID_OUTPUT"
    assert client.get(f"{api(ws)}/workflows").json() == []


def test_explain_then_apply_fix_publishes_a_version_and_replays(client, ws, groq, fake_api):
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                      {"id": "call", "type": "action.http", "name": "Check stock",
                       "config": {"url": fake_api.url + "/stokc", "method": "GET", "retries": 0}}],
            "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow)
    fake_api.respond(404, {"error": "no such path"})
    run_id = hook(client, wf, {"sku": "K-40"}).json()["run_id"]
    assert run_detail(client, ws, run_id)["status"] == "failed"

    groq.answer({"cause": "The stock service has no page at /stokc; it looks like a typo.",
                 "fix": "Change the address to /stock.", "category": "settings", "retry_will_help": False,
                 "change": {"node_id": "call", "field": "url", "value": fake_api.url + "/stock",
                            "why": "Typo in the path."}})  # fmt: skip
    ex = client.post(f"{api(ws)}/runs/{run_id}/explain", json={}).json()
    assert ex["category_label"] == "A step's settings" and ex["change"]["new"].endswith("/stock")
    assert ex["change"]["field_label"] == "URL" and ex["step"]["id"] == "call"
    sent = groq.sent()["messages"][1]["content"]
    assert "/stokc" in sent and "404" in sent
    n = len(groq.requests)
    assert client.post(f"{api(ws)}/runs/{run_id}/explain", json={}).json() == ex  # kept, not asked again
    assert len(groq.requests) == n
    assert run_detail(client, ws, run_id)["explanation"]["cause"].startswith("The stock service")

    res = client.post(f"{api(ws)}/runs/{run_id}/apply-fix")
    assert res.status_code == 202, res.text
    new = run_detail(client, ws, res.json()["id"])
    assert new["status"] == "succeeded" and fake_api.requests[-1]["path"] == "/stock"
    detail = client.get(f"{api(ws)}/workflows/{wf['id']}").json()
    assert detail["active_version"] == 2 and "FlowPilot AI" in detail["versions"][0]["note"]
    actions = [a["action"] for a in client.get(f"{api(ws)}/audit").json()["items"]]
    assert "workflow.ai_fix_applied" in actions and "run.explained" in actions


def test_a_fix_for_a_test_run_goes_into_the_draft(client, ws, groq, fake_api):
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                      {"id": "call", "type": "action.http", "name": "Check stock",
                       "config": {"url": fake_api.url + "/stokc", "method": "GET", "retries": 0}}],
            "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow, publish=False)
    fake_api.respond(404, {})
    run_id = client.post(f"{api(ws)}/workflows/{wf['id']}/test", json={"body": {}}).json()["short_id"]
    groq.answer({"cause": "Typo.", "fix": "Use /stock.", "category": "settings", "retry_will_help": False,
                 "change": {"node_id": "call", "field": "url", "value": fake_api.url + "/stock"}})  # fmt: skip
    client.post(f"{api(ws)}/runs/{run_id}/explain", json={})
    res = client.post(f"{api(ws)}/runs/{run_id}/apply-fix")
    assert res.status_code == 202, res.text
    new = run_detail(client, ws, res.json()["id"])
    assert new["is_test"] and new["status"] == "succeeded"
    detail = client.get(f"{api(ws)}/workflows/{wf['id']}").json()
    assert detail["status"] == "draft" and detail["active_version"] is None  # nothing published behind your back
    assert detail["draft_definition"]["nodes"][1]["config"]["url"].endswith("/stock")


def test_unsafe_or_invalid_fixes_are_never_offered(client, ws, groq, fake_api):
    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                      {"id": "call", "type": "action.http", "name": "Call", "config": {"url": fake_api.url + "/x",
                                                                                     "retries": 0}}],
            "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow)
    fake_api.respond(500, {})
    run_id = hook(client, wf, {}).json()["run_id"]
    groq.answer({"cause": "c", "fix": "f", "category": "outside_service", "retry_will_help": True,
                 "change": {"node_id": "call", "field": "method", "value": "TELEPORT"}})  # fmt: skip
    groq.answer({"cause": "c", "fix": "f", "category": "outside_service", "retry_will_help": True, "change": None})
    ex = client.post(f"{api(ws)}/runs/{run_id}/explain", json={}).json()
    assert ex["change"] is None and ex["retry_will_help"] is True
    assert client.post(f"{api(ws)}/runs/{run_id}/apply-fix").status_code == 400


def test_viewers_can_ask_why_but_not_apply_or_generate(client, ws, groq, fake_api):
    from tests.conftest import verified_user
    from tests.test_team import _link_token, _other

    flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                      {"id": "call", "type": "action.http", "name": "Call", "config": {"url": fake_api.url + "/x",
                                                                                     "retries": 0}}],
            "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
    wf = make_workflow(client, ws, definition=flow)
    fake_api.respond(500, {})
    run_id = hook(client, wf, {}).json()["run_id"]
    client.post(f"{api(ws)}/invitations", json={"email": "ravi@example.com", "role": "viewer"})
    ravi = _other(client)
    verified_user(ravi, "ravi@example.com", "Ravi Kumar")
    assert ravi.post(f"/api/v1/invitations/{_link_token('ravi@example.com')}/accept").status_code == 200
    assert ravi.post(f"{api(ws)}/ai/generate", json={"prompt": "something useful please"}).status_code == 403
    groq.answer({"cause": "The service was down.", "fix": "Retry later.", "category": "outside_service",
                 "retry_will_help": True, "change": None})  # fmt: skip
    assert ravi.post(f"{api(ws)}/runs/{run_id}/explain", json={}).status_code == 200
    assert ravi.post(f"{api(ws)}/runs/{run_id}/apply-fix").status_code == 403


def test_a_whole_object_can_be_read_as_text(client, ws, groq):
    wf = make_workflow(client, ws, definition=_router_flow(text="{{ trigger.body }}"))
    groq.answer({"label": "Sales", "confidence": 90, "reason": "Price question."})
    run = run_detail(client, ws, hook(client, wf, {"name": "Meera", "message": "Price for 5 sarees?"}).json()["run_id"])
    assert run["status"] == "succeeded", run["error"]
    assert '"message": "Price for 5 sarees?"' in groq.sent()["messages"][1]["content"]


def test_redact_rules():
    assert ai.redact("card 4111-1111-1111-1111 ok") == "card [card number removed] ok"
    assert ai.redact("order 1234567890123 ok") == "order 1234567890123 ok"  # not a valid card: kept
    assert ai.redact("Your OTP is 4821") == "Your OTP is [removed]"
    assert ai.redact("key abcd1234 here", ["abcd1234"]) == "key [secret removed] here"
