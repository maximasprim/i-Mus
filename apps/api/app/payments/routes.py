import uuid

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.netinfo import client_ip
from app.audit.service import record_audit
from app.core.config import get_settings
from app.core.db import get_db, set_rls_tenant
from app.core.ratelimit import limiter
from app.iam.deps import TenantContext, require_permission
from app.orders import service as orders
from app.orders.models import Order
from app.payments import callback_auth, service
from app.payments.daraja import DarajaClient, get_daraja
from app.payments.models import PaymentAttempt, Refund
from app.tenancy.models import Tenant
from app.tenancy.onboarding import KE_PHONE_RE
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["payments"])
PAY_LIMIT = 5  # prompts per order+client per minute


class PayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str | None = None  # defaults to the number on the order

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        m = KE_PHONE_RE.match(v.replace(" ", "").replace("-", ""))
        if not m:
            raise ValueError("enter a Kenyan mobile number such as 0712345678")
        return "254" + m.group(1)


@router.post("/storefront/orders/{number}/pay", status_code=202)
def pay(
    number: int,
    body: PayIn,
    request: Request,
    x_order_token: str = Header(default="", max_length=128),
    tenant: Tenant = Depends(storefront_tenant),
    db: Session = Depends(get_db),
    daraja: DarajaClient = Depends(get_daraja),
) -> dict:
    client = client_ip(request)
    if not limiter.allow(f"pay:{tenant.id}:{number}:{client}", PAY_LIMIT, 60):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a minute.")
    set_rls_tenant(db, tenant.id)
    order = db.scalar(select(Order).where(Order.tenant_id == tenant.id, Order.number == number).with_for_update())
    if order is None or not x_order_token or not orders.token_matches(order, x_order_token):
        raise HTTPException(status_code=404, detail="Order not found")
    attempt = service.start_payment(db, order, phone=body.phone or order.customer_phone, daraja=daraja, settings=get_settings())
    record_audit(db, request, action="payment.initiated", entity_type="order", entity_id=order.id, tenant_id=tenant.id, meta={"attempt": str(attempt.id)})
    db.commit()
    return {"status": "pending", "message": "Check your phone and enter your M-Pesa PIN. This page will update when payment is confirmed."}


@router.post("/payments/mpesa/callback/{tenant_id}/{secret}")
def mpesa_callback(tenant_id: uuid.UUID, secret: str, request: Request, payload: dict = Body(...), db: Session = Depends(get_db)) -> dict:
    """Called by Safaricom, not by a person. Daraja does not sign callbacks, so the URL carries a per-shop secret
    (derived from the master secret), the caller's address is checked when an allowlist is set, and the body is then
    only trusted for what we can check against our own record of the attempt."""
    settings = get_settings()
    if not callback_auth.secret_ok(settings.mpesa_callback_secret, tenant_id, secret):
        raise HTTPException(status_code=404, detail="Not found")
    if not callback_auth.ip_allowed(client_ip(request), settings.mpesa_callback_allowed_ips):
        raise HTTPException(status_code=404, detail="Not found")
    set_rls_tenant(db, tenant_id)
    outcome = service.handle_callback(db, tenant_id, payload)
    if outcome in ("needs_review", "paid_order_not_open"):
        record_audit(db, request, action=f"payment.{outcome}", entity_type="tenant", entity_id=tenant_id, tenant_id=tenant_id, meta={"outcome": outcome})
    db.commit()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.get("/tenants/{tenant_id}/orders/{order_id}/payments")
def list_payments(order_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(PaymentAttempt).where(PaymentAttempt.tenant_id == ctx.tenant_id, PaymentAttempt.order_id == order_id).order_by(PaymentAttempt.created_at))
    return [
        {"id": str(p.id), "status": p.status, "amount_minor": p.amount_minor, "currency": p.currency, "phone": p.phone,
         "mpesa_receipt": p.mpesa_receipt, "result_code": p.result_code, "result_desc": p.result_desc, "created_at": p.created_at.isoformat()}
        for p in rows
    ]


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_minor: int = Field(gt=0, le=100_000_000)
    mpesa_reference: str = Field(min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=300)
    # True only when the goods physically came back. A refund of money alone never moves stock.
    restock: bool = False


class ResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm", "reject"]
    receipt: str | None = Field(default=None, max_length=32)


def _locked_order(db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    order = db.scalar(select(Order).where(Order.tenant_id == tenant_id, Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.get("/tenants/{tenant_id}/orders/{order_id}/money")
def order_money(order_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db)) -> dict:
    if db.scalar(select(Order.id).where(Order.tenant_id == ctx.tenant_id, Order.id == order_id)) is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return service.order_money(db, ctx.tenant_id, order_id)


@router.get("/tenants/{tenant_id}/orders/{order_id}/refunds")
def list_refunds(order_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Refund).where(Refund.tenant_id == ctx.tenant_id, Refund.order_id == order_id).order_by(Refund.created_at))
    return [
        {"id": str(r.id), "amount_minor": r.amount_minor, "currency": r.currency, "mpesa_reference": r.mpesa_reference,
         "reason": r.reason, "created_at": r.created_at.isoformat()}
        for r in rows
    ]


@router.post("/tenants/{tenant_id}/orders/{order_id}/refunds", status_code=201)
def create_refund(
    order_id: uuid.UUID, body: RefundIn, request: Request,
    ctx: TenantContext = Depends(require_permission("refunds:write")), db: Session = Depends(get_db),
) -> dict:
    order = _locked_order(db, ctx.tenant_id, order_id)
    try:
        refund = service.record_refund(db, order, amount_minor=body.amount_minor, reference=body.mpesa_reference, reason=body.reason, user_id=ctx.user.id, restock=body.restock)
    except orders.InvalidTransition as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    record_audit(db, request, action="refund.recorded", entity_type="order", entity_id=order.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"refund": str(refund.id), "amount_minor": body.amount_minor})
    db.commit()
    return {"id": str(refund.id), "order_status": order.status, **service.order_money(db, ctx.tenant_id, order.id)}


@router.post("/tenants/{tenant_id}/orders/{order_id}/payments/{attempt_id}/resolve")
def resolve_payment(
    order_id: uuid.UUID, attempt_id: uuid.UUID, body: ResolveIn, request: Request,
    ctx: TenantContext = Depends(require_permission("refunds:write")), db: Session = Depends(get_db),
) -> dict:
    order = _locked_order(db, ctx.tenant_id, order_id)
    attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.tenant_id == ctx.tenant_id, PaymentAttempt.order_id == order_id, PaymentAttempt.id == attempt_id).with_for_update())
    if attempt is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    outcome = service.resolve_review(db, order, attempt, action=body.action, receipt=body.receipt, user_id=ctx.user.id)
    record_audit(db, request, action=f"payment.{outcome}", entity_type="order", entity_id=order.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"attempt": str(attempt.id)})
    db.commit()
    return {"outcome": outcome, "order_status": order.status}
