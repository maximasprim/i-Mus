import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, utcnow


class ShopperAccount(Base, TimestampMixin):
    """A shopper's login at ONE shop. The same person at two shops is two accounts that never see each other."""

    __tablename__ = "shopper_accounts"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_shopper_accounts_tenant_id"), UniqueConstraint("tenant_id", "email", name="uq_shopper_accounts_tenant_email"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    session_version: Mapped[int] = mapped_column(Integer, default=0)  # raised by "sign out everywhere" and password changes
    reset_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShopperAddress(Base):
    __tablename__ = "shopper_addresses"
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "account_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE", name="fk_shopper_addresses_account"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    label: Mapped[str] = mapped_column(String(40), default="")
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    county: Mapped[str] = mapped_column(String(60))
    town: Mapped[str] = mapped_column(String(60), default="")
    address_line: Mapped[str] = mapped_column(String(200))
    instructions: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WishlistItem(Base):
    __tablename__ = "wishlist_items"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "account_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE", name="fk_wishlist_account"),
        ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], ondelete="CASCADE", name="fk_wishlist_product"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
