import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint, DDL, DateTime, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint, Uuid, event, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, utcnow

STATUSES = ("pending", "succeeded", "failed", "needs_review")


class PaymentAttempt(Base, TimestampMixin):
    """One STK Push request for one order. An order can have many attempts over its life (a shopper may
    cancel the prompt and retry) but only one may be pending at a time.

    needs_review: money may have moved but we could not confirm it matches the order (amount differs, or a
    receipt number was seen before). It is never auto-resolved; a person looks at it.
    """

    __tablename__ = "payment_attempts"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_payment_order"),
        UniqueConstraint("tenant_id", "id", name="uq_payment_attempts_tenant_id"),
        UniqueConstraint("checkout_request_id", name="uq_payment_checkout_request"),
        UniqueConstraint("mpesa_receipt", name="uq_payment_receipt"),
        CheckConstraint("status in (" + ",".join(f"'{s}'" for s in STATUSES) + ")", name="ck_payment_status"),
        CheckConstraint("amount_minor > 0", name="ck_payment_amount_positive"),
        Index("uq_payment_one_pending", "order_id", unique=True, postgresql_where=text("status = 'pending'"), sqlite_where=text("status = 'pending'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    provider: Mapped[str] = mapped_column(String(20), default="mpesa")
    phone: Mapped[str] = mapped_column(String(20))
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    merchant_request_id: Mapped[str | None] = mapped_column(String(64))
    checkout_request_id: Mapped[str | None] = mapped_column(String(64))
    mpesa_receipt: Mapped[str | None] = mapped_column(String(32))
    result_code: Mapped[int | None] = mapped_column(Integer)
    result_desc: Mapped[str | None] = mapped_column(String(300))


class Refund(Base):
    """A refund a person has already sent from the shop's M-Pesa and is now recording. The platform does not
    move the money itself (no payout API yet); `mpesa_reference` is the transaction code of that payout."""

    __tablename__ = "refunds"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_refund_order"),
        UniqueConstraint("tenant_id", "id", name="uq_refunds_tenant_id"),
        UniqueConstraint("tenant_id", "mpesa_reference", name="uq_refund_reference"),
        CheckConstraint("amount_minor > 0", name="ck_refund_amount_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    mpesa_reference: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LedgerEntry(Base):
    """Append-only record of money in (sale, positive) and out (refund, negative). A database trigger rejects
    UPDATE and DELETE; a correction is a new entry, never an edit."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_ledger_order"),
        UniqueConstraint("tenant_id", "kind", "reference", name="uq_ledger_kind_reference"),
        CheckConstraint("kind in ('sale','refund')", name="ck_ledger_kind"),
        CheckConstraint("(kind = 'sale' AND amount_minor > 0) OR (kind = 'refund' AND amount_minor < 0)", name="ck_ledger_sign"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    kind: Mapped[str] = mapped_column(String(10))
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    reference: Mapped[str] = mapped_column(String(64))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


APPEND_ONLY_SQLITE = [
    "CREATE TRIGGER ledger_no_update BEFORE UPDATE ON ledger_entries BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END",
    "CREATE TRIGGER ledger_no_delete BEFORE DELETE ON ledger_entries BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END",
]
for _stmt in APPEND_ONLY_SQLITE:  # tests build tables from the models, so they get the same guard Postgres gets from migration 0006
    event.listen(LedgerEntry.__table__, "after_create", DDL(_stmt).execute_if(dialect="sqlite"))
