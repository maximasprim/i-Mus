import uuid
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.loyalty import rules
from app.loyalty.models import LoyaltyEntry, LoyaltyRedemption, Referral, ReferralCode
from app.notifications import links
from app.orders.models import Order
from app.promotions.models import Promotion
from app.shoppers.models import ShopperAccount
from app.tenancy.models import Tenant


def config(tenant: Tenant) -> dict:
    return rules.parse(tenant.settings)


def balance(db: Session, tenant_id: uuid.UUID, shopper_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(LoyaltyEntry.points), 0)).where(LoyaltyEntry.tenant_id == tenant_id, LoyaltyEntry.shopper_id == shopper_id)) or 0)


def post(db: Session, tenant_id: uuid.UUID, shopper_id: uuid.UUID, kind: str, points: int, ref: str, order_id: uuid.UUID | None = None, note: str = "") -> bool:
    """Adds one change to the points record, once. Returns False if that `ref` was already recorded."""
    if points == 0 or db.scalar(select(LoyaltyEntry.id).where(LoyaltyEntry.tenant_id == tenant_id, LoyaltyEntry.ref == ref)) is not None:
        return False
    db.add(LoyaltyEntry(tenant_id=tenant_id, shopper_id=shopper_id, kind=kind, points=points, ref=ref, order_id=order_id, note=note[:200]))
    db.flush()
    return True


def on_paid(db: Session, order: Order) -> None:
    """Called when an order becomes paid. Gives points to the signed-in shopper who placed it, and settles a referral on their first paid order."""
    if order.shopper_id is None:
        return
    tenant = db.get(Tenant, order.tenant_id)
    cfg = config(tenant) if tenant else rules.DEFAULTS
    if not cfg["enabled"]:
        return
    pts = rules.earn_points(order.subtotal_minor - order.discount_minor, cfg["earn_pct"])
    post(db, order.tenant_id, order.shopper_id, "earn", pts, f"earn:{order.id}", order.id, f"Order #{order.number}")
    if cfg["referrals_enabled"]:
        settle_referral(db, order, cfg)


def settle_referral(db: Session, order: Order, cfg: dict) -> None:
    ref = db.scalar(select(Referral).where(Referral.tenant_id == order.tenant_id, Referral.referred_id == order.shopper_id, Referral.status == "pending").with_for_update())
    if ref is None:
        return
    since = utcnow() - timedelta(days=30)
    recent = int(db.scalar(select(func.count()).select_from(LoyaltyEntry).where(LoyaltyEntry.tenant_id == order.tenant_id, LoyaltyEntry.shopper_id == ref.referrer_id, LoyaltyEntry.kind == "referral", LoyaltyEntry.created_at >= since)) or 0)
    if not rules.under_cap(recent, cfg["referrer_monthly_cap"]):
        ref.status = "capped"  # the referrer has reached this month's limit; the new shopper still gets their welcome points
    else:
        post(db, order.tenant_id, ref.referrer_id, "referral", cfg["referrer_points"], f"referral:{ref.id}:referrer", order.id, "A friend you referred placed their first order")
        ref.status = "rewarded"
    post(db, order.tenant_id, ref.referred_id, "referral", cfg["referred_points"], f"referral:{ref.id}:referred", order.id, "Welcome points for joining with a friend's code")
    ref.order_id, ref.rewarded_at = order.id, utcnow()


def on_refund(db: Session, order: Order, amount_minor: int, reference: str) -> None:
    """Takes back the same share of an order's points as was refunded. Does nothing if the order earned none."""
    if order.shopper_id is None:
        return
    earned = db.scalar(select(LoyaltyEntry.points).where(LoyaltyEntry.tenant_id == order.tenant_id, LoyaltyEntry.ref == f"earn:{order.id}"))
    if not earned:
        return
    back = rules.claw_back(int(earned), order.total_minor, amount_minor)
    post(db, order.tenant_id, order.shopper_id, "refund", -back, f"refund:{order.id}:{reference}", order.id, f"Refund on order #{order.number}")


def redeem(db: Session, tenant: Tenant, shopper: ShopperAccount, points: object) -> dict:
    cfg = config(tenant)
    if not cfg["enabled"]:
        raise HTTPException(status_code=404, detail="This shop does not have a rewards programme.")
    db.scalar(select(ShopperAccount.id).where(ShopperAccount.id == shopper.id).with_for_update())  # one redemption at a time per shopper
    problem = rules.redeem_problem(points, balance(db, tenant.id, shopper.id), cfg["min_redeem_points"])
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    assert isinstance(points, int)
    now = utcnow()
    code = rules.code("LP")
    promo = Promotion(tenant_id=tenant.id, code=code, kind="fixed", value=points * rules.POINT_VALUE_MINOR, min_subtotal_minor=0, max_uses=1, per_customer_limit=1, ends_at=now + timedelta(days=rules.CODE_VALID_DAYS), is_active=True)
    db.add(promo)
    db.flush()
    red = LoyaltyRedemption(tenant_id=tenant.id, shopper_id=shopper.id, promotion_id=promo.id, code=code, points=points)
    db.add(red)
    db.flush()
    post(db, tenant.id, shopper.id, "redeem", -points, f"redeem:{red.id}", None, f"Code {code}")
    return {"code": code, "points": points, "value_minor": promo.value, "valid_days": rules.CODE_VALID_DAYS}


