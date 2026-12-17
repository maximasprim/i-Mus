import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, utcnow


class ProductReview(Base):
    """A shopper's review. Only someone with a paid order for the product can write one, and a shop's own staff decide what shows."""

    __tablename__ = "product_reviews"
    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", "shopper_id", name="uq_product_reviews_one_per_shopper"),
        CheckConstraint("rating between 1 and 5", name="ck_product_reviews_rating"),
        CheckConstraint("status in ('pending','published','rejected')", name="ck_product_reviews_status"),
        ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], ondelete="CASCADE", name="fk_product_reviews_product"),
        ForeignKeyConstraint(["tenant_id", "shopper_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE", name="fk_product_reviews_shopper"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    shopper_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # the order that made this a verified purchase
    rating: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(100), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(String(60), default="Customer")  # "Jane W." taken when written
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    seller_reply: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    moderated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    moderated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
