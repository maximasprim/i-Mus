"""Order disputes: shopper opens (with the order's tracking code), the seller replies, shop staff decide. No money moves here."""
import uuid

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.catalog.models import Product
from app.core.db import get_db, set_rls_tenant, utcnow
from app.core.netinfo import client_ip
from app.core.ratelimit import limiter
from app.iam.deps import TenantContext, require_permission
from app.marketplace import dispute_rules as rules
from app.marketplace.models import Dispute, Vendor
from app.marketplace.seller import _mine
from app.notifications import service as outbox
from app.notifications import templates
from app.orders import service as order_service
from app.orders.models import Order, OrderItem
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["disputes"])
OPEN_LIMIT = (5, 3600)  # per address per hour


def _public(d: Dispute) -> dict:
    return {"id": str(d.id), "reason": d.reason, "reason_label": rules.REASONS.get(d.reason, d.reason), "message": d.message, "status": d.status,
            "seller_reply": d.seller_reply, "resolution_note": d.resolution_note, "created_at": d.created_at.isoformat()}


def _staff(d: Dispute, order_number: int | None = None, vendor_name: str | None = None) -> dict:
    return {**_public(d), "order_id": str(d.order_id), "order_number": order_number, "vendor_id": str(d.vendor_id) if d.vendor_id else None,
            "vendor": vendor_name, "resolved_at": d.resolved_at.isoformat() if d.resolved_at else None}


def _order_for_shopper(db: Session, tenant: Tenant, number: int, token: str) -> Order:
    set_rls_tenant(db, tenant.id)
    order = db.scalar(select(Order).where(Order.tenant_id == tenant.id, Order.number == number))
    if order is None or not token or not order_service.token_matches(order, token):  # same answer either way: order numbers cannot be probed
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/storefront/orders/{number}/disputes", status_code=201)
def open_dispute(
    number: int, request: Request, body: dict = Body(...), x_order_token: str = Header(default="", max_length=128),
    tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db),
) -> dict:
    if not limiter.allow(f"dispute:{tenant.id}:{client_ip(request)}", *OPEN_LIMIT):
        raise HTTPException(status_code=429, detail="Too many reports. Please try again later.")
    order = _order_for_shopper(db, tenant, number, x_order_token)
    problem = rules.order_problem(order.status)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    clean, errs = rules.validate_open(body)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": errs})
    product_id = None
    vendor_id = None
    if body.get("product_id"):
        try:
            product_id = uuid.UUID(str(body["product_id"]))
        except ValueError:
            raise HTTPException(status_code=422, detail="Choose one of the items on your order.")
        line = db.scalar(select(OrderItem.id).where(OrderItem.tenant_id == tenant.id, OrderItem.order_id == order.id, OrderItem.product_id == product_id))
        if line is None:
            raise HTTPException(status_code=422, detail="Choose one of the items on your order.")
        vendor_id = db.scalar(select(Product.vendor_id).where(Product.tenant_id == tenant.id, Product.id == product_id))
    active = db.scalar(select(Dispute.id).where(Dispute.tenant_id == tenant.id, Dispute.order_id == order.id, Dispute.product_id == product_id, Dispute.status.in_(("open", "seller_replied"))))
    if active is not None:
        raise HTTPException(status_code=409, detail="You already have an open report for this. We will reply by email or on this page.")
    d = Dispute(tenant_id=tenant.id, order_id=order.id, product_id=product_id, vendor_id=vendor_id, **clean)
    db.add(d)
    db.flush()
    if vendor_id:
        v = db.get(Vendor, vendor_id)
        if v is not None:
            subject, text = templates.dispute_opened(tenant.name, order.number, rules.REASONS[clean["reason"]])
            outbox.queue_email(db, v.contact_email, subject, text)
    record_audit(db, request, action="dispute.opened", entity_type="dispute", entity_id=d.id, tenant_id=tenant.id, meta={"order": order.number, "reason": clean["reason"]})
    out = _public(d)
    db.commit()
    return out


