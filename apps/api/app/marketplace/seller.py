"""The seller's own view of a marketplace shop. A seller signs in with a normal account that the shop links to their vendor
record (role "vendor", permission seller:read only). Everything here is scoped to that one vendor and is read-only."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analytics import rules as range_rules
from app.audit.service import record_audit
from app.billing.service import enforce_product_limit
from app.catalog import service as catalog_service
from app.catalog.schemas import ProductIn
from app.catalog.models import Product
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.iam.models import Membership, User
from app.core import pdf_docs
from app.marketplace import part_rules, service, statement_rules
from app.marketplace.models import Dispute, OrderPart, Vendor, VendorPayout
from app.marketplace.routes import payout_out
from app.orders.models import Order

router = APIRouter(tags=["marketplace-seller"])


class PartStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: str = Field(max_length=10)
    note: str = Field(default="", max_length=300)


class LoginLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


@router.post("/tenants/{tenant_id}/vendors/{vendor_id}/login", status_code=201)
def link_login(vendor_id: uuid.UUID, body: LoginLinkIn, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> dict:
    """Gives an approved seller a login. The person must already have an account (they sign up themselves)."""
    service.require_marketplace(db, ctx.tenant_id)
    v = service.get_vendor(db, ctx.tenant_id, vendor_id)
    if v.status != "approved":
        raise HTTPException(status_code=409, detail="Only an approved seller can be given a login.")
    if v.user_id is not None:
        raise HTTPException(status_code=409, detail="This seller already has a login. Remove it first to change it.")
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        raise HTTPException(status_code=404, detail="No account with that email. Ask the seller to sign up first.")
    if db.scalar(select(Membership.id).where(Membership.tenant_id == ctx.tenant_id, Membership.user_id == user.id)):
        raise HTTPException(status_code=409, detail="That account already belongs to this shop.")
    db.add(Membership(tenant_id=ctx.tenant_id, user_id=user.id, role_key="vendor"))
    v.user_id = user.id
    record_audit(db, request, action="vendor.login_linked", entity_type="vendor", entity_id=v.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"vendor_id": str(v.id), "email": user.email}


@router.delete("/tenants/{tenant_id}/vendors/{vendor_id}/login", status_code=204)
def unlink_login(vendor_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> None:
    v = service.get_vendor(db, ctx.tenant_id, vendor_id)
    if v.user_id is None:
        raise HTTPException(status_code=404, detail="This seller has no login.")
    m = db.scalar(select(Membership).where(Membership.tenant_id == ctx.tenant_id, Membership.user_id == v.user_id, Membership.role_key == "vendor"))
    if m is not None:
        db.delete(m)
    v.user_id = None
    record_audit(db, request, action="vendor.login_removed", entity_type="vendor", entity_id=v.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


def _mine(ctx: TenantContext, db: Session) -> Vendor:
    v = db.scalar(select(Vendor).where(Vendor.tenant_id == ctx.tenant_id, Vendor.user_id == ctx.user.id))
    if v is None:
        raise HTTPException(status_code=404, detail="No seller account is linked to this login.")
    return v


@router.get("/tenants/{tenant_id}/seller/me")
def seller_me(ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db)) -> dict:
    v = _mine(ctx, db)
    return {**service.vendor_out(v, staff=True), "shop": ctx.tenant.name}


@router.get("/tenants/{tenant_id}/seller/products")
def seller_products(limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0), ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db)) -> dict:
    v = _mine(ctx, db)
    rows = db.scalars(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.vendor_id == v.id).order_by(Product.created_at.desc(), Product.id).limit(limit).offset(offset)).all()
    return {"products": [catalog_service.product_out(db, p).model_dump(mode="json") for p in rows]}


@router.get("/tenants/{tenant_id}/seller/statements")
def seller_statements(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db),
) -> dict:
    v = _mine(ctx, db)
    s, e, problem = range_rules.parse_range(start, end, range_rules.day_of(utcnow()))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    lo, hi = range_rules.utc_bounds(s, e)
    stmts = service.vendor_statements(db, ctx.tenant_id, lo, hi, only_vendor=v.id)
    return {"from": s.isoformat(), "to": e.isoformat(), "currency": ctx.tenant.currency, "statements": stmts, "totals": statement_rules.totals(stmts)}


@router.get("/tenants/{tenant_id}/seller/statements.pdf")
def seller_statements_pdf(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db),
) -> Response:
    v = _mine(ctx, db)  # only this seller's own figures
    s, e, problem = range_rules.parse_range(start, end, range_rules.day_of(utcnow()))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    lo, hi = range_rules.utc_bounds(s, e)
    stmts = service.vendor_statements(db, ctx.tenant_id, lo, hi, only_vendor=v.id)
    body = pdf_docs.statement_pdf(ctx.tenant.name, s.isoformat(), e.isoformat(), ctx.tenant.currency or "KES", stmts, None, seller_view=True)
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="statement-{s.isoformat()}-{e.isoformat()}.pdf"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.get("/tenants/{tenant_id}/seller/payouts")
def seller_payouts(ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db)) -> dict:
    v = _mine(ctx, db)
    rows = db.scalars(select(VendorPayout).where(VendorPayout.tenant_id == ctx.tenant_id, VendorPayout.vendor_id == v.id, VendorPayout.status != "cancelled").order_by(VendorPayout.created_at.desc()).limit(100))
    return {"payouts": [payout_out(p, v.name) for p in rows]}


class SellerProductIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=2, max_length=60)
    description: str = Field(default="", max_length=20000)
    price_minor: int = Field(ge=0, le=10_000_000_000)


class SellerProductPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=20000)
    price_minor: int | None = Field(default=None, ge=0, le=10_000_000_000)


@router.post("/tenants/{tenant_id}/seller/products", status_code=201)
def seller_create_product(body: SellerProductIn, request: Request, ctx: TenantContext = Depends(require_permission("seller:write")), db: Session = Depends(get_db)) -> dict:
    """A seller proposes a product. It is always a draft under their own name; the shop reviews and publishes it."""
    v = _mine(ctx, db)
    if v.status != "approved":
        raise HTTPException(status_code=409, detail="Your seller account is not active, so you cannot add products.")
    service.require_marketplace(db, ctx.tenant_id)
    enforce_product_limit(db, ctx.tenant_id)
    try:  # the seller's address is added to the slug so two sellers never collide and shop slugs are not revealed
        checked = ProductIn(name=body.name.strip(), slug=f"{v.slug}-{body.slug}", description=body.description, price_minor=body.price_minor, currency=ctx.tenant.currency, status="draft")
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=[e["msg"] for e in exc.errors()])
    product = Product(tenant_id=ctx.tenant_id, vendor_id=v.id, name=checked.name, slug=checked.slug, description=checked.description,
                      price_minor=checked.price_minor, currency=checked.currency.upper(), status="draft")
    db.add(product)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already have a product with that address. Choose another.")
    record_audit(db, request, action="seller.product_created", entity_type="product", entity_id=product.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    out = catalog_service.product_out(db, product).model_dump(mode="json")
    db.commit()
    return out


@router.patch("/tenants/{tenant_id}/seller/products/{product_id}")
def seller_edit_product(product_id: uuid.UUID, body: SellerProductPatch, request: Request, ctx: TenantContext = Depends(require_permission("seller:write")), db: Session = Depends(get_db)) -> dict:
    """Name, description and price of the seller's own product. Status, stock and categories stay with the shop."""
    v = _mine(ctx, db)
    p = db.scalar(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.id == product_id, Product.vendor_id == v.id))
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is not None:
        p.name = changes["name"].strip()
    if changes.get("description") is not None:
        p.description = changes["description"]
    if changes.get("price_minor") is not None:
        p.price_minor = changes["price_minor"]
    record_audit(db, request, action="seller.product_edited", entity_type="product", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"fields": sorted(changes)})
    out = catalog_service.product_out(db, p).model_dump(mode="json")
    db.commit()
    return out


