
import uuid
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.netinfo import client_ip
from app.audit.service import record_audit
from app.billing import invoicing, service
from app.billing import overrides as overrides_rules
from app.billing.models import Invoice, Plan, Subscription
from app.payments import callback_auth
from app.core.config import get_settings
from app.core.db import get_db
from app.core.ratelimit import limiter
from app.iam.deps import TenantContext, require_permission, require_platform_role
from app.iam.models import User
from app.payments.daraja import DarajaClient, get_daraja
from app.tenancy.models import Tenant
from app.tenancy.onboarding import KE_PHONE_RE

router = APIRouter(tags=["billing"])


class PlanOut(BaseModel):
    code: str
    name: str
    currency: str
    price_monthly_minor: int
    price_annual_minor: int
    trial_days: int
    limits: dict
    features: dict

    model_config = {"from_attributes": True}


class PlanIn(BaseModel):
    code: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    name: str = Field(min_length=1, max_length=80)
    currency: str = Field(default="KES", min_length=3, max_length=3)
    price_monthly_minor: int = Field(ge=0)
    price_annual_minor: int = Field(ge=0)
    trial_days: int = Field(default=0, ge=0, le=365)
    limits: dict[str, int | None] = Field(default_factory=dict)
    features: dict[str, bool] = Field(default_factory=dict)


class AssignPlanIn(BaseModel):
    plan_code: str
    status: str = "active"


@router.get("/plans", response_model=list[PlanOut])
def list_public_plans(db: Session = Depends(get_db)) -> list[Plan]:
    """Public: feeds the pricing page so prices and features are never hardcoded in the frontend."""
    return list(db.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.price_monthly_minor)))


@router.get("/tenants/{tenant_id}/subscription")
def my_subscription(
    ctx: TenantContext = Depends(require_permission("billing:read")),
    db: Session = Depends(get_db),
) -> dict:
    ent = service.get_entitlements(db, ctx.tenant_id)
    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == ctx.tenant_id))
    return {
        "plan_code": ent.plan_code, "status": ent.status, "limits": ent.limits, "features": ent.features,
        "trial_ends_at": sub.trial_ends_at.isoformat() if sub and sub.trial_ends_at else None,
        "current_period_end": sub.current_period_end.isoformat() if sub and sub.current_period_end else None,
    }


admin_router = APIRouter(prefix="/admin", tags=["admin"])


@admin_router.post("/plans", response_model=PlanOut, status_code=201)
def create_plan(
    body: PlanIn,
    request: Request,
    admin: User = Depends(require_platform_role("superadmin", "billing_admin")),
    db: Session = Depends(get_db),
) -> Plan:
    plan = Plan(**body.model_dump())
    db.add(plan)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Plan code already exists")
    record_audit(db, request, action="plan.created", entity_type="plan", entity_id=plan.id, actor_user_id=admin.id)
    db.commit()
    return plan


@admin_router.put("/tenants/{tenant_id}/plan")
def assign_tenant_plan(
    tenant_id: uuid.UUID,
    body: AssignPlanIn,
    request: Request,
    admin: User = Depends(require_platform_role("superadmin", "billing_admin")),
    db: Session = Depends(get_db),
) -> dict:
    if body.status not in ("trialing", "active", "past_due", "cancelled"):
        raise HTTPException(status_code=422, detail="Invalid status")
    if db.get(Tenant, tenant_id) is None:
        raise HTTPException(status_code=404, detail="Not found")
    sub = service.assign_plan(db, tenant_id, body.plan_code, body.status)
    record_audit(
        db, request, action="subscription.assigned", entity_type="subscription", entity_id=sub.id,
        tenant_id=tenant_id, actor_user_id=admin.id, meta={"plan": body.plan_code, "status": body.status},
    )
    db.commit()
    return {"tenant_id": str(tenant_id), "plan_code": body.plan_code, "status": body.status}


