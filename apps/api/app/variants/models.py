import uuid

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKeyConstraint, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class ProductVariant(Base, TimestampMixin):
    """One buyable combination of a product's options. Price is optional (falls back to the product price);
    stock lives in inventory_balances keyed by variant_id."""

    __tablename__ = "product_variants"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_variants_tenant_id"),
        UniqueConstraint("tenant_id", "product_id", "id", name="uq_variants_tenant_product_id"),
        UniqueConstraint("tenant_id", "combo_key", "product_id", name="uq_variants_combo"),
        ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], name="fk_variants_product"),
        CheckConstraint("price_minor IS NULL OR price_minor >= 0", name="ck_variants_price_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    options: Mapped[dict] = mapped_column(JSON)
    combo_key: Mapped[str] = mapped_column(String(300))
    sku: Mapped[str | None] = mapped_column(String(80), nullable=True)
    price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
