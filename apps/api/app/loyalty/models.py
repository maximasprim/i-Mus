import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKeyConstraint, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, utcnow

def _shopper() -> ForeignKeyConstraint:
    # A constraint object can belong to only one table, so each model needs its own.
    return ForeignKeyConstraint(["tenant_id", "shopper_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE")


class LoyaltyEntry(Base):
    """One change to a shopper's points. The balance is the sum of the points column. `ref` makes every change happen at most once
    (for example 'earn:<order id>'), so a retried payment or refund can never pay out twice."""

    __tablename__ = "loyalty_entries"
    __table_args__ = (_shopper(), UniqueConstraint("tenant_id", "ref", name="uq_loyalty_entries_ref"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    shopper_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    kind: Mapped[str] = mapped_column(String(10))  # earn, redeem, refund, referral, adjust
    points: Mapped[int] = mapped_column(Integer)
    ref: Mapped[str] = mapped_column(String(100))
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LoyaltyRedemption(Base):
    """Points turned into a one-time discount code (a normal promotion code, so checkout needs no special case)."""

    __tablename__ = "loyalty_redemptions"
    __table_args__ = (_shopper(),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    shopper_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    promotion_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    code: Mapped[str] = mapped_column(String(30))
    points: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReferralCode(Base):
    __tablename__ = "referral_codes"
    __table_args__ = (_shopper(), UniqueConstraint("tenant_id", "shopper_id", name="uq_referral_codes_shopper"), UniqueConstraint("tenant_id", "code", name="uq_referral_codes_code"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    shopper_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    code: Mapped[str] = mapped_column(String(20))


class Referral(Base):
    """A new account that signed up with someone's code. Rewarded once, when the new account pays for its first order."""

    __tablename__ = "referrals"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "referrer_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "referred_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE"),
        UniqueConstraint("tenant_id", "referred_id", name="uq_referrals_referred"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    referrer_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    referred_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending, rewarded, capped
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    rewarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
