import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.abandoned import rules
from app.core.config import get_settings
from app.core.db import utcnow
from app.notifications import links, templates
from app.notifications import service as outbox
from app.orders.models import Order
from app.tenancy.models import Tenant


def hold_minutes() -> int:
    return get_settings().unpaid_order_hold_minutes


def queue_reminders(db: Session, tenant_id: uuid.UUID, now: datetime | None = None) -> int:
    """Queues one 'still waiting for payment' email per unpaid order, for shops that switched this on. Each order is reminded at most once.
    The emails go through the outbox in this transaction; the worker sends them."""
    now = now or utcnow()
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        return 0
    cfg = rules.parse_settings(tenant.settings, hold_minutes())
    if not cfg["enabled"]:
        return 0
    earliest, latest = rules.window(now, cfg["delay_minutes"], hold_minutes())
    rows = db.scalars(
        select(Order).where(Order.tenant_id == tenant_id, Order.status == "pending_payment", Order.customer_email.is_not(None), Order.recovery_reminder_at.is_(None), Order.created_at > earliest, Order.created_at <= latest)
        .order_by(Order.created_at).limit(rules.BATCH).with_for_update(skip_locked=True)
    ).all()
    for o in rows:
        left = rules.human_wait(rules.hold_left_minutes(o.created_at, now, hold_minutes()))
        subject, text = templates.payment_reminder(tenant.name, o.number, links.money(o.total_minor, o.currency), left, links.shop_url(tenant.slug, f"/orders/{o.number}"))
        outbox.queue_email(db, o.customer_email, subject, text)
        o.recovery_reminder_at = now
    return len(rows)


def waiting(db: Session, tenant_id: uuid.UUID, now: datetime | None = None) -> list[dict]:
    """Unpaid orders that have been waiting longer than the shop's delay and are still held, newest first, for staff to follow up by phone."""
    now = now or utcnow()
    tenant = db.get(Tenant, tenant_id)
    cfg = rules.parse_settings(tenant.settings if tenant else None, hold_minutes())
    earliest, latest = rules.window(now, cfg["delay_minutes"], hold_minutes())
    rows = db.scalars(select(Order).where(Order.tenant_id == tenant_id, Order.status == "pending_payment", Order.created_at > earliest, Order.created_at <= latest).order_by(Order.created_at.desc()).limit(100)).all()
    return [{"id": str(o.id), "number": o.number, "customer_name": o.customer_name, "customer_phone": o.customer_phone, "has_email": bool(o.customer_email), "total_minor": o.total_minor, "currency": o.currency,
             "waiting_minutes": int((now - o.created_at).total_seconds() // 60), "hold_left_minutes": rules.hold_left_minutes(o.created_at, now, hold_minutes()), "reminded_at": o.recovery_reminder_at.isoformat() if o.recovery_reminder_at else None} for o in rows]
