"""Paying for plans with Razorpay. Admin only; see app/services/billing.py for how a payment is trusted."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import DB, Admin
from app.core import ratelimit
from app.core.errors import AppError
from app.models import Plan
from app.services import billing

router = APIRouter(prefix="/workspaces/{workspace_id}/billing", tags=["billing"])


class OrderIn(BaseModel):
    plan: str


class VerifyIn(BaseModel):
    razorpay_order_id: str = Field(max_length=40)
    razorpay_payment_id: str = Field(max_length=40)
    razorpay_signature: str = Field(max_length=200)


@router.get("/payments")
def payments(access: Admin, db: DB) -> dict:
    return {"payments": billing.listing(db, access.workspace), **billing.status()}


@router.post("/orders", status_code=201)
def create_order(body: OrderIn, access: Admin, db: DB) -> dict:
    """Start paying for Pro or Business: returns the Razorpay order for the checkout."""
    ratelimit.hit(f"billing:order:{access.workspace.id}", limit=20, window_seconds=3600)
    try:
        plan = Plan(body.plan)
    except ValueError as exc:
        raise AppError("Unknown plan.", code="bad_plan") from exc
    out = billing.create_order(db, access.workspace, plan, access.user)
    db.commit()
    return out


@router.post("/verify")
def verify(body: VerifyIn, access: Admin, db: DB) -> dict:
    pay = billing.verify(db, access.workspace, body.razorpay_order_id, body.razorpay_payment_id,
                         body.razorpay_signature, access.user)  # fmt: skip
    db.commit()
    return {"payment": billing.payment_out(pay)}


@router.post("/orders/{order_id}/check")
def check(order_id: str, access: Admin, db: DB) -> dict:
    """Ask Razorpay what happened to an order (for when the browser closed mid-payment)."""
    ratelimit.hit(f"billing:check:{access.workspace.id}", limit=60, window_seconds=3600)
    pay = billing.refresh(db, access.workspace, order_id, access.user)
    db.commit()
    return {"payment": billing.payment_out(pay)}
