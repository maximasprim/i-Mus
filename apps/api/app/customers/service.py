import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.customers import rules
from app.customers.models import Customer
from app.orders.models import Order


def upsert_for_order(db: Session, tenant_id: uuid.UUID, *, phone: str, name: str, email: str | None) -> Customer:
    """Finds or creates the shop's customer for this phone. Never overwrites details staff may have corrected."""
    c = db.scalar(select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone == phone))
    if c is None:
        c = Customer(tenant_id=tenant_id, phone=phone, name=name, email=email, tags=[])
        try:
            with db.begin_nested():  # two first orders at once: the loser re-reads the winner's row
                db.add(c)
                db.flush()
            return c
        except IntegrityError:
            c = db.scalar(select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone == phone))
            if c is None:
                raise
    if rules.should_fill_name(c.name, name):
        c.name = name
    if rules.should_fill_email(c.email, email):
        c.email = email
    return c


def summaries(db: Session, tenant_id: uuid.UUID, customer_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Spend and recency for the given customers, computed from orders so there is no counter to drift."""
    if not customer_ids:
        return {}
    rows = db.execute(
        select(Order.customer_id, func.count(Order.id), func.coalesce(func.sum(Order.total_minor), 0), func.min(Order.created_at), func.max(Order.created_at))
        .where(Order.tenant_id == tenant_id, Order.customer_id.in_(customer_ids), Order.status.in_(sorted(rules.COUNTED_STATUSES)))
        .group_by(Order.customer_id)
    )
    now = utcnow()
    out: dict[uuid.UUID, dict] = {}
    for cid, n, spent, first, last in rows:
        out[cid] = {"orders": int(n), "spent_minor": int(spent), "first_order_at": first, "last_order_at": last}
    for cid in customer_ids:
        s = out.setdefault(cid, {"orders": 0, "spent_minor": 0, "first_order_at": None, "last_order_at": None})
        last = s["last_order_at"]
        if last is not None and last.tzinfo is None:  # SQLite returns naive datetimes
            last = last.replace(tzinfo=now.tzinfo)
        s["segment"] = rules.segment(s["orders"], last, now)
    return out
