import uuid

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class ShippingZone(Base, TimestampMixin):
    """A group of counties with one delivery price. At most one active zone serves a county (checked by the API)."""

    __tablename__ = "shipping_zones"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_shipping_zones_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_shipping_zones_tenant_name"),
        CheckConstraint("fee_minor >= 0", name="ck_shipping_fee_nonneg"),
        CheckConstraint("free_over_minor IS NULL OR free_over_minor > 0", name="ck_shipping_free_over"),
        CheckConstraint("min_days >= 0 AND max_days >= min_days", name="ck_shipping_days"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    counties: Mapped[list] = mapped_column(JSON)
    fee_minor: Mapped[int] = mapped_column(Integer)
    free_over_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_days: Mapped[int] = mapped_column(Integer, default=1)
    max_days: Mapped[int] = mapped_column(Integer, default=3)
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
