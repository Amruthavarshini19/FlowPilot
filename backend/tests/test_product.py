"""Search, notifications, security (password and devices) and the getting-started checklist."""

from fastapi.testclient import TestClient

from app.services import email
from tests.conftest import PASSWORD, verified_user
from tests.engine_helpers import FakeApi, api, hook, make_workflow

FLOW = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Order", "config": {}},
                  {"id": "set", "type": "data.set", "name": "Set", "config": {"fields": [{"key": "a", "value": "1"}]}}],
        "edges": [{"source": "start", "target": "set"}]}  # fmt: skip


def test_search_finds_workflows_runs_by_id_or_data_people_and_templates(client, ws):
    wf = make_workflow(client, ws, definition=FLOW, name="Kurta orders")
    run_id = hook(client, wf, {"customer": "Kavya Nair", "order": "ORD-77"}).json()["run_id"]
    s = client.get(f"{api(ws)}/search", params={"q": "kurta"}).json()
    assert [w["name"] for w in s["workflows"]] == ["Kurta orders"]
    assert client.get(f"{api(ws)}/search", params={"q": "Kavya"}).json()["runs"][0]["short_id"] == run_id
    assert client.get(f"{api(ws)}/search", params={"q": run_id.lower()}).json()["runs"][0]["short_id"] == run_id
    assert client.get(f"{api(ws)}/search", params={"q": "priya"}).json()["people"][0]["role"] == "admin"
    assert "Enquiry router with AI" in [
        t["name"] for t in client.get(f"{api(ws)}/search", params={"q": "enquiry"}).json()["templates"]
    ]
    assert client.get(f"{api(ws)}/search", params={"q": "100%_"}).json()["workflows"] == []  # wildcards are literal


def test_a_failing_workflow_rings_the_bell_once_until_read(client, ws):
    fake = FakeApi()
    try:
        flow = {"nodes": [{"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
                          {"id": "call", "type": "action.http", "name": "Call", "config": {"url": fake.url, "retries": 0}}],
                "edges": [{"source": "start", "target": "call"}]}  # fmt: skip
        wf = make_workflow(client, ws, definition=flow, name="Stock sync")
        for _ in range(3):
            fake.respond(500, {})
            hook(client, wf, {})
    finally:
        fake.close()
    n = client.get("/api/v1/notifications").json()
    assert n["unread"] == 1
    [item] = n["items"]
    assert item["title"] == "“Stock sync” failed" and item["count"] == 3 and item["link"].startswith("/runs/run_")
    assert client.post(f"/api/v1/notifications/{item['id']}/read").status_code == 204
    assert client.get("/api/v1/notifications").json()["unread"] == 0


def test_an_invited_existing_user_gets_a_notification(client, ws):
    other = TestClient(client.app, base_url="http://testserver")
    verified_user(other, "ravi@example.com", "Ravi Kumar")
    client.post(f"{api(ws)}/invitations", json={"email": "ravi@example.com", "role": "editor"})
    items = other.get("/api/v1/notifications").json()["items"]
    assert items[0]["title"] == "Priya Raman invited you to Madras Threads" and items[0]["link"] is None


def test_password_change_signs_out_other_devices(client, ws):
    laptop = TestClient(client.app, base_url="http://testserver")
    laptop.post("/api/v1/auth/login", json={"email": "priya@madrasthreads.in", "password": PASSWORD, "remember": True})
    sec = client.get("/api/v1/me/security").json()
    assert sec["has_password"] is True and sec["google_linked"] is False and len(sec["sessions"]) == 2
    assert sum(s["current"] for s in sec["sessions"]) == 1
    bad = client.post("/api/v1/me/password", json={"current_password": "nope", "new_password": "An0ther-Str0ng!"})
    assert bad.status_code == 400
    ok = client.post("/api/v1/me/password", json={"current_password": PASSWORD, "new_password": "An0ther-Str0ng!"})
    assert ok.status_code == 204
    assert laptop.post("/api/v1/auth/refresh").status_code == 401  # the other device is signed out
    assert client.get("/api/v1/me").status_code == 200  # this one stays in
    assert len(client.get("/api/v1/me/security").json()["sessions"]) == 1
    assert any("password was changed" in m.subject for m in email.outbox)


def test_sign_out_one_device(client, ws):
    laptop = TestClient(client.app, base_url="http://testserver")
    laptop.post("/api/v1/auth/login", json={"email": "priya@madrasthreads.in", "password": PASSWORD, "remember": True})
    other = next(s for s in client.get("/api/v1/me/security").json()["sessions"] if not s["current"])
    assert client.delete(f"/api/v1/me/sessions/{other['id']}").status_code == 204
    assert laptop.post("/api/v1/auth/refresh").status_code == 401


def test_checklist_ticks_from_real_activity(client, ws):
    steps = {s["key"]: s["done"] for s in client.get(f"{api(ws)}/getting-started").json()["steps"]}
    assert not any(steps.values())
    wf = make_workflow(client, ws, definition=FLOW)
    hook(client, wf, {})
    g = client.get(f"{api(ws)}/getting-started").json()
    steps = {s["key"]: s["done"] for s in g["steps"]}
    assert steps["create"] and steps["publish"] and steps["live"] and not steps["test"] and not steps["connect"]
    assert g["done"] == 3 and g["total"] == 6
