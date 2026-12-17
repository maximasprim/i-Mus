import uuid
from datetime import datetime

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, utcnow


class Plan(Base, TimestampMixin):
    """Plans are data, editable by platform staff. Nothing about them is hardcoded in the frontend."""

    __tablename__ = "plans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(String(3), default="KES")
    price_monthly_minor: Mapped[int] = mapped_column(Integer, default=0)
    price_annual_minor: Mapped[int] = mapped_column(Integer, default=0)
    trial_days: Mapped[int] = mapped_column(Integer, default=0)
    # Numeric limits; a missing key or null means unlimited. e.g. {"max_products": 25, "max_staff": 2}
    limits: Mapped[dict] = mapped_column(JSON, default=dict)
    # Boolean capabilities. A missing key means not included. e.g. {"custom_domain": true}
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Subscription(Base, TimestampMixin):
    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint(
            "status in ('trialing','active','past_due','cancelled')", name="ck_subscriptions_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), unique=True)  # one per tenant for now
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


INVOICE_STATUSES = ("open", "pending", "review", "paid", "void")


class Invoice(Base, TimestampMixin):
    """What a tenant owes the platform for a plan. Paid by M-Pesa STK Push to the platform's own shortcode.

    open = waiting for the owner to pay; pending = a prompt is on the owner's phone; review = money may have
    moved but could not be matched, so platform staff settle it by hand; paid / void are final.
    One unfinished invoice per tenant at a time (partial unique index).
    """

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("status in (" + ",".join(f"'{s}'" for s in INVOICE_STATUSES) + ")", name="ck_invoices_status"),
        CheckConstraint("amount_minor > 0", name="ck_invoices_amount_positive"),
        CheckConstraint("cycle in ('monthly','annual')", name="ck_invoices_cycle"),
        UniqueConstraint("checkout_request_id", name="uq_invoices_checkout_request"),
        UniqueConstraint("mpesa_receipt", name="uq_invoices_receipt"),
        Index(
            "uq_invoices_one_unfinished", "tenant_id", unique=True,
            postgresql_where=text("status in ('open','pending','review')"), sqlite_where=text("status in ('open','pending','review')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    cycle: Mapped[str] = mapped_column(String(10))
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="KES")
    status: Mapped[str] = mapped_column(String(10), default="open")
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    merchant_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    checkout_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mpesa_receipt: Mapped[str | None] = mapped_column(String(32), nullable=True)
    result_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_desc: Mapped[str | None] = mapped_column(String(300), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubscriptionReminder(Base):
    """Remembers which reminder was sent for which due date, so each is sent once."""

    __tablename__ = "subscription_reminders"
    __table_args__ = (UniqueConstraint("tenant_id", "due_key", "offset_days", name="uq_subscription_reminder"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    due_key: Mapped[str] = mapped_column(String(32))  # ISO date the subscription fell due
    offset_days: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
