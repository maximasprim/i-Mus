import uuid
from datetime import datetime

from sqlalchemy import (
    JSON, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, utcnow
from app.orders.state import STATES

_STATUS_CHECK = "status in (" + ",".join(f"'{s}'" for s in STATES) + ")"


class OrderCounter(Base):
    """Per-tenant order number sequence (numbers are friendly and tenant-scoped, not global)."""

    __tablename__ = "order_counters"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, default=0)


class Order(Base, TimestampMixin):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id"),
        UniqueConstraint("tenant_id", "number", name="uq_orders_tenant_number"),
        ForeignKeyConstraint(["tenant_id", "customer_id"], ["customers.tenant_id", "customers.id"], name="fk_orders_customer"),
        CheckConstraint(_STATUS_CHECK, name="ck_orders_status"),
        CheckConstraint("discount_minor >= 0 AND discount_minor <= subtotal_minor", name="ck_orders_discount_range"),
        CheckConstraint("subtotal_minor >= 0 AND tax_minor >= 0 AND delivery_fee_minor >= 0 AND total_minor >= 0", name="ck_orders_money_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="pending_payment", index=True)
    currency: Mapped[str] = mapped_column(String(3))
    subtotal_minor: Mapped[int] = mapped_column(Integer)
    tax_minor: Mapped[int] = mapped_column(Integer)
    delivery_fee_minor: Mapped[int] = mapped_column(Integer)
    total_minor: Mapped[int] = mapped_column(Integer)
    discount_minor: Mapped[int] = mapped_column(Integer, default=0)  # already taken off the subtotal; total = subtotal - discount + tax + delivery
    promotion_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    shopper_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)  # the shopper account that placed it, when signed in
    customer_name: Mapped[str] = mapped_column(String(120))
    customer_phone: Mapped[str] = mapped_column(String(20), index=True)
    customer_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    delivery: Mapped[dict] = mapped_column(JSON)
    # Only the hash is stored; the shopper keeps the token and uses it to look the order up.
    tracking_token_hash: Mapped[str] = mapped_column(String(64))
    recovery_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # when the 'still waiting for payment' email was queued


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_order_items_tenant_id"),
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_order_items_order"),
        ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], name="fk_order_items_product"),
        ForeignKeyConstraint(["tenant_id", "product_id", "variant_id"], ["product_variants.tenant_id", "product_variants.product_id", "product_variants.id"], name="fk_order_items_variant"),
        CheckConstraint("quantity > 0", name="ck_order_items_qty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    variant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    variant_label: Mapped[str | None] = mapped_column(String(200), nullable=True)  # snapshot, e.g. "M / Red"
    # Snapshots: later edits to the product never change what the customer ordered.
    product_name: Mapped[str] = mapped_column(String(200))
    sku: Mapped[str | None] = mapped_column(String(80), nullable=True)
    unit_price_minor: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    line_total_minor: Mapped[int] = mapped_column(Integer)


class OrderEvent(Base):
    """Append-only status history."""

    __tablename__ = "order_events"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_order_events_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # NULL = system or shopper
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StockReservation(Base):
    """Which warehouse stock was set aside for which order line, so release and sale are exact."""

    __tablename__ = "stock_reservations"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "order_item_id"], ["order_items.tenant_id", "order_items.id"], name="fk_reservation_item"),
        ForeignKeyConstraint(["tenant_id", "warehouse_id"], ["warehouses.tenant_id", "warehouses.id"], name="fk_reservation_warehouse"),
        ForeignKeyConstraint(["tenant_id", "product_id", "variant_id"], ["product_variants.tenant_id", "product_variants.product_id", "product_variants.id"], name="fk_reservation_variant"),
        CheckConstraint("quantity > 0", name="ck_reservation_qty"),
        CheckConstraint("status in ('reserved','released','consumed')", name="ck_reservation_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_item_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    variant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="reserved")