def referral_code(db: Session, tenant_id: uuid.UUID, shopper_id: uuid.UUID) -> str:
    row = db.scalar(select(ReferralCode).where(ReferralCode.tenant_id == tenant_id, ReferralCode.shopper_id == shopper_id))
    if row:
        return row.code
    for _ in range(5):
        row = ReferralCode(tenant_id=tenant_id, shopper_id=shopper_id, code=rules.code("R"))
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return row.code
        except IntegrityError:
            continue
    raise HTTPException(status_code=503, detail="Could not make a referral code. Please try again.")


def attach_referral(db: Session, tenant: Tenant, newcomer: ShopperAccount, raw_code: str | None) -> None:
    """At sign-up: remembers who invited this account. Silent if the code is blank, unknown, the shop has referrals off, or it looks like a self-referral."""
    if not raw_code or not raw_code.strip():
        return
    cfg = config(tenant)
    if not (cfg["enabled"] and cfg["referrals_enabled"]):
        return
    row = db.scalar(select(ReferralCode).where(ReferralCode.tenant_id == tenant.id, ReferralCode.code == raw_code.strip().upper()[:20]))
    referrer = db.get(ShopperAccount, row.shopper_id) if row else None
    if referrer is None or referrer.tenant_id != tenant.id:
        return
    if rules.referral_problem(str(referrer.id), str(newcomer.id), referrer.email, newcomer.email, referrer.phone, newcomer.phone):
        return
    db.add(Referral(tenant_id=tenant.id, referrer_id=referrer.id, referred_id=newcomer.id))
    db.flush()


def summary(db: Session, tenant_id: uuid.UUID) -> dict:
    sums = dict(db.execute(select(LoyaltyEntry.kind, func.coalesce(func.sum(LoyaltyEntry.points), 0)).where(LoyaltyEntry.tenant_id == tenant_id).group_by(LoyaltyEntry.kind)).all())
    outstanding = int(sum(int(v) for v in sums.values()))
    ref = dict(db.execute(select(Referral.status, func.count()).where(Referral.tenant_id == tenant_id).group_by(Referral.status)).all())
    members = int(db.scalar(select(func.count(func.distinct(LoyaltyEntry.shopper_id))).where(LoyaltyEntry.tenant_id == tenant_id)) or 0)
    return {
        "members_with_points": members, "points_outstanding": outstanding, "liability_minor": max(0, outstanding) * rules.POINT_VALUE_MINOR,
        "points_earned": int(sums.get("earn", 0)), "points_redeemed": -int(sums.get("redeem", 0)), "points_taken_back": -int(sums.get("refund", 0)),
        "referral_points_given": int(sums.get("referral", 0)), "manual_adjustments": int(sums.get("adjust", 0)),
        "referrals": {"pending": int(ref.get("pending", 0)), "rewarded": int(ref.get("rewarded", 0)), "capped": int(ref.get("capped", 0))},
    }


def history(db: Session, tenant_id: uuid.UUID, shopper_id: uuid.UUID, limit: int = 20) -> list[dict]:
    rows = db.scalars(select(LoyaltyEntry).where(LoyaltyEntry.tenant_id == tenant_id, LoyaltyEntry.shopper_id == shopper_id).order_by(LoyaltyEntry.created_at.desc()).limit(limit)).all()
    return [{"kind": e.kind, "points": e.points, "note": e.note, "at": e.created_at.isoformat()} for e in rows]


def my_codes(db: Session, tenant_id: uuid.UUID, shopper_id: uuid.UUID, now: datetime | None = None) -> list[dict]:
    """Codes the shopper made from their points and whether each is still usable (not yet used, not expired)."""
    now = now or utcnow()
    out = []
    for red, promo in db.execute(select(LoyaltyRedemption, Promotion).join(Promotion, Promotion.id == LoyaltyRedemption.promotion_id).where(LoyaltyRedemption.tenant_id == tenant_id, LoyaltyRedemption.shopper_id == shopper_id).order_by(LoyaltyRedemption.created_at.desc()).limit(20)):
        ends = promo.ends_at.replace(tzinfo=now.tzinfo) if promo.ends_at and promo.ends_at.tzinfo is None else promo.ends_at
        out.append({"code": red.code, "points": red.points, "value_minor": promo.value, "usable": promo.times_used < (promo.max_uses or 1) and promo.is_active and (ends is None or ends > now), "valid_until": ends.isoformat() if ends else None})
    return out


def referral_stats(db: Session, tenant_id: uuid.UUID, shopper_id: uuid.UUID) -> dict:
    st = dict(db.execute(select(Referral.status, func.count()).where(Referral.tenant_id == tenant_id, Referral.referrer_id == shopper_id).group_by(Referral.status)).all())
    return {"pending": int(st.get("pending", 0)), "rewarded": int(st.get("rewarded", 0))}


def share_link(tenant: Tenant, code: str) -> str:
    return links.shop_url(tenant.slug, f"/account/register?ref={code}")
