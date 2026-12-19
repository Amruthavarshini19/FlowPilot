from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import AuditLog, Membership, Role
from tests.conftest import create_workspace, verified_user


def test_onboarding_creates_workspace_with_creator_as_admin(client):
    verified_user(client)
    ws = create_workspace(
        client, "Madras Threads", team_size="2_10", goals=["payments_invoices", "enquiries_leads"],
        apps=["Google Sheets", "WhatsApp"], plan="starter",
    )  # fmt: skip
    assert ws["role"] == "admin"
    assert ws["timezone"] == "Asia/Kolkata"
    assert ws["plan"] == "starter"
    assert ws["goals"] == ["payments_invoices", "enquiries_leads"]

    me = client.get("/api/v1/me").json()
    assert [w["name"] for w in me["workspaces"]] == ["Madras Threads"]


def test_unknown_goal_is_rejected(client):
    verified_user(client)
    res = client.post("/api/v1/workspaces", json={"name": "X", "goals": ["world_domination"]})
    assert res.status_code == 422


def test_admin_can_update_workspace_and_change_is_audited(client):
    verified_user(client)
    ws = create_workspace(client)
    res = client.patch(f"/api/v1/workspaces/{ws['id']}", json={"gstin": "33abcde1234f1z5", "name": "MT Store"})
    assert res.status_code == 200
    assert res.json()["gstin"] == "33ABCDE1234F1Z5"
    with SessionLocal() as db:
        entry = db.scalar(select(AuditLog).where(AuditLog.action == "workspace.updated"))
    assert entry.summary["name"] == {"from": "Madras Threads", "to": "MT Store"}


def test_invalid_gstin_is_rejected_and_empty_clears_it(client):
    verified_user(client)
    ws = create_workspace(client)
    bad = client.patch(f"/api/v1/workspaces/{ws['id']}", json={"gstin": "12345"})
    assert bad.status_code == 422
    client.patch(f"/api/v1/workspaces/{ws['id']}", json={"gstin": "33ABCDE1234F1Z5"})
    cleared = client.patch(f"/api/v1/workspaces/{ws['id']}", json={"gstin": ""})
    assert cleared.json()["gstin"] is None


def test_other_users_cannot_see_a_workspace(client):
    verified_user(client)
    ws = create_workspace(client)
    client.cookies.clear()
    verified_user(client, "arjun@example.com", "Arjun Mehta")
    for res in (
        client.get(f"/api/v1/workspaces/{ws['id']}"),
        client.get(f"/api/v1/workspaces/{ws['id']}/members"),
        client.patch(f"/api/v1/workspaces/{ws['id']}", json={"name": "Hacked"}),
    ):
        assert res.status_code == 404
    assert client.get("/api/v1/me").json()["workspaces"] == []


def test_viewer_can_read_but_not_change(client):
    verified_user(client)
    ws = create_workspace(client)
    client.cookies.clear()
    viewer = verified_user(client, "sneha@example.com", "Sneha Reddy")
    # Invites arrive in Phase 4; add the membership directly for now.
    with SessionLocal() as db:
        db.add(Membership(workspace_id=ws["id"], user_id=viewer["user"]["id"], role=Role.viewer))
        db.commit()

    assert client.get(f"/api/v1/workspaces/{ws['id']}").json()["role"] == "viewer"
    members = client.get(f"/api/v1/workspaces/{ws['id']}/members").json()
    assert {m["name"]: m["role"] for m in members} == {"Priya Raman": "admin", "Sneha Reddy": "viewer"}
    res = client.patch(f"/api/v1/workspaces/{ws['id']}", json={"name": "Nope"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "insufficient_role"


def test_user_can_belong_to_several_workspaces(client):
    verified_user(client)
    create_workspace(client, "Client A")
    create_workspace(client, "Client B")
    names = [w["name"] for w in client.get("/api/v1/me").json()["workspaces"]]
    assert names == ["Client A", "Client B"]


def test_update_profile(client):
    verified_user(client)
    res = client.patch("/api/v1/me", json={"name": "Priya R", "timezone": "Asia/Dubai"})
    assert res.json()["user"]["name"] == "Priya R"
    assert client.patch("/api/v1/me", json={"timezone": "Mars/Base"}).status_code == 422
