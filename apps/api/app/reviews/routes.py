import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.catalog.models import Product
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.marketplace.visibility import vendor_allows_sale
from app.reviews import rules, service
from app.reviews.models import ProductReview
from app.shoppers.models import ShopperAccount
from app.shoppers.service import current_shopper, optional_shopper
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant
from app.webhooks import service as webhooks

router = APIRouter(tags=["reviews"])


def _product(db: Session, tenant_id: uuid.UUID, slug: str) -> Product:
    p = db.scalar(select(Product).where(Product.tenant_id == tenant_id, Product.slug == slug, Product.status == "published", vendor_allows_sale()))
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return p


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int
    title: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=5000)


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["publish", "reject"]


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reply: str = Field(max_length=2000)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auto_publish: bool


# ---------- shoppers ----------

@router.get("/storefront/products/{slug}/reviews")
def product_reviews(
    slug: str,
    sort: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    tenant: Tenant = Depends(storefront_tenant),
    shopper: ShopperAccount | None = Depends(optional_shopper),
    db: Session = Depends(get_db),
) -> dict:
    p = _product(db, tenant.id, slug)
    chosen = rules.pick_sort(sort)
    q = select(ProductReview).where(ProductReview.tenant_id == tenant.id, ProductReview.product_id == p.id, ProductReview.status == "published")
    order = {"newest": [ProductReview.created_at.desc()], "highest": [ProductReview.rating.desc(), ProductReview.created_at.desc()], "lowest": [ProductReview.rating, ProductReview.created_at.desc()]}[chosen]
    rows = db.scalars(q.order_by(*order, ProductReview.id).limit(limit).offset(offset)).all()
    out = {"summary": service.summaries(db, tenant.id, [p.id])[p.id], "items": [service.review_out(r) for r in rows], "sort": chosen, "mine": None, "can_review": False}
    if shopper is not None:
        mine = db.scalar(select(ProductReview).where(ProductReview.tenant_id == tenant.id, ProductReview.product_id == p.id, ProductReview.shopper_id == shopper.id))
        if mine is not None:
            out["mine"] = {**service.review_out(mine), "status": mine.status}
        out["can_review"] = service.purchase_order_id(db, tenant.id, shopper.id, p.id) is not None
    return out