@router.get("/storefront/orders/{number}/disputes")
def shopper_disputes(number: int, x_order_token: str = Header(default="", max_length=128), tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    order = _order_for_shopper(db, tenant, number, x_order_token)
    rows = db.scalars(select(Dispute).where(Dispute.tenant_id == tenant.id, Dispute.order_id == order.id).order_by(Dispute.created_at.desc()))
    return {"disputes": [_public(d) for d in rows], "reasons": rules.REASONS}


# ---------- shop staff ----------

@router.get("/tenants/{tenant_id}/disputes")
def list_disputes(
    status: str | None = Query(default=None, max_length=20), ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db),
) -> dict:
    if status is not None and status not in rules.STATUSES:
        raise HTTPException(status_code=422, detail="Unknown status")
    stmt = select(Dispute, Order.number, Vendor.name).join(Order, (Order.tenant_id == Dispute.tenant_id) & (Order.id == Dispute.order_id)) \
        .outerjoin(Vendor, (Vendor.tenant_id == Dispute.tenant_id) & (Vendor.id == Dispute.vendor_id)).where(Dispute.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(Dispute.status == status)
    return {"disputes": [_staff(d, n, vn) for d, n, vn in db.execute(stmt.order_by(Dispute.created_at.desc()).limit(200))]}


@router.post("/tenants/{tenant_id}/disputes/{dispute_id}/resolve")
def resolve(dispute_id: uuid.UUID, request: Request, body: dict = Body(...), ctx: TenantContext = Depends(require_permission("orders:write")), db: Session = Depends(get_db)) -> dict:
    d = db.scalar(select(Dispute).where(Dispute.tenant_id == ctx.tenant_id, Dispute.id == dispute_id))
    if d is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    res, problem = rules.validate_resolution(body.get("outcome"), body.get("note"))
    if res is None:
        raise HTTPException(status_code=422, detail=problem)
    if not rules.can_transition(d.status, res["status"]):
        raise HTTPException(status_code=409, detail="This report is already closed.")
    d.status, d.resolution_note, d.resolved_by_user_id, d.resolved_at = res["status"], res["note"], ctx.user.id, utcnow()
    order = db.get(Order, d.order_id)
    if order is not None and order.customer_email:
        subject, text = templates.dispute_resolved(ctx.tenant.name, order.number, res["status"] == "resolved_refund", res["note"])
        outbox.queue_email(db, order.customer_email, subject, text)
    record_audit(db, request, action="dispute.resolved", entity_type="dispute", entity_id=d.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"outcome": res["status"]})
    out = _staff(d, order.number if order else None)
    db.commit()
    return out


# ---------- the seller ----------

@router.get("/tenants/{tenant_id}/seller/disputes")
def seller_disputes(ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db)) -> dict:
    v = _mine(ctx, db)
    rows = db.execute(select(Dispute, Order.number).join(Order, (Order.tenant_id == Dispute.tenant_id) & (Order.id == Dispute.order_id))
                      .where(Dispute.tenant_id == ctx.tenant_id, Dispute.vendor_id == v.id).order_by(Dispute.created_at.desc()).limit(100))
    return {"disputes": [{**_public(d), "order_number": n} for d, n in rows]}


@router.post("/tenants/{tenant_id}/seller/disputes/{dispute_id}/reply")
def seller_reply(dispute_id: uuid.UUID, request: Request, body: dict = Body(...), ctx: TenantContext = Depends(require_permission("seller:write")), db: Session = Depends(get_db)) -> dict:
    v = _mine(ctx, db)
    d = db.scalar(select(Dispute).where(Dispute.tenant_id == ctx.tenant_id, Dispute.id == dispute_id, Dispute.vendor_id == v.id))
    if d is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    msg, problem = rules.validate_reply(body.get("message"))
    if msg is None:
        raise HTTPException(status_code=422, detail=problem)
    if not rules.can_transition(d.status, "seller_replied"):
        raise HTTPException(status_code=409, detail="You have already replied, or this report is closed.")
    d.status, d.seller_reply, d.replied_at = "seller_replied", msg, utcnow()
    record_audit(db, request, action="dispute.seller_replied", entity_type="dispute", entity_id=d.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    out = _public(d)
    db.commit()
    return out
