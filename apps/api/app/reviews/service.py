import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.search import SOLD_STATUSES
from app.orders.models import Order, OrderItem
from app.reviews import rules
from app.reviews.models import ProductReview


def purchase_order_id(db: Session, tenant_id: uuid.UUID, shopper_id: uuid.UUID, product_id: uuid.UUID) -> uuid.UUID | None:
    """An order this shopper placed (signed in) that was paid and includes the product, or None."""
    return db.scalar(
        select(Order.id).join(OrderItem, (OrderItem.tenant_id == Order.tenant_id) & (OrderItem.order_id == Order.id))
        .where(Order.tenant_id == tenant_id, Order.shopper_id == shopper_id, Order.status.in_(SOLD_STATUSES), OrderItem.product_id == product_id)
        .order_by(Order.created_at.desc()).limit(1)
    )


def summaries(db: Session, tenant_id: uuid.UUID, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    if not product_ids:
        return {}
    rows = db.execute(
        select(ProductReview.product_id, ProductReview.rating).where(ProductReview.tenant_id == tenant_id, ProductReview.status == "published", ProductReview.product_id.in_(product_ids))
    ).all()
    grouped: dict[uuid.UUID, list[int]] = {}
    for pid, rating in rows:
        grouped.setdefault(pid, []).append(rating)
    return {pid: rules.summarize(grouped.get(pid, [])) for pid in product_ids}


def auto_publish(tenant) -> bool:
    return bool((tenant.settings or {}).get("reviews_auto_publish"))


def review_out(r: ProductReview) -> dict:
    return {"id": str(r.id), "rating": r.rating, "title": r.title, "body": r.body, "author": r.author, "verified": r.order_id is not None,
            "created_at": r.created_at.isoformat(), "seller_reply": r.seller_reply}


def average_subquery(tenant_id: uuid.UUID):
    return (select(ProductReview.product_id.label("pid"), func.avg(ProductReview.rating).label("avg_rating"), func.count().label("n"))
            .where(ProductReview.tenant_id == tenant_id, ProductReview.status == "published").group_by(ProductReview.product_id).subquery())
