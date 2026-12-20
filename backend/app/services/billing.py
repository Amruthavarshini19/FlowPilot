"""Paying for a plan with Razorpay (research doc §8 Subscription; India-first: INR, paise, 18% GST).

How a payment works:
  1. An admin picks Pro or Business. We save a Payment ("created") and ask Razorpay for an order of the plan
     price + GST, in paise. The browser opens Razorpay's own checkout with that order; card, UPI and bank
     details never touch FlowPilot.
  2. Checkout hands the browser three values: order id, payment id and a signature. The browser sends them to us.
     We trust none of it until (a) the signature matches HMAC-SHA256(order_id|payment_id, key secret) and
     (b) Razorpay's API, asked directly by our server, says that payment belongs to this order, is for the full
     amount in INR, and is captured. An authorised-but-uncaptured payment is captured here.
  3. Only then the plan switches, the paid period (30 days) starts or extends, and a receipt is emailed.
If the browser closes after paying, "Check payment" asks Razorpay for the order's payments and finishes the job.
Each payment covers one period; automatic renewals need Razorpay webhooks, which need a public address
(after deployment). When a paid period ends, the hourly billing task moves the workspace back to Starter.
"""

import hashlib
import hmac
import logging
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.core.redis import get_redis
from app.engine import clock
from app.models import Payment, PaymentStatus, Plan, User, Workspace

log = logging.getLogger(__name__)

PERIOD = timedelta(days=30)
REMIND_BEFORE = timedelta(days=3)


class PaymentError(AppError):
    status_code = 502
    code = "payment_provider"


def configured() -> bool:
    s = get_settings()
    return bool(s.razorpay_key_id and s.razorpay_key_secret)


def test_mode() -> bool:
    return (get_settings().razorpay_key_id or "").startswith("rzp_test_")


def status() -> dict:
    return {"enabled": configured(), "test_mode": test_mode() if configured() else None}


def _secret() -> bytes:
    return get_settings().razorpay_key_secret.get_secret_value().encode()


def _call(method: str, path: str, body: dict | None = None) -> dict:
    s = get_settings()
    try:
        with httpx.Client(base_url=s.razorpay_api_base.rstrip("/"), timeout=20,
                          auth=(s.razorpay_key_id, s.razorpay_key_secret.get_secret_value())) as c:  # fmt: skip
            res = c.request(method, path, json=body)
    except httpx.HTTPError as exc:
        log.warning("Razorpay %s %s failed: %s", method, path, exc)
        raise PaymentError("Couldn't reach Razorpay. Nothing was charged; please try again.") from exc
    if res.status_code == 401:
        raise PaymentError("Razorpay rejected FlowPilot's API keys. Check RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.",
                           code="payment_keys")  # fmt: skip
    if res.status_code >= 400:
        try:
            desc = res.json().get("error", {}).get("description")
        except ValueError:
            desc = None
        log.warning("Razorpay %s %s -> %s %s", method, path, res.status_code, desc)
        raise PaymentError(f"Razorpay said: {desc or f'error {res.status_code}'}")
    return res.json()


def _receipt() -> str:
    return f"FP-{clock.now():%Y%m}-{uuid.uuid4().hex[:6].upper()}"


def payment_out(p: Payment) -> dict:
    return {"id": str(p.id), "receipt": p.receipt, "plan": p.plan.value, "status": p.status.value,
            "amount_paise": p.amount_paise, "gst_paise": p.gst_paise, "total_paise": p.total_paise,
            "test_mode": p.test_mode, "order_id": p.razorpay_order_id, "payment_id": p.razorpay_payment_id,
            "method": p.method, "failure_reason": p.failure_reason, "created_at": p.created_at,
            "paid_at": p.paid_at, "period_start": p.period_start, "period_end": p.period_end}  # fmt: skip


def listing(db: Session, ws: Workspace, limit: int = 50) -> list[dict]:
    rows = db.scalars(select(Payment).where(Payment.workspace_id == ws.id)
                      .order_by(Payment.created_at.desc()).limit(limit))  # fmt: skip
    return [payment_out(p) for p in rows]


