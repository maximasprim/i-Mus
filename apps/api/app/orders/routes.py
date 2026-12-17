import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.netinfo import client_ip
from app.audit.service import record_audit
from app.notifications import links, templates
from app.notifications import service as outbox
from app.core import pdf_docs
from app.controls import service as controls
from app.core.db import get_db, set_rls_tenant
from app.core.ratelimit import limiter
from app.iam.deps import TenantContext, require_permission
from app.marketplace import service as marketplace_service
from app.orders import service
from app.orders.models import Order, OrderEvent, OrderItem
from app.shipments.routes import for_order as shipments_for_order, public_out as shipment_public
from app.orders.state import STATES
from app.shoppers.models import ShopperAccount
from app.shoppers.service import optional_shopper
from app.tenancy.models import Tenant
from app.tenancy.onboarding import KE_PHONE_RE
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["orders"])

CHECKOUT_LIMIT = 10  # requests per client address per minute


class CheckoutItem(BaseModel):
    # extra="forbid": a client that sends its own price or total is rejected rather than ignored.
    model_config = ConfigDict(extra="forbid")
    product_slug: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=1000)
    options: dict[str, str] | None = Field(default=None, max_length=3)  # the shopper's size/colour choice


class DeliveryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["pickup", "delivery"]
    county: str | None = Field(default=None, max_length=60)
    town: str | None = Field(default=None, max_length=60)
    address_line: str | None = Field(default=None, max_length=200)
    instructions: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _need_address_for_delivery(self) -> "DeliveryIn":
        if self.method == "delivery" and not (self.county and self.address_line):
            raise ValueError("county and address_line are required for delivery")
        return self


class CheckoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CheckoutItem] = Field(min_length=1, max_length=50)
    customer_name: str = Field(min_length=1, max_length=120)
    customer_phone: str
    customer_email: EmailStr | None = None
    delivery: DeliveryIn
    promo_code: str | None = Field(default=None, max_length=40)

    @field_validator("customer_phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        m = KE_PHONE_RE.match(v.replace(" ", "").replace("-", ""))
        if not m:
            raise ValueError("enter a Kenyan mobile number such as 0712345678")
        return "254" + m.group(1)


class TransitionIn(BaseModel):
    to: str
    note: str | None = Field(default=None, max_length=200)


def _items(db: Session, order: Order) -> list[dict]:
    rows = db.scalars(select(OrderItem).where(OrderItem.tenant_id == order.tenant_id, OrderItem.order_id == order.id).order_by(OrderItem.product_name))
    return [
        {"product_id": str(i.product_id), "variant_id": str(i.variant_id) if i.variant_id else None, "variant_label": i.variant_label, "name": i.product_name, "sku": i.sku, "unit_price_minor": i.unit_price_minor,
         "quantity": i.quantity, "line_total_minor": i.line_total_minor}
        for i in rows
    ]


def _totals(o: Order) -> dict:
    return {"currency": o.currency, "subtotal_minor": o.subtotal_minor, "discount_minor": o.discount_minor, "promotion_code": o.promotion_code, "tax_minor": o.tax_minor, "delivery_fee_minor": o.delivery_fee_minor, "total_minor": o.total_minor}


# ---------- public storefront ----------

@router.post("/storefront/checkout", status_code=201)
def checkout(
    body: CheckoutIn,
    request: Request,
    tenant: Tenant = Depends(storefront_tenant),
    shopper: ShopperAccount | None = Depends(optional_shopper),
    db: Session = Depends(get_db),
) -> dict:
    controls.maintenance_problem(db)
    client = client_ip(request)
    if not limiter.allow(f"checkout:{tenant.id}:{client}", CHECKOUT_LIMIT, 60):
        raise HTTPException(status_code=429, detail="Too many checkout attempts. Please wait a minute and try again.")
    set_rls_tenant(db, tenant.id)  # tenant verified from the hostname; scopes every row this request touches

    order, token = service.create_order(
        db, tenant,
        items=[(i.product_slug, i.quantity, i.options) for i in body.items],
        customer_name=body.customer_name.strip(), customer_phone=body.customer_phone,
        customer_email=body.customer_email.lower() if body.customer_email else None,
        delivery=body.delivery.model_dump(), promo_code=body.promo_code,
    )
    if shopper is not None:
        order.shopper_id = shopper.id  # signed in: the order shows up under My orders
    marketplace_service.allocate_order(db, order)  # one part per seller on the order (nothing happens for shop-only orders)
    if order.customer_email:  # queued in the same transaction; the worker sends it, so a mail outage never blocks checkout
        subject, text = templates.order_received(tenant.name, order.number, links.money(order.total_minor, order.currency), f"{links.shop_url(tenant.slug, f'/orders/{order.number}')}\nTracking code: {token}")
        outbox.queue_email(db, order.customer_email, subject, text)
    record_audit(db, request, action="order.placed", entity_type="order", entity_id=order.id, tenant_id=tenant.id, meta={"number": order.number})
    db.commit()
    return {
        "order_number": order.number, "status": order.status, **_totals(order), "items": _items(db, order),
        # Shown once. The shopper needs it to look the order up; it is stored only as a hash.
        "tracking_token": token,
        "message": "Order received. Payment is not available yet; the shop will contact you.",
    }


@router.get("/storefront/orders/{number}")
def track_order(
    number: int,
    x_order_token: str = Header(default="", max_length=128),
    tenant: Tenant = Depends(storefront_tenant),
    db: Session = Depends(get_db),
) -> dict:
    set_rls_tenant(db, tenant.id)
    order = db.scalar(select(Order).where(Order.tenant_id == tenant.id, Order.number == number))
    # Same answer for "no such order" and "wrong token" so order numbers cannot be probed.
    if order is None or not x_order_token or not service.token_matches(order, x_order_token):
        raise HTTPException(status_code=404, detail="Order not found")
    return {"order_number": order.number, "status": order.status, **_totals(order), "items": _items(db, order), "created_at": order.created_at.isoformat(),
            "shipments": [shipment_public(s) for s in shipments_for_order(db, tenant.id, order.id)]}


# ---------- staff ----------

@router.get("/tenants/{tenant_id}/orders")
def list_orders(
    status: str | None = Query(default=None, max_length=30),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission("orders:read")),
    db: Session = Depends(get_db),
) -> dict:
    if status is not None and status not in STATES:
        raise HTTPException(status_code=422, detail="Unknown status")
    stmt = select(Order).where(Order.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(Order.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Order.number.desc()).limit(limit).offset(offset)).all()
    return {
        "items": [
            {"id": str(o.id), "number": o.number, "status": o.status, "customer_name": o.customer_name, "customer_phone": o.customer_phone,
             **_totals(o), "created_at": o.created_at.isoformat()}
            for o in rows
        ],
        "total": total, "limit": limit, "offset": offset,
    }


