"""Shop search and filters. Only published products the shop is allowed to sell are ever searched."""
import uuid

from sqlalchemy import String, case, cast, exists, func, or_, select
from sqlalchemy.orm import Session

from app.catalog import search_rules as sr
from app.catalog.models import AttributeDefinition, Category, Product, ProductAttributeValue
from app.inventory.models import InventoryBalance
from app.marketplace.visibility import vendor_allows_sale
from app.orders.models import Order, OrderItem
from app.reviews.models import ProductReview

SOLD_STATUSES = ("paid", "confirmed", "processing", "ready_for_dispatch", "dispatched", "delivered")


def category_ids_under(db: Session, tenant_id: uuid.UUID, slug: str) -> list[uuid.UUID] | None:
    """The category with this address and everything below it. None when there is no such active category."""
    rows = db.execute(select(Category.id, Category.parent_id, Category.slug).where(Category.tenant_id == tenant_id, Category.is_active.is_(True))).all()
    root = next((r.id for r in rows if r.slug == slug), None)
    if root is None:
        return None
    children: dict[uuid.UUID | None, list[uuid.UUID]] = {}
    for r in rows:
        children.setdefault(r.parent_id, []).append(r.id)
    out, stack = [], [root]
    while stack:
        cur = stack.pop()
        if cur in out:
            continue
        out.append(cur)
        stack.extend(children.get(cur, []))
    return out


def _match_any(token: str):
    pat = f"%{sr.escape_like(token)}%"
    attr_hit = exists(select(1).where(ProductAttributeValue.tenant_id == Product.tenant_id, ProductAttributeValue.product_id == Product.id,
                                      func.lower(func.coalesce(ProductAttributeValue.value_text, "")).like(pat, escape="\\")))
    cat_hit = exists(select(1).where(Category.tenant_id == Product.tenant_id, Category.id == Product.category_id, func.lower(Category.name).like(pat, escape="\\")))
    return or_(
        func.lower(Product.name).like(pat, escape="\\"),
        func.lower(func.coalesce(Product.description, "")).like(pat, escape="\\"),
        func.lower(func.coalesce(Product.sku, "")).like(pat, escape="\\"),
        func.lower(func.coalesce(Product.brand, "")).like(pat, escape="\\"),
        func.lower(func.coalesce(Product.manufacturer, "")).like(pat, escape="\\"),
        func.lower(func.coalesce(Product.barcode, "")).like(pat, escape="\\"),
        func.lower(cast(Product.tags, String)).like(pat, escape="\\"),
        func.lower(cast(Product.keywords, String)).like(pat, escape="\\"),
        attr_hit, cat_hit,
    )


def _score(words: list[str], phrase: str):
    """Higher is a better match: name and SKU hits count most, then tags and keywords, then the description."""
    total = case((func.lower(Product.name) == phrase, 10), else_=0) if phrase else 0
    for w in words:
        pat = f"%{sr.escape_like(w)}%"
        total = total + case((func.lower(Product.name).like(pat, escape="\\"), 4), else_=0) \
            + case((func.lower(func.coalesce(Product.sku, "")).like(pat, escape="\\"), 4), else_=0) \
            + case((func.lower(cast(Product.tags, String)).like(pat, escape="\\"), 2), else_=0) \
            + case((func.lower(cast(Product.keywords, String)).like(pat, escape="\\"), 2), else_=0) \
            + case((func.lower(func.coalesce(Product.description, "")).like(pat, escape="\\"), 1), else_=0)
    return total