def create_order(db: Session, ws: Workspace, plan: Plan, user: User) -> dict:
    """Make a Razorpay order for one period of a paid plan; returns what the checkout needs."""
    from app.services import plans

    if not configured():
        raise AppError("Payments aren't set up on this server yet.", code="payments_off", status_code=503)
    if plan == Plan.starter:
        raise AppError("Starter is free; switch to it directly.", code="bad_plan")
    p = plans.PLANS[plan]
    if plans.seats_used(db, ws) > p.seats:
        raise AppError(f"{p.label} allows {p.seats} seats and this workspace uses {plans.seats_used(db, ws)}. "
                       "Remove members or invitations first.", code="too_many_seats")  # fmt: skip
    info = plans.plan_info(p)
    pay = Payment(workspace_id=ws.id, created_by_id=user.id, plan=plan, amount_paise=info["price_paise"],
                  gst_paise=info["gst_paise"], total_paise=info["total_paise"], receipt=_receipt(),
                  test_mode=test_mode())  # fmt: skip
    db.add(pay)
    db.flush()
    order = _call("POST", "/orders", {"amount": pay.total_paise, "currency": "INR", "receipt": pay.receipt,
                                      "notes": {"workspace_id": str(ws.id), "plan": plan.value,
                                                "flowpilot_payment": str(pay.id)}})  # fmt: skip
    pay.razorpay_order_id = order["id"]
    return {"payment": payment_out(pay), "checkout": {
        "key": get_settings().razorpay_key_id, "order_id": order["id"], "amount": pay.total_paise,
        "currency": "INR", "name": "FlowPilot", "description": f"{p.label} plan, 30 days ({pay.receipt})",
        "prefill": {"name": user.name, "email": user.email}, "notes": {"workspace": ws.name}}}  # fmt: skip


def _locked(db: Session, ws: Workspace, order_id: str) -> Payment:
    pay = db.scalar(select(Payment).where(Payment.workspace_id == ws.id, Payment.razorpay_order_id == order_id)
                    .with_for_update())  # fmt: skip
    if pay is None:
        raise NotFound("Payment not found.")
    return pay