def _owned_order(db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID, *, lock: bool = False) -> Order:
    stmt = select(Order).where(Order.tenant_id == tenant_id, Order.id == order_id)
    if lock:  # SELECT ... FOR UPDATE on Postgres: a second simultaneous change waits, then sees the new status
        stmt = stmt.with_for_update()
    order = db.scalar(stmt)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.get("/tenants/{tenant_id}/orders/{order_id}")
def get_order(
    order_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission("orders:read")),
    db: Session = Depends(get_db),
) -> dict:
    o = _owned_order(db, ctx.tenant_id, order_id)
    history = db.scalars(select(OrderEvent).where(OrderEvent.tenant_id == ctx.tenant_id, OrderEvent.order_id == o.id).order_by(OrderEvent.created_at, OrderEvent.id))
    return {
        "id": str(o.id), "number": o.number, "status": o.status, "customer_name": o.customer_name, "customer_phone": o.customer_phone,
        "customer_email": o.customer_email, "delivery": o.delivery, **_totals(o), "items": _items(db, o), "created_at": o.created_at.isoformat(),
        "history": [{"from": e.from_status, "to": e.to_status, "note": e.note, "at": e.created_at.isoformat()} for e in history],
    }


@router.get("/tenants/{tenant_id}/orders/{order_id}/receipt.pdf")
def order_receipt(
    order_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission("orders:read")),
    db: Session = Depends(get_db),
) -> Response:
    """A printable receipt for the shop to give or send to the customer."""
    o = _owned_order(db, ctx.tenant_id, order_id)
    order = {"number": o.number, "status": o.status, "customer_name": o.customer_name, "customer_phone": o.customer_phone, "delivery": o.delivery,
             **_totals(o), "items": _items(db, o), "created_at": o.created_at.isoformat()}
    st = ctx.tenant.settings or {}
    contact = {"email": st.get("contact_email"), "phone": st.get("contact_phone"), "town": st.get("town"), "county": st.get("county")}
    body = pdf_docs.receipt_pdf(ctx.tenant.name, contact, order)
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="receipt-{o.number}.pdf"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.post("/tenants/{tenant_id}/orders/{order_id}/transition")
def transition_order(
    order_id: uuid.UUID,
    body: TransitionIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("orders:write")),
    db: Session = Depends(get_db),
) -> dict:
    order = _owned_order(db, ctx.tenant_id, order_id, lock=True)
    previous = order.status
    try:
        service.transition(db, order, body.to, actor_user_id=ctx.user.id, note=body.note)
    except service.InvalidTransition as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    record_audit(
        db, request, action="order.status_changed", entity_type="order", entity_id=order.id, tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id, meta={"from": previous, "to": body.to},
    )
    db.commit()
    return {"id": str(order.id), "number": order.number, "status": order.status}
