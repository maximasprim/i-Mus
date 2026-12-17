"""Gathers the shop's recent activity, runs the pure rules and attaches review decisions. Read-only apart from reviews."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.customers.rules import COUNTED_STATUSES
from app.inventory.models import InventoryBalance, StockMovement
from app.orders.models import Order
from app.payments.models import LedgerEntry, PaymentAttempt, Refund
from app.risk import rules
from app.risk.models import RiskReview

HISTORY_CAP = 500


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt  # SQLite returns naive datetimes


def scan(db: Session, tenant_id: uuid.UUID, now: datetime) -> list[dict]:
    since_day = now - timedelta(hours=max(rules.FAIL_HOURS, rules.VELOCITY_HOURS))
    names = {p.id: p.name for p in db.scalars(select(Product).where(Product.tenant_id == tenant_id))}

    attempts = [
        {"phone": a.phone, "status": a.status, "at": _aware(a.created_at), "order_number": n}
        for a, n in db.execute(
            select(PaymentAttempt, Order.number).join(Order, (Order.tenant_id == PaymentAttempt.tenant_id) & (Order.id == PaymentAttempt.order_id))
            .where(PaymentAttempt.tenant_id == tenant_id, PaymentAttempt.created_at >= since_day)
        )
    ]
    recent_orders = list(db.scalars(select(Order).where(Order.tenant_id == tenant_id, Order.created_at >= now - timedelta(hours=72))))
    velocity_orders = [{"phone": o.customer_phone, "at": _aware(o.created_at), "number": o.number} for o in recent_orders if _aware(o.created_at) >= since_day]
    history = [
        int(t) for (t,) in db.execute(
            select(Order.total_minor).where(Order.tenant_id == tenant_id, Order.status.in_(sorted(COUNTED_STATUSES)), Order.created_at < now - timedelta(hours=72))
            .order_by(Order.created_at.desc()).limit(HISTORY_CAP)
        )
    ]
    recent_values = [{"number": o.number, "total_minor": o.total_minor} for o in recent_orders if o.status != "cancelled"]

    month = now - timedelta(days=rules.REFUND_DAYS)
    r_count, r_sum = db.execute(select(func.count(), func.coalesce(func.sum(Refund.amount_minor), 0)).where(Refund.tenant_id == tenant_id, Refund.created_at >= month)).one()
    s_count, s_sum = db.execute(
        select(func.count(), func.coalesce(func.sum(LedgerEntry.amount_minor), 0)).where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "sale", LedgerEntry.created_at >= month)
    ).one()

    moves = [
        {"product": names.get(m.product_id, "a product"), "delta": m.delta, "kind": m.kind, "actor": m.actor_user_id, "at": _aware(m.created_at)}
        for m in db.scalars(select(StockMovement).where(StockMovement.tenant_id == tenant_id, StockMovement.created_at >= now - timedelta(days=rules.STOCK_DAYS)))
    ]
    negative = [
        {"product": names.get(pid, "a product"), "available": int(avail)}
        for pid, avail in db.execute(
            select(InventoryBalance.product_id, func.sum(InventoryBalance.on_hand - InventoryBalance.reserved))
            .where(InventoryBalance.tenant_id == tenant_id).group_by(InventoryBalance.product_id, InventoryBalance.variant_id)
            .having(func.sum(InventoryBalance.on_hand - InventoryBalance.reserved) < 0)
        )
    ]

    flags = (
        rules.payment_failures(attempts, now) + rules.order_velocity(velocity_orders, now) + rules.unusual_values(recent_values, history)
        + rules.refund_pattern(int(r_count), int(r_sum), int(s_count), int(s_sum)) + rules.inventory_flags(moves, negative, now)
    )
    reviews = {r.subject_key: {"status": r.status, "note": r.note, "count": r.count} for r in db.scalars(select(RiskReview).where(RiskReview.tenant_id == tenant_id))}
    return rules.apply_reviews(flags, reviews)


def review(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, *, subject_key: str, status: str, note: str, now: datetime) -> dict:
    """Records a decision against a flag that is currently raised (so nobody can write reviews for arbitrary keys)."""
    current = {f["subject_key"]: f for f in scan(db, tenant_id, now)}
    flag = current.get(subject_key)
    if flag is None:
        raise LookupError("flag_not_found")
    row = db.scalar(select(RiskReview).where(RiskReview.tenant_id == tenant_id, RiskReview.subject_key == subject_key))
    if row is None:
        row = RiskReview(tenant_id=tenant_id, subject_key=subject_key, rule=flag["rule"], status=status)
        db.add(row)
    row.status, row.note, row.count, row.reviewer_user_id, row.reviewed_at = status, note, flag["count"], user_id, now
    return {"subject_key": subject_key, "status": status}
