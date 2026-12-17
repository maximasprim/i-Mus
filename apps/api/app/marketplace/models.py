import uuid
from datetime import date, datetime

from sqlalchemy import JSON, CheckConstraint, Index, text, LargeBinary, Date, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, utcnow


class Vendor(Base, TimestampMixin):
    """An independent seller on a shop that runs as a marketplace. Applies, waits for the shop's approval, then lists products."""

    __tablename__ = "vendors"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_vendors_tenant_id"),
        UniqueConstraint("tenant_id", "slug", name="uq_vendors_tenant_slug"),
        CheckConstraint("status in ('applied','approved','rejected','suspended')", name="ck_vendors_status"),
        CheckConstraint("commission_bps >= 0 and commission_bps <= 5000", name="ck_vendors_commission"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(40))
    contact_email: Mapped[str] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="applied")
    commission_bps: Mapped[int] = mapped_column(Integer, default=1000)
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # the seller's own login (role "vendor"); linked by staff
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VendorPayout(Base):
    """What a shop owes one seller for a closed period, and later the reference proving it was paid. The platform does not move this money."""

    __tablename__ = "vendor_payouts"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], name="fk_vendor_payouts_vendor"),
        CheckConstraint("status in ('pending','paid','cancelled')", name="ck_vendor_payouts_status"),
        CheckConstraint("net_minor > 0", name="ck_vendor_payouts_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), default="KES")
    units: Mapped[int] = mapped_column(Integer)
    gross_minor: Mapped[int] = mapped_column(Integer)
    refund_minor: Mapped[int] = mapped_column(Integer)
    commission_bps: Mapped[int] = mapped_column(Integer)
    commission_minor: Mapped[int] = mapped_column(Integer)
    net_minor: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    reference: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    paid_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PayoutDisbursement(Base):
    """One attempt to send a payout to a seller by M-Pesa B2C. Written BEFORE Safaricom is called, so a crash never loses track of money
    that may have moved. At most one live attempt per payout (partial unique index); only a failed one allows a retry."""

    __tablename__ = "payout_disbursements"
    __table_args__ = (
        CheckConstraint("status in ('initiated','accepted','succeeded','failed','unknown','needs_review')", name="ck_disbursements_status"),
        CheckConstraint("amount_minor > 0", name="ck_disbursements_positive"),
        Index("uq_disbursements_live", "payout_id", unique=True,
              postgresql_where=text("status in ('initiated','accepted','succeeded','unknown','needs_review')"),
              sqlite_where=text("status in ('initiated','accepted','succeeded','unknown','needs_review')")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    payout_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendor_payouts.id"), index=True)
    originator_id: Mapped[str] = mapped_column(String(64), unique=True)  # OriginatorConversationID: our idempotency key with Safaricom
    conversation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    phone: Mapped[str] = mapped_column(String(12))
    amount_minor: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(14), default="initiated")
    result_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_desc: Mapped[str] = mapped_column(String(300), default="")
    receipt: Mapped[str | None] = mapped_column(String(32), nullable=True)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Dispute(Base):
    """A shopper's complaint about a paid order (optionally one product on it, which tells us the seller)."""

    __tablename__ = "disputes"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_disputes_order"),
        CheckConstraint("status in ('open','seller_replied','resolved_refund','resolved_no_action')", name="ck_disputes_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    reason: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")
    seller_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrderPart(Base):
    """One seller's share of a customer order (a "child order"): a snapshot of their lines and their fulfilment progress."""

    __tablename__ = "order_parts"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_order_parts_order"),
        ForeignKeyConstraint(["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], name="fk_order_parts_vendor"),
        UniqueConstraint("tenant_id", "order_id", "vendor_id", name="uq_order_parts_order_vendor"),
        CheckConstraint("status in ('new','accepted','rejected','packed','shipped','delivered')", name="ck_order_parts_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    lines: Mapped[list] = mapped_column(JSON)
    units: Mapped[int] = mapped_column(Integer)
    gross_minor: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="new")
    note: Mapped[str] = mapped_column(String(300), default="")
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VendorDocument(Base):
    """A verification document a seller uploaded (ID, business registration...). Private; stored in the database like photos."""

    __tablename__ = "vendor_documents"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], ondelete="CASCADE", name="fk_vendor_documents_vendor"),
        CheckConstraint("status in ('pending','accepted','rejected')", name="ck_vendor_documents_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    kind: Mapped[str] = mapped_column(String(30))
    filename: Mapped[str] = mapped_column(String(100))
    content_type: Mapped[str] = mapped_column(String(30))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    review_note: Mapped[str] = mapped_column(String(300), default="")
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
