import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, utcnow


class RiskReview(Base):
    """A person's decision about a risk flag. The flag itself is recomputed from live data every time; this only
    remembers that someone looked. The subject is stored as a hash, never a phone number."""

    __tablename__ = "risk_reviews"
    __table_args__ = (
        UniqueConstraint("tenant_id", "subject_key", name="uq_risk_review_subject"),
        CheckConstraint("status in ('watching','dismissed','confirmed')", name="ck_risk_review_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    subject_key: Mapped[str] = mapped_column(String(60))
    rule: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(300), default="")
    count: Mapped[int] = mapped_column(Integer, default=0)  # how big the flag was when reviewed; a dismissed flag returns if it grows
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
