import uuid
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.promotions import rules
from app.promotions.models import Promotion, PromotionRedemption


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=utcnow().tzinfo) if d is not None and d.tzinfo is None else d  # SQLite returns naive datetimes


def as_rule_dict(p: Promotion) -> dict:
    return {
        "is_active": p.is_active, "starts_at": _aware(p.starts_at), "ends_at": _aware(p.ends_at), "min_subtotal_minor": p.min_subtotal_minor,
        "max_uses": p.max_uses, "per_customer_limit": p.per_customer_limit, "kind": p.kind, "value": p.value,
    }


def apply_to_order(db: Session, tenant_id: uuid.UUID, *, raw_code: str, subtotal_minor: int, phone: str) -> tuple[Promotion, int]:
    """Validates a shopper's code and returns (promotion, discount). Raises 422 with a shopper-safe message.
    The use is taken later by `redeem`, once the order row exists."""
    code = rules.normalize_code(raw_code)
    promo = db.scalar(select(Promotion).where(Promotion.tenant_id == tenant_id, Promotion.code == code)) if code else None
    if promo is None:  # same answer as "inactive" so codes cannot be probed by their message
        raise HTTPException(status_code=422, detail={"code": "bad_promo", "message": "This code is not valid."})
    mine = db.scalar(
        select(func.count()).select_from(PromotionRedemption).where(
            PromotionRedemption.tenant_id == tenant_id, PromotionRedemption.promotion_id == promo.id,
            PromotionRedemption.phone == phone, PromotionRedemption.status == "applied",
        )
    ) or 0
    problem = rules.refusal(as_rule_dict(promo), subtotal_minor=subtotal_minor, now=utcnow(), times_used=promo.times_used, used_by_this_phone=mine)
    if problem:
        raise HTTPException(status_code=422, detail={"code": "bad_promo", "message": problem})
    return promo, rules.discount_for(promo.kind, promo.value, subtotal_minor)


def redeem(db: Session, promo: Promotion, *, order_id: uuid.UUID, phone: str, amount_minor: int) -> None:
    """Takes one use atomically; fails if someone else took the last one a moment ago."""
    res = db.execute(
        update(Promotion)
        .where(Promotion.id == promo.id, (Promotion.max_uses.is_(None)) | (Promotion.times_used < Promotion.max_uses))
        .values(times_used=Promotion.times_used + 1)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        raise HTTPException(status_code=422, detail={"code": "bad_promo", "message": "This code has been fully used."})
    db.add(PromotionRedemption(tenant_id=promo.tenant_id, promotion_id=promo.id, order_id=order_id, phone=phone, amount_minor=amount_minor))


def release_for_order(db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID) -> None:
    """A cancelled or expired order gives its use back."""
    red = db.scalar(select(PromotionRedemption).where(
        PromotionRedemption.tenant_id == tenant_id, PromotionRedemption.order_id == order_id, PromotionRedemption.status == "applied"))
    if red is None:
        return
    red.status = "released"
    db.execute(
        update(Promotion).where(Promotion.id == red.promotion_id, Promotion.times_used > 0)
        .values(times_used=Promotion.times_used - 1).execution_options(synchronize_session=False)
    )