def verify(db: Session, ws: Workspace, order_id: str, payment_id: str, signature: str, user: User) -> Payment:
    """The browser's report after checkout. Checked with the signature, then confirmed with Razorpay itself."""
    pay = _locked(db, ws, order_id)
    if pay.status == PaymentStatus.paid:
        return pay
    expected = hmac.new(_secret(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        log.warning("Bad Razorpay signature for order %s", order_id)
        raise AppError("This payment couldn't be verified, so the plan wasn't changed. If money left your account, "
                       "use Check payment or contact support.", code="bad_signature")  # fmt: skip
    data = _call("GET", f"/payments/{payment_id}")
    _settle(db, ws, pay, data, user)
    return pay


def refresh(db: Session, ws: Workspace, order_id: str, user: User) -> Payment:
    """Ask Razorpay what happened to an order (browser closed after paying, or a failed attempt)."""
    pay = _locked(db, ws, order_id)
    if pay.status == PaymentStatus.paid:
        return pay
    items = _call("GET", f"/orders/{order_id}/payments").get("items", [])
    done = next((i for i in items if i.get("status") in ("captured", "authorized")), None)
    if done:
        _settle(db, ws, pay, done, user)
    elif items and all(i.get("status") == "failed" for i in items):
        pay.status = PaymentStatus.failed
        pay.failure_reason = (items[0].get("error_description") or "The payment failed.")[:300]
    return pay


def _settle(db: Session, ws: Workspace, pay: Payment, data: dict, user: User) -> None:
    if data.get("order_id") != pay.razorpay_order_id or data.get("amount") != pay.total_paise \
            or data.get("currency") != "INR":  # fmt: skip
        log.error("Razorpay payment %s doesn't match order %s", data.get("id"), pay.razorpay_order_id)
        raise AppError("This payment doesn't match the order, so the plan wasn't changed.", code="payment_mismatch")
    state = data.get("status")
    if state == "authorized":  # money is held, not yet taken: take it now
        data = _call("POST", f"/payments/{data['id']}/capture", {"amount": pay.total_paise, "currency": "INR"})
        state = data.get("status")
    if state == "failed":
        pay.status = PaymentStatus.failed
        pay.failure_reason = (data.get("error_description") or "The payment failed.")[:300]
        return
    if state != "captured":
        raise AppError("Razorpay hasn't confirmed this payment yet. Try Check payment in a minute.",
                       code="payment_pending", status_code=409)  # fmt: skip
    _mark_paid(db, ws, pay, data, user)


def _mark_paid(db: Session, ws: Workspace, pay: Payment, data: dict, user: User) -> None:
    from app.models import Role
    from app.services import audit, notifications, plans

    now = clock.now()
    # Paying again for the plan you're on adds a period after the current one; anything else starts today.
    extend = ws.plan == pay.plan and ws.plan_paid_until and ws.plan_paid_until > now
    start = ws.plan_paid_until if extend else now
    pay.status = PaymentStatus.paid
    pay.razorpay_payment_id = data["id"]
    pay.method = (data.get("method") or "")[:20] or None
    pay.paid_at = now
    pay.period_start, pay.period_end = start, start + PERIOD
    pay.failure_reason = None
    pay.details = {k: data[k] for k in ("vpa", "bank", "wallet", "card_id", "email", "contact") if data.get(k)}
    if data.get("card"):
        pay.details["card"] = {k: data["card"].get(k) for k in ("network", "last4", "type") if data["card"].get(k)}
    old = ws.plan
    ws.plan = pay.plan
    ws.plan_paid_until = pay.period_end
    label = plans.PLANS[pay.plan].label
    audit.record(db, "billing.payment_received", actor_id=user.id, workspace_id=ws.id, object_type="payment",
                 object_id=pay.id, summary={"receipt": pay.receipt, "plan": pay.plan.value,
                                            "total_paise": pay.total_paise, "test_mode": pay.test_mode,
                                            "razorpay_payment_id": pay.razorpay_payment_id})  # fmt: skip
    if old != pay.plan:
        audit.record(db, "workspace.plan_changed", actor_id=user.id, workspace_id=ws.id, object_type="workspace",
                     object_id=ws.id, summary={"from": old.value, "to": pay.plan.value, "receipt": pay.receipt})  # fmt: skip
    notifications.notify(db, notifications.member_ids(db, ws.id, roles=(Role.admin,)), workspace_id=ws.id,
                         kind="billing", title=f"Payment received: {label} plan",
                         body=f"{_inr(pay.total_paise)} paid. {label} is active until {_date(pay.period_end, ws)}.",
                         link="/billing", group_key=f"billing:{pay.id}")  # fmt: skip
    db.flush()
    _queue_receipt(db, ws, pay, user)


def _inr(paise: int) -> str:
    from app.engine.templating import inr_paise

    return inr_paise(paise)


def _date(dt, ws: Workspace) -> str:
    from zoneinfo import ZoneInfo

    return dt.astimezone(ZoneInfo(ws.timezone or "Asia/Kolkata")).strftime("%d %b %Y")


def _queue_receipt(db: Session, ws: Workspace, pay: Payment, user: User) -> None:
    """Email the receipt to whoever paid and to the other admins, after the transaction commits."""
    from sqlalchemy import event

    from app.engine.executor import admin_emails
    from app.services import email, plans

    label = plans.PLANS[pay.plan].label
    to = sorted({user.email, *admin_emails(db, ws.id)})
    how = {"card": "Card", "upi": "UPI", "netbanking": "Net banking", "wallet": "Wallet"}.get(pay.method or "", "")
    if pay.details.get("card"):
        how = f"{pay.details['card'].get('network', 'Card')} card ending {pay.details['card'].get('last4', '')}".strip()
    elif pay.details.get("vpa"):
        how = f"UPI ({pay.details['vpa']})"
    lines = [
        f"Thanks! {ws.name} is now on the {label} plan until {_date(pay.period_end, ws)}.",
        f"Receipt {pay.receipt}\n{label} plan, 30 days: {_inr(pay.amount_paise)}\nGST 18%: {_inr(pay.gst_paise)}\n"
        f"Total paid: {_inr(pay.total_paise)}"
        + (f"\nPaid with: {how}" if how else "")
        + f"\nRazorpay payment ID: {pay.razorpay_payment_id}",
    ]
    if pay.test_mode:
        lines.append("This was a Razorpay TEST MODE payment: no real money moved.")
    subject = f"{'[TEST] ' if pay.test_mode else ''}Receipt {pay.receipt}: FlowPilot {label} plan"
    link = f"{get_settings().frontend_url.rstrip('/')}/billing"
    msg = email.button_email(", ".join(to), subject, lines, "See billing", link)
    event.listen(db, "after_commit", lambda _s: email.queue(msg), once=True)


# ---- End of paid periods (Celery beat, hourly) -----------------------------------------------


def expire_and_remind(db: Session) -> dict:
    """Move workspaces whose paid period ended back to Starter, and remind admins 3 days before."""
    from app.engine.executor import admin_emails
    from app.models import Role
    from app.services import audit, email, notifications, plans

    now = clock.now()
    link = f"{get_settings().frontend_url.rstrip('/')}/billing"
    ended = list(db.scalars(select(Workspace).where(Workspace.plan != Plan.starter,
                                                    Workspace.plan_paid_until.is_not(None),
                                                    Workspace.plan_paid_until <= now)))  # fmt: skip
    for ws in ended:
        old = plans.PLANS[ws.plan].label
        audit.record(db, "workspace.plan_changed", actor_id=None, workspace_id=ws.id, object_type="workspace",
                     object_id=ws.id, summary={"from": ws.plan.value, "to": "starter", "reason": "paid_period_ended"})  # fmt: skip
        ws.plan = Plan.starter
        ws.plan_paid_until = None
        notifications.notify(db, notifications.member_ids(db, ws.id, roles=(Role.admin,)), workspace_id=ws.id,
                             kind="billing", title=f"{old} plan ended: back on Starter",
                             body="Pay again on Usage & plan to switch back.", link="/billing")  # fmt: skip
        to = admin_emails(db, ws.id)
        db.commit()
        if to:
            email.queue(email.button_email(", ".join(to), f"{ws.name} is back on the Starter plan", [
                f"The paid {old} period for {ws.name} has ended, so the workspace is on Starter again: "
                "100 runs a month, 3 active workflows and 2 seats.",
                "Workflows and data are kept; run history older than 7 days will be removed within a few hours. "
                "Pay for a plan to get its limits back."],
                "Choose a plan", link))  # fmt: skip
    soon = list(db.scalars(select(Workspace).where(Workspace.plan != Plan.starter,
                                                   Workspace.plan_paid_until > now,
                                                   Workspace.plan_paid_until <= now + REMIND_BEFORE)))  # fmt: skip
    reminded = 0
    for ws in soon:
        key = f"fp:billing:remind:{ws.id}:{ws.plan_paid_until:%Y%m%d%H%M}"
        if not get_redis().set(key, "1", nx=True, ex=int(REMIND_BEFORE.total_seconds()) + 86400):
            continue
        label = plans.PLANS[ws.plan].label
        to = admin_emails(db, ws.id)
        if to:
            email.queue(email.button_email(", ".join(to), f"{ws.name}: {label} plan ends {_date(ws.plan_paid_until, ws)}", [
                f"The paid {label} period for {ws.name} ends on {_date(ws.plan_paid_until, ws)}. After that the "
                "workspace moves to Starter (100 runs a month, 3 active workflows).",
                "Pay for another month now and it will start when the current one ends."],
                f"Pay for {label}", link))  # fmt: skip
            reminded += 1
    return {"ended": len(ended), "reminded": reminded}