# ---------- vendor order parts (child orders) ----------

def _part_out(p: OrderPart, order: Order, *, seller_view: bool) -> dict:
    out = {"id": str(p.id), "order_number": order.number, "order_status": order.status, "status": p.status, "note": p.note, "units": p.units, "gross_minor": p.gross_minor,
           "lines": p.lines, "created_at": p.created_at.isoformat()}
    # The customer's contact and delivery details are shared with a seller only once they accept the part.
    if not seller_view or p.status in part_rules.SHARES_CUSTOMER_DETAILS:
        out["customer"] = {"name": order.customer_name, "phone": order.customer_phone, "delivery": order.delivery}
    return out


@router.get("/tenants/{tenant_id}/seller/orders")
def seller_orders(ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db)) -> dict:
    v = _mine(ctx, db)
    rows = db.execute(select(OrderPart, Order).join(Order, (Order.tenant_id == OrderPart.tenant_id) & (Order.id == OrderPart.order_id))
                      .where(OrderPart.tenant_id == ctx.tenant_id, OrderPart.vendor_id == v.id).order_by(OrderPart.created_at.desc()).limit(100)).all()
    return {"orders": [_part_out(p, o, seller_view=True) for p, o in rows if part_rules.order_ready(o.status)]}


@router.post("/tenants/{tenant_id}/seller/orders/{part_id}/status")
def seller_part_status(part_id: uuid.UUID, body: PartStatusIn, request: Request, ctx: TenantContext = Depends(require_permission("seller:write")), db: Session = Depends(get_db)) -> dict:
    v = _mine(ctx, db)
    row = db.execute(select(OrderPart, Order).join(Order, (Order.tenant_id == OrderPart.tenant_id) & (Order.id == OrderPart.order_id))
                     .where(OrderPart.tenant_id == ctx.tenant_id, OrderPart.id == part_id, OrderPart.vendor_id == v.id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found")
    p, order = row
    note = part_rules.clean_note(body.note)
    problem = part_rules.transition_problem(p.status, body.to, order.status, note)
    if problem:
        raise HTTPException(status_code=409 if "cannot move" in problem or "not paid" in problem else 422, detail=problem)
    p.status, p.status_changed_at = body.to, utcnow()
    if note:
        p.note = note
    record_audit(db, request, action="seller.order_part_updated", entity_type="order_part", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"to": body.to})
    out = _part_out(p, order, seller_view=True)
    db.commit()
    return out


@router.get("/tenants/{tenant_id}/vendor-orders")
def staff_vendor_orders(status: str | None = Query(default=None, max_length=10), ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db)) -> dict:
    """For shop staff: every seller's part of every order, with fulfilment progress."""
    if status is not None and status not in part_rules.STATUSES:
        raise HTTPException(status_code=422, detail="Unknown status")
    stmt = select(OrderPart, Order, Vendor.name).join(Order, (Order.tenant_id == OrderPart.tenant_id) & (Order.id == OrderPart.order_id)) \
        .join(Vendor, (Vendor.tenant_id == OrderPart.tenant_id) & (Vendor.id == OrderPart.vendor_id)).where(OrderPart.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(OrderPart.status == status)
    rows = db.execute(stmt.order_by(OrderPart.created_at.desc()).limit(200)).all()
    return {"orders": [{**_part_out(p, o, seller_view=False), "vendor": name, "vendor_id": str(p.vendor_id)} for p, o, name in rows]}


@router.get("/tenants/{tenant_id}/vendors/performance")
def vendor_performance(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db),
) -> dict:
    """Per-seller sales, refunds and fulfilment for the period. A rate is shown only when there is data behind it."""
    s, e, problem = range_rules.parse_range(start, end, range_rules.day_of(utcnow()))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    lo, hi = range_rules.utc_bounds(s, e)
    stmts = {x["vendor_id"]: x for x in service.vendor_statements(db, ctx.tenant_id, lo, hi)}
    counts: dict[str, dict[str, int]] = {}
    for vid, status, n in db.execute(select(OrderPart.vendor_id, OrderPart.status, func.count()).where(OrderPart.tenant_id == ctx.tenant_id, OrderPart.created_at >= lo, OrderPart.created_at < hi).group_by(OrderPart.vendor_id, OrderPart.status)):
        counts.setdefault(str(vid), {})[status] = int(n)
    dcount = {str(v): int(n) for v, n in db.execute(select(Dispute.vendor_id, func.count()).where(Dispute.tenant_id == ctx.tenant_id, Dispute.vendor_id.is_not(None), Dispute.created_at >= lo, Dispute.created_at < hi).group_by(Dispute.vendor_id))}
    rows = []
    for v in db.scalars(select(Vendor).where(Vendor.tenant_id == ctx.tenant_id, Vendor.status.in_(("approved", "suspended"))).order_by(Vendor.name)):
        st = stmts.get(str(v.id), {})
        rows.append({"vendor_id": str(v.id), **statement_rules.performance_row(v.name, counts.get(str(v.id), {}), dcount.get(str(v.id), 0), st.get("gross_minor", 0), st.get("refund_minor", 0))})
    return {"from": s.isoformat(), "to": e.isoformat(), "currency": ctx.tenant.currency, "vendors": rows}