@router.get("/storefront/ratings")
def ratings(slugs: str = Query(max_length=3000), tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    """Star averages for up to 50 products at once, for listing pages. Products with no reviews are left out."""
    wanted = [s for s in slugs.split(",") if s][:50]
    rows = db.execute(select(Product.id, Product.slug).where(Product.tenant_id == tenant.id, Product.slug.in_(wanted))).all()
    by_id = service.summaries(db, tenant.id, [r[0] for r in rows])
    return {slug: {"count": by_id[pid]["count"], "average": by_id[pid]["average"]} for pid, slug in rows if by_id.get(pid, {}).get("count")}


@router.put("/storefront/products/{slug}/review")
def write_review(slug: str, body: ReviewIn, shopper: ShopperAccount = Depends(current_shopper), tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    p = _product(db, tenant.id, slug)
    problem = rules.review_problem(body.rating, body.title, body.body)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    order_id = service.purchase_order_id(db, tenant.id, shopper.id, p.id)
    if order_id is None:
        raise HTTPException(status_code=403, detail="Only shoppers who have bought this product can review it.")
    status = rules.next_status(service.auto_publish(tenant))
    r = db.scalar(select(ProductReview).where(ProductReview.tenant_id == tenant.id, ProductReview.product_id == p.id, ProductReview.shopper_id == shopper.id))
    if r is None:
        r = ProductReview(tenant_id=tenant.id, product_id=p.id, shopper_id=shopper.id)
        db.add(r)
    r.order_id, r.rating = order_id, body.rating
    r.title, r.body = rules.clean(body.title, rules.MAX_TITLE), rules.clean(body.body, rules.MAX_BODY, keep_newlines=True)
    r.author = rules.display_name(shopper.name)
    r.status, r.moderated_by, r.moderated_at = status, None, None  # an edited review is looked at again
    webhooks.emit(db, tenant.id, "review.submitted", lambda: {"product_slug": p.slug, "product_name": p.name, "rating": r.rating, "title": r.title, "body": r.body, "author": r.author, "status": r.status})
    db.commit()
    return {**service.review_out(r), "status": r.status}


@router.delete("/storefront/products/{slug}/review", status_code=204)
def delete_review(slug: str, shopper: ShopperAccount = Depends(current_shopper), tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> None:
    pid = db.scalar(select(Product.id).where(Product.tenant_id == tenant.id, Product.slug == slug))
    r = db.scalar(select(ProductReview).where(ProductReview.tenant_id == tenant.id, ProductReview.product_id == pid, ProductReview.shopper_id == shopper.id)) if pid else None
    if r is not None:
        db.delete(r)
        db.commit()


# ---------- the shop's staff ----------

@router.get("/tenants/{tenant_id}/reviews")
def list_reviews(
    status: str = Query(default="pending", max_length=10),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: TenantContext = Depends(require_permission("catalog:read")),
    db: Session = Depends(get_db),
) -> dict:
    if status not in rules.STATUSES:
        raise HTTPException(status_code=422, detail="Status must be pending, published or rejected.")
    rows = db.execute(
        select(ProductReview, Product.name, Product.slug).join(Product, (Product.tenant_id == ProductReview.tenant_id) & (Product.id == ProductReview.product_id))
        .where(ProductReview.tenant_id == ctx.tenant_id, ProductReview.status == status).order_by(ProductReview.created_at.desc()).limit(limit)
    ).all()
    counts = dict(db.execute(select(ProductReview.status, func.count()).where(ProductReview.tenant_id == ctx.tenant_id).group_by(ProductReview.status)).all())
    return {
        "counts": {s: int(counts.get(s, 0)) for s in rules.STATUSES},
        "auto_publish": service.auto_publish(ctx.tenant),
        "reviews": [{**service.review_out(r), "status": r.status, "product_name": name, "product_slug": slug} for r, name, slug in rows],
    }


def _get(db: Session, tenant_id: uuid.UUID, review_id: uuid.UUID) -> ProductReview:
    r = db.scalar(select(ProductReview).where(ProductReview.tenant_id == tenant_id, ProductReview.id == review_id))
    if r is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return r


@router.post("/tenants/{tenant_id}/reviews/{review_id}/decision")
def decide(review_id: uuid.UUID, body: DecisionIn, request: Request, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    r = _get(db, ctx.tenant_id, review_id)
    r.status = rules.decision_status(body.action) or r.status
    r.moderated_by, r.moderated_at = ctx.user.id, utcnow()
    record_audit(db, request, action=f"review.{body.action}", entity_type="review", entity_id=r.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"id": str(r.id), "status": r.status}


@router.post("/tenants/{tenant_id}/reviews/{review_id}/reply")
def reply(review_id: uuid.UUID, body: ReplyIn, request: Request, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    r = _get(db, ctx.tenant_id, review_id)
    text = rules.clean(body.reply, rules.MAX_REPLY, keep_newlines=True)
    r.seller_reply = text or None
    record_audit(db, request, action="review.replied", entity_type="review", entity_id=r.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"id": str(r.id), "seller_reply": r.seller_reply}


@router.put("/tenants/{tenant_id}/reviews/settings")
def review_settings(body: SettingsIn, request: Request, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    settings = dict(ctx.tenant.settings or {})
    settings["reviews_auto_publish"] = body.auto_publish
    ctx.tenant.settings = settings  # reassigned so the JSON change is saved
    record_audit(db, request, action="review.settings", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"auto_publish": body.auto_publish})
    db.commit()
    return {"auto_publish": body.auto_publish}
