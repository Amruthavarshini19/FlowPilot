"""Team invitations, roles and removal."""

import re

from fastapi.testclient import TestClient

from app.services import email
from tests.conftest import create_workspace, verified_user

OWNER = "priya@madrasthreads.in"


def _setup(client) -> str:
    verified_user(client)
    return create_workspace(client)["id"]


def _link_token(to: str) -> str:
    msg = next(m for m in reversed(email.outbox) if m.to == to and "invited you" in m.subject)
    return re.search(r"/invite/([\w-]+)", msg.text).group(1)


def _other(client) -> TestClient:
    return TestClient(client.app, base_url="http://testserver")


def test_invite_email_link_and_accept_with_a_new_account(client):
    ws = _setup(client)
    res = client.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "Ravi@Example.com", "role": "viewer"})
    assert res.status_code == 201, res.text
    assert res.json()["status"] == "pending" and res.json()["email"] == "ravi@example.com"
    msg = next(m for m in email.outbox if m.to == "ravi@example.com")
    assert "Priya Raman invited you to Madras Threads" in msg.subject
    assert "as a viewer" in msg.text and "http://localhost:5173/invite/" in msg.text
    token = _link_token("ravi@example.com")

    ravi = _other(client)
    preview = ravi.get(f"/api/v1/invitations/{token}").json()
    assert preview == {"workspace_name": "Madras Threads", "email": "ravi@example.com", "role": "viewer",
                       "invited_by": "Priya Raman", "status": "pending", "has_account": False}  # fmt: skip
    verified_user(ravi, "ravi@example.com", "Ravi Kumar")
    res = ravi.post(f"/api/v1/invitations/{token}/accept")
    assert res.status_code == 200, res.text
    assert [w["role"] for w in res.json()["me"]["workspaces"]] == ["viewer"]
    # Viewers can look but not change.
    assert ravi.get(f"/api/v1/workspaces/{ws}/workflows").status_code == 200
    assert ravi.post(f"/api/v1/workspaces/{ws}/workflows", json={"name": "x"}).status_code == 403
    members = client.get(f"/api/v1/workspaces/{ws}/members").json()
    assert {(m["email"], m["role"]) for m in members} == {(OWNER, "admin"), ("ravi@example.com", "viewer")}
    assert client.get(f"/api/v1/workspaces/{ws}/invitations").json() == []  # no longer pending
    # The link can't be used by anyone else afterwards.
    assert ravi.post(f"/api/v1/invitations/{token}/accept").status_code == 200  # same person: harmless
    stranger = _other(client)
    verified_user(stranger, "someone@example.com", "Someone")
    assert stranger.post(f"/api/v1/invitations/{token}/accept").json()["error"]["code"] == "invite_used"


def test_invite_is_only_for_the_invited_address(client):
    ws = _setup(client)
    client.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "ravi@example.com", "role": "editor"})
    token = _link_token("ravi@example.com")
    other = _other(client)
    verified_user(other, "mallory@example.com", "Mallory")
    res = other.post(f"/api/v1/invitations/{token}/accept")
    assert res.status_code == 403 and res.json()["error"]["code"] == "invite_wrong_account"
    assert "ravi@example.com" in res.json()["error"]["message"]


def test_resend_replaces_the_link_and_revoke_kills_it(client):
    ws = _setup(client)
    inv = client.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "ravi@example.com"}).json()
    first = _link_token("ravi@example.com")
    assert client.post(f"/api/v1/workspaces/{ws}/invitations/{inv['id']}/resend").status_code == 200
    second = _link_token("ravi@example.com")
    assert first != second
    assert client.get(f"/api/v1/invitations/{first}").status_code == 404
    assert client.get(f"/api/v1/invitations/{second}").json()["role"] == "editor"
    assert client.delete(f"/api/v1/workspaces/{ws}/invitations/{inv['id']}").status_code == 204
    assert client.get(f"/api/v1/invitations/{second}").status_code == 404


def test_only_admins_manage_the_team(client):
    ws = _setup(client)
    client.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "ed@example.com", "role": "editor"})
    ed = _other(client)
    verified_user(ed, "ed@example.com", "Ed")
    ed.post(f"/api/v1/invitations/{_link_token('ed@example.com')}/accept")
    assert ed.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "x@example.com"}).status_code == 403
    assert ed.get(f"/api/v1/workspaces/{ws}/invitations").status_code == 403
    me = client.get("/api/v1/me").json()["user"]["id"]
    assert ed.patch(f"/api/v1/workspaces/{ws}/members/{me}", json={"role": "viewer"}).status_code == 403
    assert ed.delete(f"/api/v1/workspaces/{ws}/members/{me}").status_code == 403


def test_roles_change_and_the_last_admin_is_protected(client):
    ws = _setup(client)
    me = client.get("/api/v1/me").json()["user"]["id"]
    res = client.patch(f"/api/v1/workspaces/{ws}/members/{me}", json={"role": "editor"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "last_admin"
    assert client.delete(f"/api/v1/workspaces/{ws}/members/{me}").json()["error"]["code"] == "last_admin"

    client.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "ed@example.com", "role": "editor"})
    ed = _other(client)
    verified_user(ed, "ed@example.com", "Ed")
    ed.post(f"/api/v1/invitations/{_link_token('ed@example.com')}/accept")
    ed_id = ed.get("/api/v1/me").json()["user"]["id"]
    members = client.patch(f"/api/v1/workspaces/{ws}/members/{ed_id}", json={"role": "admin"}).json()
    assert {m["email"]: m["role"] for m in members}["ed@example.com"] == "admin"
    # With two admins, either can step down or leave.
    assert client.patch(f"/api/v1/workspaces/{ws}/members/{me}", json={"role": "viewer"}).status_code == 200
    # Removing someone ends their access straight away.
    assert ed.delete(f"/api/v1/workspaces/{ws}/members/{me}").status_code == 204
    assert client.get(f"/api/v1/workspaces/{ws}").status_code == 404
    actions = [a["action"] for a in ed.get(f"/api/v1/workspaces/{ws}/audit").json()["items"]]
    assert {"member.invited", "member.joined", "member.role_changed", "member.removed"} <= set(actions)


def test_inviting_an_existing_member_is_refused(client):
    ws = _setup(client)
    res = client.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": OWNER})
    assert res.status_code == 409 and res.json()["error"]["code"] == "already_member"
