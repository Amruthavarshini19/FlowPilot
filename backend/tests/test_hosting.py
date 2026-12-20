"""Settings used when FlowPilot is hosted: Brevo email over HTTPS, and host-generated encryption keys."""

import json

from pydantic import SecretStr

from app.core import crypto
from app.core.config import get_settings
from app.services import email


def test_brevo_sends_over_https(monkeypatch, fake_api):
    s = get_settings()
    monkeypatch.setattr(s, "environment", "production")
    monkeypatch.setattr(s, "email_provider", "brevo")
    monkeypatch.setattr(s, "brevo_api_key", SecretStr("xkeysib-test"))
    monkeypatch.setattr(s, "brevo_api_base", fake_api.url)
    monkeypatch.setattr(s, "mail_from", "FlowPilot <alerts@example.com>")
    fake_api.respond(201, {"messageId": "<abc@smtp-relay.brevo.com>"})
    email.deliver(email.OutgoingEmail(to="Priya <priya@example.com>, ravi@example.com", subject="Hi",
                                      text="Plain", html="<b>Rich</b>", reply_to="owner@example.com"))  # fmt: skip
    req = fake_api.requests[0]
    assert req["path"] == "/smtp/email" and req["headers"]["api-key"] == "xkeysib-test"
    body = json.loads(req["body"])
    assert body["sender"] == {"email": "alerts@example.com", "name": "FlowPilot"}
    assert body["to"] == [{"email": "priya@example.com", "name": "Priya"}, {"email": "ravi@example.com"}]
    assert body["htmlContent"] == "<b>Rich</b>" and body["replyTo"] == {"email": "owner@example.com"}
    assert email.outbox == []


def test_brevo_refusal_raises_so_the_task_retries(monkeypatch, fake_api):
    s = get_settings()
    monkeypatch.setattr(s, "environment", "production")
    monkeypatch.setattr(s, "email_provider", "brevo")
    monkeypatch.setattr(s, "brevo_api_key", SecretStr("bad"))
    monkeypatch.setattr(s, "brevo_api_base", fake_api.url)
    fake_api.respond(401, {"message": "Key not found"})
    try:
        email.deliver(email.OutgoingEmail(to="a@example.com", subject="x", text="y"))
    except RuntimeError as exc:
        assert "401" in str(exc)
    else:
        raise AssertionError("expected an error")


def test_any_host_generated_encryption_key_works(monkeypatch):
    monkeypatch.setattr(get_settings(), "encryption_key", SecretStr("random-value-from-the-host-1234567890"))
    crypto._fernet.cache_clear()
    try:
        assert crypto.decrypt(crypto.encrypt("hooks.slack.com/services/T0/B0/x")) == "hooks.slack.com/services/T0/B0/x"
    finally:
        crypto._fernet.cache_clear()


def test_database_url_accepted_as_copied_from_the_host():
    from app.core.config import Settings

    url = "postgresql://postgres.abc:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    assert Settings(database_url=url).database_url.startswith("postgresql+psycopg://postgres.abc:pw@")
    assert Settings(database_url="postgres://u:p@h/db").database_url == "postgresql+psycopg://u:p@h/db"