@admin_router.get("/tenants/{tenant_id}/overrides")
def get_overrides(
    tenant_id: uuid.UUID, _: User = Depends(require_platform_role("superadmin", "billing_admin")), db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Not found")
    ent = service.get_entitlements(db, tenant_id)
    return {"overrides": (tenant.settings or {}).get("entitlement_overrides") or {"features": {}, "limits": {}},
            "effective": {"plan_code": ent.plan_code, "features": ent.features, "limits": ent.limits}}


@admin_router.put("/tenants/{tenant_id}/overrides")
def set_overrides(
    tenant_id: uuid.UUID, body: dict, request: Request,
    admin: User = Depends(require_platform_role("superadmin")), db: Session = Depends(get_db),
) -> dict:
    """Replaces this shop's overrides. An empty body clears them and the shop follows its plan again."""
    clean, errs = overrides_rules.validate(body)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": errs})
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Not found")
    settings = dict(tenant.settings or {})
    if clean["features"] or clean["limits"]:
        settings["entitlement_overrides"] = clean
    else:
        settings.pop("entitlement_overrides", None)
    tenant.settings = settings  # reassigned so the JSON change is saved
    record_audit(db, request, action="subscription.overrides_set", entity_type="tenant", entity_id=tenant_id, tenant_id=tenant_id,
                 actor_user_id=admin.id, meta=clean)
    db.commit()
    ent = service.get_entitlements(db, tenant_id)
    return {"overrides": clean, "effective": {"plan_code": ent.plan_code, "features": ent.features, "limits": ent.limits}}


# ---------- invoices paid by M-Pesa ----------

class InvoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_code: str = Field(max_length=40)
    cycle: Literal["monthly", "annual"] = "monthly"


class InvoicePayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        m = KE_PHONE_RE.match(v.replace(" ", "").replace("-", ""))
        if not m:
            raise ValueError("enter a Kenyan mobile number such as 0712345678")
        return "254" + m.group(1)


class ResolveInvoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm", "reject"]
    receipt: str | None = Field(default=None, max_length=32)


def _invoice_out(i: Invoice) -> dict:
    return {
        "id": str(i.id), "plan_id": str(i.plan_id), "cycle": i.cycle, "amount_minor": i.amount_minor, "currency": i.currency,
        "status": i.status, "mpesa_receipt": i.mpesa_receipt, "created_at": i.created_at.isoformat(),
        "paid_at": i.paid_at.isoformat() if i.paid_at else None,
    }


def _tenant_invoice(db: Session, tenant_id: uuid.UUID, invoice_id: uuid.UUID, *, lock: bool = False) -> Invoice:
    stmt = select(Invoice).where(Invoice.tenant_id == tenant_id, Invoice.id == invoice_id)
    inv = db.scalar(stmt.with_for_update() if lock else stmt)
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return inv


@router.post("/tenants/{tenant_id}/billing/invoices", status_code=201)
def create_invoice(body: InvoiceIn, request: Request, ctx: TenantContext = Depends(require_permission("billing:write")), db: Session = Depends(get_db)) -> dict:
    inv = invoicing.create_invoice(db, ctx.tenant, body.plan_code, body.cycle)
    record_audit(db, request, action="invoice.created", entity_type="invoice", entity_id=inv.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"plan": body.plan_code, "cycle": body.cycle})
    db.commit()
    return _invoice_out(inv)


@router.get("/tenants/{tenant_id}/billing/invoices")
def list_invoices(ctx: TenantContext = Depends(require_permission("billing:read")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Invoice).where(Invoice.tenant_id == ctx.tenant_id).order_by(Invoice.created_at.desc()))
    return [_invoice_out(i) for i in rows]


@router.post("/tenants/{tenant_id}/billing/invoices/{invoice_id}/pay", status_code=202)
def pay_invoice(
    invoice_id: uuid.UUID, body: InvoicePayIn, request: Request,
    ctx: TenantContext = Depends(require_permission("billing:write")), db: Session = Depends(get_db),
    daraja: DarajaClient = Depends(get_daraja),
) -> dict:
    client = client_ip(request)
    if not limiter.allow(f"invpay:{ctx.tenant_id}:{client}", 5, 60):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a minute.")
    inv = _tenant_invoice(db, ctx.tenant_id, invoice_id, lock=True)
    invoicing.start_payment(db, inv, phone=body.phone, daraja=daraja, settings=get_settings())
    record_audit(db, request, action="invoice.payment_started", entity_type="invoice", entity_id=inv.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"status": "pending", "message": "Check your phone and enter your M-Pesa PIN."}


@router.post("/billing/mpesa/callback/{secret}")
def invoice_callback(secret: str, request: Request, payload: dict = Body(...), db: Session = Depends(get_db)) -> dict:
    """Called by Safaricom. Same trust model as the order callback: a secret in the path, and the body is only
    believed where it matches our own record of the invoice."""
    settings = get_settings()
    if not callback_auth.secret_ok(settings.mpesa_callback_secret, "platform-billing", secret):
        raise HTTPException(status_code=404, detail="Not found")
    if not callback_auth.ip_allowed(client_ip(request), settings.mpesa_callback_allowed_ips):
        raise HTTPException(status_code=404, detail="Not found")
    outcome = invoicing.handle_callback(db, payload)
    if outcome == "needs_review":
        record_audit(db, request, action="invoice.needs_review", entity_type="invoice", entity_id=None, meta={"outcome": outcome})
    db.commit()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@admin_router.get("/invoices")
def admin_invoices(
    status: str | None = Query(default=None, pattern="^(open|pending|review|paid|void)$"),
    admin: User = Depends(require_platform_role("superadmin", "billing_admin")), db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(Invoice).order_by(Invoice.created_at.desc()).limit(200)
    if status:
        stmt = stmt.where(Invoice.status == status)
    return [{**_invoice_out(i), "tenant_id": str(i.tenant_id)} for i in db.scalars(stmt)]


@admin_router.post("/invoices/{invoice_id}/resolve")
def admin_resolve_invoice(
    invoice_id: uuid.UUID, body: ResolveInvoiceIn, request: Request,
    admin: User = Depends(require_platform_role("superadmin", "billing_admin")), db: Session = Depends(get_db),
) -> dict:
    inv = db.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    outcome = invoicing.resolve_invoice(db, inv, action=body.action, receipt=body.receipt)
    record_audit(db, request, action=f"invoice.{outcome}", entity_type="invoice", entity_id=inv.id, tenant_id=inv.tenant_id, actor_user_id=admin.id)
    db.commit()
    return {"outcome": outcome, "status": inv.status}
