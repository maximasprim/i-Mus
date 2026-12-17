import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, utcnow


class Promotion(Base, TimestampMixin):
    __tablename__ = "promotions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_promotions_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_promotions_tenant_code"),
        CheckConstraint("kind in ('percent','fixed')", name="ck_promotions_kind"),
        CheckConstraint("value > 0", name="ck_promotions_value"),
        CheckConstraint("times_used >= 0", name="ck_promotions_used_nonneg"),
        CheckConstraint("max_uses IS NULL OR times_used <= max_uses", name="ck_promotions_max_uses"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    code: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(10))
    value: Mapped[int] = mapped_column(Integer)  # basis points for percent, minor units for fixed
    min_subtotal_minor: Mapped[int] = mapped_column(Integer, default=0)
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    per_customer_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)  # per phone number
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Maintained with conditional UPDATEs so two checkouts can never both take the last use.
    times_used: Mapped[int] = mapped_column(Integer, default=0)


class PromotionRedemption(Base):
    """One use of a code on one order. 'released' when the order is cancelled, which also frees the use."""

    __tablename__ = "promotion_redemptions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "order_id", name="uq_redemption_order"),
        ForeignKeyConstraint(["tenant_id", "promotion_id"], ["promotions.tenant_id", "promotions.id"], name="fk_redemption_promotion"),
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_redemption_order"),
        CheckConstraint("status in ('applied','released')", name="ck_redemption_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    promotion_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    phone: Mapped[str] = mapped_column(String(20), index=True)
    amount_minor: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="applied")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
