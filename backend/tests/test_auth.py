from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.models import AuditLog, OneTimeToken, RefreshSession, User
from app.services import email
from tests.conftest import PASSWORD, last_code, signup, verified_user


def test_signup_creates_unverified_user_signs_in_and_emails_code(client):
    body = signup(client)
    assert body["user"]["email"] == "priya@madrasthreads.in"
    assert body["user"]["email_verified"] is False
    assert body["workspaces"] == []
    assert "fp_access" in client.cookies and "fp_refresh" in client.cookies
    assert len(email.outbox) == 1 and len(last_code()) == 6
    # The code is only stored hashed.
    with SessionLocal() as db:
        assert last_code() not in db.scalar(select(OneTimeToken.token_hash))
        assert db.scalar(select(User.password_hash)).startswith("$argon2")


def test_signup_normalises_email_and_rejects_duplicates(client):
    signup(client, "Priya@MadrasThreads.in")
    res = client.post(
        "/api/v1/auth/signup", json={"name": "Other", "email": "priya@madrasthreads.in", "password": PASSWORD}
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "email_taken"


def test_signup_validation_errors_name_the_field(client):
    res = client.post("/api/v1/auth/signup", json={"name": "", "email": "not-an-email", "password": "short"})
    assert res.status_code == 422
    fields = {d["field"] for d in res.json()["error"]["details"]}
    assert fields == {"name", "email", "password"}


def test_verify_email_with_correct_code(client):
    body = verified_user(client)
    assert body["user"]["email_verified"] is True


def test_wrong_code_counts_attempts_then_locks(client):
    signup(client)
    good = last_code()
    bad = "000000" if good != "000000" else "111111"
    for left in (4, 3, 2, 1):
        res = client.post("/api/v1/auth/verify-email", json={"code": bad})
        assert res.status_code == 400
        assert res.json()["error"]["details"]["attempts_left"] == left
    res = client.post("/api/v1/auth/verify-email", json={"code": bad})
    assert res.json()["error"]["code"] == "code_locked"
    # Even the right code no longer works once locked.
    res = client.post("/api/v1/auth/verify-email", json={"code": good})
    assert res.json()["error"]["code"] == "code_locked"


def test_expired_code_is_rejected(client):
    signup(client)
    with SessionLocal() as db:
        db.execute(update(OneTimeToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
    res = client.post("/api/v1/auth/verify-email", json={"code": last_code()})
    assert res.json()["error"]["code"] == "code_expired"


def test_resend_has_cooldown_and_invalidates_old_code(client):
    signup(client)
    old = last_code()
    # The sign-up email doesn't start the cooldown, so the first resend works.
    assert client.post("/api/v1/auth/resend-code").status_code == 202
    new = last_code()
    res = client.post("/api/v1/auth/resend-code")
    assert res.status_code == 429
    assert 0 < res.json()["error"]["details"]["retry_after"] <= 30
    if old != new:
        assert client.post("/api/v1/auth/verify-email", json={"code": old}).status_code == 400
    assert client.post("/api/v1/auth/verify-email", json={"code": new}).status_code == 200


def test_unverified_user_cannot_create_workspace(client):
    signup(client)
    res = client.post("/api/v1/workspaces", json={"name": "Shop"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "email_not_verified"


def test_login_success_and_generic_failure(client):
    verified_user(client)
    client.cookies.clear()
    assert client.get("/api/v1/me").status_code == 401

    wrong = client.post("/api/v1/auth/login", json={"email": "priya@madrasthreads.in", "password": "nope-nope"})
    unknown = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]

    res = client.post("/api/v1/auth/login", json={"email": "PRIYA@madrasthreads.in", "password": PASSWORD})
    assert res.status_code == 200
    assert client.get("/api/v1/me").json()["user"]["name"] == "Priya Raman"


def test_login_is_rate_limited(client):
    verified_user(client)
    for _ in range(10):
        client.post("/api/v1/auth/login", json={"email": "priya@madrasthreads.in", "password": "wrong-pass"})
    res = client.post("/api/v1/auth/login", json={"email": "priya@madrasthreads.in", "password": PASSWORD})
    assert res.status_code == 429


def test_refresh_rotates_token(client):
    verified_user(client)
    first = client.cookies.get("fp_refresh")
    assert client.post("/api/v1/auth/refresh").status_code == 204
    second = client.cookies.get("fp_refresh")
    assert first != second
    assert client.get("/api/v1/me").status_code == 200


def test_reusing_an_old_refresh_token_ends_the_whole_session(client):
    verified_user(client)
    stolen = client.cookies.get("fp_refresh")
    client.post("/api/v1/auth/refresh")
    client.post("/api/v1/auth/refresh")  # the newer token has been used: the real browser has moved on
    current = client.cookies.get("fp_refresh")
    # Push the rotations outside the two-tabs grace window (keeping their order).
    with SessionLocal() as db:
        for row in db.scalars(select(RefreshSession).where(RefreshSession.replaced_at.is_not(None))):
            row.replaced_at -= timedelta(minutes=5)
        db.commit()

    client.cookies.set("fp_refresh", stolen, path="/api/v1/auth")
    res = client.post("/api/v1/auth/refresh")
    assert res.json()["error"]["code"] == "session_reused"
    # The legitimate latest token was revoked too.
    client.cookies.set("fp_refresh", current, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").json()["error"]["code"] == "session_expired"


def test_a_lost_refresh_answer_does_not_end_the_login(client):
    """The server rotated the token but the browser never stored the new one (page change, restart)."""
    verified_user(client)
    kept = client.cookies.get("fp_refresh")
    res = client.post("/api/v1/auth/refresh")
    lost = res.cookies.get("fp_refresh")
    with SessionLocal() as db:
        db.execute(update(RefreshSession).where(RefreshSession.replaced_at.is_not(None))
                   .values(replaced_at=datetime.now(UTC) - timedelta(minutes=20)))  # fmt: skip
        db.commit()
    client.cookies.clear()
    client.cookies.set("fp_refresh", kept, path="/api/v1/auth")
    res = client.post("/api/v1/auth/refresh")
    assert res.status_code == 204, res.text
    assert client.get("/api/v1/me").status_code == 200
    # The answer that never arrived can't be used later by anyone.
    client.cookies.clear()
    client.cookies.set("fp_refresh", lost, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_refresh_race_between_tabs_is_not_treated_as_theft(client):
    verified_user(client)

    def refresh_with(token):
        client.cookies.clear()
        client.cookies.set("fp_refresh", token, path="/api/v1/auth")
        return client.post("/api/v1/auth/refresh")

    old = client.cookies.get("fp_refresh")
    new = refresh_with(old).cookies.get("fp_refresh")
    # A late request with the just-rotated token gets a working token of its own instead of an error...
    res = refresh_with(old)
    assert res.status_code == 204
    late = res.cookies.get("fp_refresh")
    assert late not in (old, new)
    assert client.get("/api/v1/me").status_code == 200
    # ...so neither browser is later mistaken for a thief.
    assert refresh_with(late).status_code == 204
    assert refresh_with(new).status_code == 204


def test_logout_revokes_session(client):
    verified_user(client)
    token = client.cookies.get("fp_refresh")
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set("fp_refresh", token, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_expired_access_token_reports_token_expired(client, monkeypatch):
    from app.core import security

    verified_user(client)
    monkeypatch.setattr(security, "ACCESS_TOKEN_TTL", timedelta(seconds=-1))
    client.post("/api/v1/auth/refresh")
    res = client.get("/api/v1/me")
    assert res.status_code == 401 and res.json()["error"]["code"] == "token_expired"


def test_forgot_and_reset_password(client):
    verified_user(client)
    client.cookies.clear()
    unknown = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    known = client.post("/api/v1/auth/forgot-password", json={"email": "priya@madrasthreads.in"})
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()

    msg = email.outbox[-1]
    assert msg.subject == "Reset your FlowPilot password"
    token = msg.text.split("token=")[1].split()[0]

    new_password = "a brand new password"
    res = client.post("/api/v1/auth/reset-password", json={"token": token, "password": new_password})
    assert res.status_code == 204
    # Link is single-use.
    again = client.post("/api/v1/auth/reset-password", json={"token": token, "password": new_password})
    assert again.json()["error"]["code"] == "reset_invalid"

    old = client.post("/api/v1/auth/login", json={"email": "priya@madrasthreads.in", "password": PASSWORD})
    assert old.status_code == 401
    new = client.post("/api/v1/auth/login", json={"email": "priya@madrasthreads.in", "password": new_password})
    assert new.status_code == 200


def test_auth_events_are_audited(client):
    verified_user(client)
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditLog.action)))
    assert {"user.signed_up", "user.email_verified"} <= actions
