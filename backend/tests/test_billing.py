"""Plan payments through Razorpay, against a real local HTTP stand-in for Razorpay's API."""

import hashlib
import hmac
import json
import uuid

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import AuditLog, Payment, Plan, Workspace
from app.services import billing, email
from tests.conftest import create_workspace, verified_user
from tests.engine_helpers import api

SECRET = "test_secret_abc123"


def sign(order_id: str, payment_id: str, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


@pytest.fixture
def rzp(monkeypatch, fake_api):
    s = get_settings()
    monkeypatch.setattr(s, "razorpay_api_base", fake_api.url)
    monkeypatch.setattr(s, "razorpay_key_id", "rzp_test_FlowPilot01")
    monkeypatch.setattr(s, "razorpay_key_secret", SecretStr(SECRET))
    return fake_api


@pytest.fixture
def ws(client):
    verified_user(client)
    return create_workspace(client, plan="starter")["id"]


def _order(client, ws_id, rzp, plan="pro", order_id="order_PRO1"):
    rzp.respond(200, {"id": order_id, "amount": 0, "currency": "INR", "status": "created"})
    res = client.post(f"{api(ws_id)}/billing/orders", json={"plan": plan})
    assert res.status_code == 201, res.text
    return res.json()


def _captured(order_id, amount, pid="pay_OK1", **extra):
    return {"id": pid, "order_id": order_id, "amount": amount, "currency": "INR", "status": "captured",
            "method": "upi", "vpa": "success@razorpay", **extra}  # fmt: skip


def _ws(ws_id) -> Workspace:
    with SessionLocal() as db:
        w = db.get(Workspace, uuid.UUID(ws_id))
        db.expunge(w)
        return w


def test_pro_payment_end_to_end(client, ws, rzp):
    out = _order(client, ws, rzp)
    # The order asked Razorpay for ₹799 + 18% GST, in paise, with our receipt number.
    sent = json.loads(rzp.requests[0]["body"])
    assert rzp.requests[0]["path"] == "/orders" and sent["amount"] == 94_282 and sent["currency"] == "INR"
    assert sent["receipt"] == out["payment"]["receipt"] and sent["notes"]["plan"] == "pro"
    assert rzp.requests[0]["headers"]["Authorization"].startswith("Basic ")
    ck = out["checkout"]
    assert ck == {**ck, "key": "rzp_test_FlowPilot01", "order_id": "order_PRO1", "amount": 94_282, "currency": "INR"}
    assert ck["prefill"]["email"] == "priya@madrasthreads.in"
    assert _ws(ws).plan == Plan.starter  # nothing changes until the money is confirmed

    rzp.respond(200, _captured("order_PRO1", 94_282))
    res = client.post(f"{api(ws)}/billing/verify", json={"razorpay_order_id": "order_PRO1",
                      "razorpay_payment_id": "pay_OK1", "razorpay_signature": sign("order_PRO1", "pay_OK1")})  # fmt: skip
    assert res.status_code == 200, res.text
    pay = res.json()["payment"]
    assert pay["status"] == "paid" and pay["method"] == "upi" and pay["test_mode"] is True
    assert rzp.requests[1]["path"] == "/payments/pay_OK1"  # confirmed with Razorpay, not just the browser
    w = _ws(ws)
    assert w.plan == Plan.pro and w.plan_paid_until is not None
    usage = client.get(f"{api(ws)}/usage").json()
    assert usage["plan"]["key"] == "pro" and usage["payments"] == {"enabled": True, "test_mode": True}
    [receipt] = [m for m in email.outbox if "Receipt" in m.subject]
    assert receipt.subject.startswith("[TEST] Receipt FP-") and "priya@madrasthreads.in" in receipt.to
    assert "₹799" in receipt.text and "₹143.82" in receipt.text and "₹942.82" in receipt.text
    assert "UPI (success@razorpay)" in receipt.text and "TEST MODE" in receipt.text
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditLog.action).where(AuditLog.workspace_id == uuid.UUID(ws))))
    assert {"billing.payment_received", "workspace.plan_changed"} <= actions
    bell = client.get("/api/v1/notifications").json()
    assert any("Payment received: Pro plan" in n["title"] for n in bell["items"])
    # Sending the same success twice changes nothing.
    again = client.post(f"{api(ws)}/billing/verify", json={"razorpay_order_id": "order_PRO1",
                        "razorpay_payment_id": "pay_OK1", "razorpay_signature": sign("order_PRO1", "pay_OK1")})  # fmt: skip
    assert again.json()["payment"]["period_end"] == pay["period_end"] and len(rzp.requests) == 2
    listed = client.get(f"{api(ws)}/billing/payments").json()
    assert [p["receipt"] for p in listed["payments"]] == [pay["receipt"]]


def test_forged_signature_or_mismatched_payment_changes_nothing(client, ws, rzp):
    _order(client, ws, rzp)
    bad = client.post(f"{api(ws)}/billing/verify", json={"razorpay_order_id": "order_PRO1",
                      "razorpay_payment_id": "pay_X", "razorpay_signature": sign("order_PRO1", "pay_X", "wrong")})  # fmt: skip
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "bad_signature"
    assert len(rzp.requests) == 1  # didn't even ask Razorpay
    # A correctly signed payment for less money (or another order) is refused too.
    rzp.respond(200, _captured("order_PRO1", 100, pid="pay_CHEAP"))
    res = client.post(f"{api(ws)}/billing/verify", json={"razorpay_order_id": "order_PRO1",
                      "razorpay_payment_id": "pay_CHEAP", "razorpay_signature": sign("order_PRO1", "pay_CHEAP")})  # fmt: skip
    assert res.json()["error"]["code"] == "payment_mismatch"
    assert _ws(ws).plan == Plan.starter