def build(db: Session, tenant_id: uuid.UUID, *, q: str | None, category_ids: list[uuid.UUID] | None, min_minor: int | None, max_minor: int | None,
          in_stock: bool, attrs: list[tuple[str, str]], sort: str, min_rating: int | None = None):
    """The matching products as a SELECT, filtered and ordered. The caller adds limit and offset."""
    stmt = select(Product).where(Product.tenant_id == tenant_id, Product.status == "published", vendor_allows_sale())
    words = sr.tokens(q)
    for w in words:
        stmt = stmt.where(_match_any(w))
    if category_ids is not None:
        stmt = stmt.where(Product.category_id.in_(category_ids))
    if min_minor is not None:
        stmt = stmt.where(Product.price_minor >= min_minor)
    if max_minor is not None:
        stmt = stmt.where(Product.price_minor <= max_minor)
    if in_stock:
        has_stock = exists(select(1).where(InventoryBalance.tenant_id == Product.tenant_id, InventoryBalance.product_id == Product.id,
                                           InventoryBalance.on_hand - InventoryBalance.reserved > 0))
        stmt = stmt.where(or_(Product.track_inventory.is_(False), has_stock))
    for code, value in attrs:
        stmt = stmt.where(exists(select(1).select_from(ProductAttributeValue).join(
            AttributeDefinition, (AttributeDefinition.tenant_id == ProductAttributeValue.tenant_id) & (AttributeDefinition.id == ProductAttributeValue.attribute_id)
        ).where(ProductAttributeValue.tenant_id == Product.tenant_id, ProductAttributeValue.product_id == Product.id, AttributeDefinition.code == code,
                AttributeDefinition.is_filterable.is_(True), func.lower(func.coalesce(ProductAttributeValue.value_text, "")) == value)))
    rated = None
    if min_rating is not None or sort == "rating":
        rated = (select(ProductReview.product_id.label("pid"), func.avg(ProductReview.rating).label("avg_rating"), func.count().label("n"))
                 .where(ProductReview.tenant_id == tenant_id, ProductReview.status == "published").group_by(ProductReview.product_id).subquery())
        stmt = stmt.outerjoin(rated, rated.c.pid == Product.id)
        if min_rating is not None:
            stmt = stmt.where(rated.c.avg_rating >= min_rating)
    if sort == "rating" and rated is not None:
        return stmt.order_by(func.coalesce(rated.c.avg_rating, 0).desc(), func.coalesce(rated.c.n, 0).desc(), Product.created_at.desc(), Product.id)
    if sort == "price_asc":
        return stmt.order_by(Product.price_minor, Product.id)
    if sort == "price_desc":
        return stmt.order_by(Product.price_minor.desc(), Product.id)
    if sort == "name":
        return stmt.order_by(func.lower(Product.name), Product.id)
    if sort == "popular":
        sold = (select(OrderItem.product_id.label("pid"), func.sum(OrderItem.quantity).label("units"))
                .join(Order, (Order.tenant_id == OrderItem.tenant_id) & (Order.id == OrderItem.order_id))
                .where(OrderItem.tenant_id == tenant_id, Order.status.in_(SOLD_STATUSES)).group_by(OrderItem.product_id).subquery())
        return stmt.outerjoin(sold, sold.c.pid == Product.id).order_by(func.coalesce(sold.c.units, 0).desc(), Product.created_at.desc(), Product.id)
    if sort == "relevance" and words:
        return stmt.order_by(_score(words, " ".join(words)).desc(), Product.created_at.desc(), Product.id)
    return stmt.order_by(Product.created_at.desc(), Product.id)


def vocabulary_for(db: Session, tenant_id: uuid.UUID) -> list[str]:
    rows = db.execute(select(Product.name, Product.tags).where(Product.tenant_id == tenant_id, Product.status == "published", vendor_allows_sale()).limit(2000)).all()
    texts = [r.name for r in rows] + [t for r in rows for t in (r.tags or []) if isinstance(t, str)]
    return sr.vocabulary(texts)


def suggestions(db: Session, tenant_id: uuid.UUID, q: str) -> dict:
    """Product names and categories that start a word the visitor typed. Names only: nothing private."""
    words = sr.tokens(q)
    if not words or len(q.strip()) < 2:
        return {"products": [], "categories": []}
    last = f"%{sr.escape_like(words[-1])}%"
    names = [n for (n,) in db.execute(
        select(Product.name).where(Product.tenant_id == tenant_id, Product.status == "published", vendor_allows_sale(), func.lower(Product.name).like(last, escape="\\"))
        .order_by(func.length(Product.name), Product.name).limit(6))]
    cats = db.execute(select(Category.name, Category.slug).where(Category.tenant_id == tenant_id, Category.is_active.is_(True), func.lower(Category.name).like(last, escape="\\")).order_by(Category.name).limit(3)).all()
    return {"products": names, "categories": [{"name": n, "slug": s} for n, s in cats]}
