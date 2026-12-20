"""Plan payments (research doc §8 Subscription: plan, status, renewal date, invoices)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk
from app.models.account import JSONType, Plan, _enum


class PaymentStatus(enum.StrEnum):
    created = "created"  # order made, checkout opened; nothing paid yet
    paid = "paid"  # Razorpay confirmed the money was captured; the plan was applied
    failed = "failed"  # Razorpay says every attempt on this order failed


class Payment(UUIDPk, Timestamps, Base):
    __tablename__ = "payments"
    __table_args__ = (Index("ix_payments_workspace_created", "workspace_id", "created_at"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    plan: Mapped[Plan] = mapped_column(_enum(Plan, "plan", create_type=False))
    status: Mapped[PaymentStatus] = mapped_column(_enum(PaymentStatus, "payment_status"), default=PaymentStatus.created)
    # Money in paise: price before GST, the 18% GST, and what was charged.
    amount_paise: Mapped[int] = mapped_column(Integer)
    gst_paise: Mapped[int] = mapped_column(Integer)
    total_paise: Mapped[int] = mapped_column(Integer)
    receipt: Mapped[str] = mapped_column(String(40), unique=True)  # our receipt number, e.g. FP-202612-3F9A1C
    test_mode: Mapped[bool] = mapped_column(default=True)
    razorpay_order_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(40))
    method: Mapped[str | None] = mapped_column(String(20))  # card, upi, netbanking, wallet
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict] = mapped_column(JSONType, default=dict)  # e.g. card network / UPI VPA as Razorpay reports
