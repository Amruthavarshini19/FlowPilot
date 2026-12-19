"""Sign in with Google: state and nonce checks, new accounts, linking an existing account, refusals."""

import time
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from tests.conftest import verified_user
from tests.engine_helpers import FakeApi

CLIENT_ID = "123-test.apps.googleusercontent.com"


@pytest.fixture
def google(monkeypatch):
    g = FakeApi()
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(s, "google_client_secret", SecretStr("test-secret"))
    monkeypatch.setattr(s, "google_token_url", g.url + "/token")
    yield g
    g.close()


def _start(client, next_path="/templates") -> dict:
    res = client.get("/api/v1/auth/google/start", params={"next": next_path}, follow_redirects=False)
    assert res.status_code == 302
    loc = urlsplit(res.headers["location"])
    assert loc.netloc == "accounts.google.com"
    q = {k: v[0] for k, v in parse_qs(loc.query).items()}
    assert q["scope"] == "openid email profile" and q["redirect_uri"].endswith("/api/v1/auth/google/callback")
    return q


def _google_answers(g, expected_nonce, **claims):
    body = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "nonce": expected_nonce, "exp": int(time.time()) + 300,
            "sub": "1098765", "email": "meera@gmail.com", "email_verified": True, "name": "Meera Iyer", **claims}  # fmt: skip
    g.respond(200, {"access_token": "at", "id_token": jwt.encode(body, "not-checked", algorithm="HS256")})


def _callback(client, q, code="c0de"):
    return client.get("/api/v1/auth/google/callback", params={"code": code, "state": q["state"]},
                      follow_redirects=False)  # fmt: skip


def test_new_person_gets_a_verified_account(client, google):
    q = _start(client)
    _google_answers(google, q["nonce"])
    res = _callback(client, q)
    assert res.status_code == 302 and res.headers["location"].endswith("/auth/done?next=%2Ftemplates")
    me = client.get("/api/v1/me").json()
    assert me["user"]["email"] == "meera@gmail.com" and me["user"]["name"] == "Meera Iyer"
    assert me["user"]["email_verified"] is True and me["workspaces"] == []
    sent = parse_qs(google.requests[-1]["body"])
    assert sent["grant_type"] == ["authorization_code"] and sent["code"] == ["c0de"]
    # Signing in again finds the same account by Google's id, even if the email changed at Google.
    client.cookies.clear()
    q = _start(client)
    _google_answers(google, q["nonce"], email="meera.iyer@gmail.com")
    _callback(client, q)
    assert client.get("/api/v1/me").json()["user"]["email"] == "meera@gmail.com"


def test_existing_password_account_is_linked_by_verified_email(client, google):
    verified_user(client, "priya@madrasthreads.in", "Priya Raman")
    client.cookies.clear()
    q = _start(client)
    _google_answers(google, q["nonce"], email="Priya@MadrasThreads.in", sub="555")
    _callback(client, q)
    me = client.get("/api/v1/me").json()
    assert me["user"]["name"] == "Priya Raman"  # the same account, not a new one


@pytest.mark.parametrize(
    ("claims", "message"),
    [({"nonce": "someone-elses"}, "didn't match"), ({"aud": "other-app"}, "didn't match"),
     ({"email_verified": False}, "isn't verified")],
)  # fmt: skip
def test_answers_that_dont_belong_to_this_sign_in_are_refused(client, google, claims, message):
    q = _start(client)
    _google_answers(google, q["nonce"], **claims)
    res = _callback(client, q)
    assert "/login?google_error=" in res.headers["location"]
    assert message.replace(" ", "+").replace("'", "%27") in res.headers["location"]
    assert client.get("/api/v1/me").status_code == 401


def test_a_state_works_once_and_cancel_is_explained(client, google):
    q = _start(client)
    _google_answers(google, q["nonce"])
    assert "/auth/done" in _callback(client, q).headers["location"]
    client.cookies.clear()
    assert "already+used" in _callback(client, q).headers["location"]
    res = client.get("/api/v1/auth/google/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert "cancelled" in res.headers["location"]


def test_next_path_cannot_point_to_another_site(client, google):
    q = _start(client, next_path="//evil.example/steal")
    _google_answers(google, q["nonce"])
    assert _callback(client, q).headers["location"].endswith("/auth/done?next=")
    assert client.get("/api/v1/auth/providers").json() == {"google": True}