def test_authorised_payment_is_captured(client, ws, rzp):
    _order(client, ws, rzp, plan="business", order_id="order_BIZ")
    assert json.loads(rzp.requests[0]["body"])["amount"] == 2_94_882  # ₹2,499 + ₹449.82 GST
    rzp.respond(200, {**_captured("order_BIZ", 2_94_882, pid="pay_AUTH", method="card"), "status": "authorized"})
    rzp.respond(200, {**_captured("order_BIZ", 2_94_882, pid="pay_AUTH", method="card"),
                      "card": {"network": "Visa", "last4": "1111", "type": "credit"}})  # fmt: skip
    res = client.post(f"{api(ws)}/billing/verify", json={"razorpay_order_id": "order_BIZ",
                      "razorpay_payment_id": "pay_AUTH", "razorpay_signature": sign("order_BIZ", "pay_AUTH")})  # fmt: skip
    assert res.json()["payment"]["status"] == "paid"
    assert rzp.requests[2]["path"] == "/payments/pay_AUTH/capture"
    assert json.loads(rzp.requests[2]["body"]) == {"amount": 2_94_882, "currency": "INR"}
    assert _ws(ws).plan == Plan.business
    assert any("Visa card ending 1111" in m.text for m in email.outbox)


def test_check_payment_finishes_after_the_browser_closed(client, ws, rzp):
    _order(client, ws, rzp)
    rzp.respond(200, {"items": [{"id": "pay_F", "status": "failed", "error_description": "Bank declined"}]})
    res = client.post(f"{api(ws)}/billing/orders/order_PRO1/check")
    assert res.json()["payment"]["status"] == "failed" and res.json()["payment"]["failure_reason"] == "Bank declined"
    # The customer tried again in the same checkout and it went through.
    rzp.respond(200, {"items": [{"id": "pay_F", "status": "failed"}, _captured("order_PRO1", 94_282, pid="pay_2")]})
    res = client.post(f"{api(ws)}/billing/orders/order_PRO1/check")
    assert res.json()["payment"]["status"] == "paid" and res.json()["payment"]["payment_id"] == "pay_2"
    assert _ws(ws).plan == Plan.pro


def test_paying_again_extends_and_the_period_ends_back_on_starter(client, ws, rzp, frozen):
    for n in (1, 2):
        _order(client, ws, rzp, order_id=f"order_{n}")
        rzp.respond(200, _captured(f"order_{n}", 94_282, pid=f"pay_{n}"))
        client.post(f"{api(ws)}/billing/verify", json={"razorpay_order_id": f"order_{n}",
                    "razorpay_payment_id": f"pay_{n}", "razorpay_signature": sign(f"order_{n}", f"pay_{n}")})  # fmt: skip
    p1, p2 = sorted(client.get(f"{api(ws)}/billing/payments").json()["payments"], key=lambda p: p["paid_at"])
    assert p2["period_start"] == p1["period_end"]  # the second month starts when the first ends

    frozen.advance(days=57)  # 3 days before the end: one reminder
    with SessionLocal() as db:
        assert billing.expire_and_remind(db) == {"ended": 0, "reminded": 1}
        assert billing.expire_and_remind(db) == {"ended": 0, "reminded": 0}
    assert any("Pro plan ends" in m.subject for m in email.outbox)

    frozen.advance(days=4)
    with SessionLocal() as db:
        assert billing.expire_and_remind(db)["ended"] == 1
        db.commit()
    w = _ws(ws)
    assert w.plan == Plan.starter and w.plan_paid_until is None
    assert any("back on the Starter plan" in m.subject for m in email.outbox)


def test_rules_around_payments(client, ws, rzp):
    # With payments on, paid plans can't be switched to for free; going down to Starter is always allowed.
    res = client.put(f"{api(ws)}/plan", json={"plan": "pro"})
    assert res.status_code == 402 and res.json()["error"]["code"] == "payment_required"
    assert client.post(f"{api(ws)}/billing/orders", json={"plan": "starter"}).json()["error"]["code"] == "bad_plan"
    # Keys Razorpay doesn't accept: a clear message, no payment row left behind.
    rzp.respond(401, {"error": {"description": "Authentication failed"}})
    res = client.post(f"{api(ws)}/billing/orders", json={"plan": "pro"})
    assert res.status_code == 502 and res.json()["error"]["code"] == "payment_keys"
    with SessionLocal() as db:
        assert db.scalar(select(Payment).where(Payment.workspace_id == uuid.UUID(ws))) is None


def test_only_admins_and_only_when_configured(client, monkeypatch):
    verified_user(client)
    ws_id = create_workspace(client, plan="starter")["id"]
    monkeypatch.setattr(get_settings(), "razorpay_key_id", None)
    res = client.post(f"{api(ws_id)}/billing/orders", json={"plan": "pro"})
    assert res.status_code == 503 and res.json()["error"]["code"] == "payments_off"
    assert client.get(f"{api(ws_id)}/usage").json()["payments"] == {"enabled": False, "test_mode": None}
    # Without payments an admin can still switch directly (development).
    assert client.put(f"{api(ws_id)}/plan", json={"plan": "pro"}).status_code == 200
