import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.billing.service import get_entitlements
from app.catalog.models import Product
from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.tenancy.models import ONBOARDING_STEPS, Tenant, TenantOnboarding

router = APIRouter(tags=["onboarding"])

SUPPORTED_CURRENCIES = ("KES", "USD", "UGX", "TZS")
KE_PHONE_RE = re.compile(r"^(?:\+?254|0)([71]\d{8})$")


class ProfileIn(BaseModel):
    business_type: str = Field(min_length=2, max_length=60)
    currency: str = "KES"
    timezone: str = "Africa/Nairobi"
    contact_email: EmailStr
    contact_phone: str
    county: str = Field(min_length=2, max_length=60)
    town: str | None = Field(default=None, max_length=60)
    tax_rate_bps: int = Field(default=0, ge=0, le=10000)  # basis points: 16% = 1600
    # Flat fee added to orders that are delivered. Omit to leave the saved value unchanged.
    delivery_fee_minor: int | None = Field(default=None, ge=0, le=100_000_000)

    @field_validator("currency")
    @classmethod
    def _currency(cls, v: str) -> str:
        v = v.upper()
        if v not in SUPPORTED_CURRENCIES:
            raise ValueError(f"currency must be one of {', '.join(SUPPORTED_CURRENCIES)}")
        return v

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("unknown timezone")
        return v

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        m = KE_PHONE_RE.match(v.replace(" ", "").replace("-", ""))
        if not m:
            raise ValueError("enter a Kenyan mobile number such as 0712345678 or +254712345678")
        return "254" + m.group(1)  # stored in the 2547XXXXXXXX form Daraja expects


class StepIn(BaseModel):
    step: str


def _checklist(db: Session, tenant: Tenant) -> list[dict]:
    s = tenant.settings or {}
    ent = get_entitlements(db, tenant.id)
    published_products = db.scalar(
        select(func.count()).select_from(Product).where(Product.tenant_id == tenant.id, Product.status == "published")
    ) or 0
    return [
        {"key": "profile", "label": "Business details and contact information", "required": True,
         "done": bool(s.get("contact_email") and s.get("contact_phone") and s.get("county"))},
        {"key": "plan", "label": "Subscription plan selected", "required": True,
         "done": ent.status in ("active", "trialing")},
        {"key": "products", "label": "At least one published product", "required": True,
         "done": published_products > 0},
        {"key": "approval", "label": "Approved by the platform", "required": get_settings().require_tenant_approval,
         "done": tenant.approved_at is not None},
    ]


def _state(db: Session, tenant: Tenant) -> dict:
    row = db.get(TenantOnboarding, tenant.id)
    checklist = _checklist(db, tenant)
    return {
        "current_step": row.current_step if row else ONBOARDING_STEPS[0],
        "steps": list(ONBOARDING_STEPS),
        "checklist": checklist,
        "ready_to_publish": all(c["done"] for c in checklist if c["required"]),
        "published": tenant.published_at is not None,
        "published_at": tenant.published_at.isoformat() if tenant.published_at else None,
    }


@router.get("/tenants/{tenant_id}/onboarding")
def get_onboarding(
    ctx: TenantContext = Depends(require_permission("settings:read")),
    db: Session = Depends(get_db),
) -> dict:
    return _state(db, ctx.tenant)


@router.put("/tenants/{tenant_id}/onboarding/profile")
def save_profile(
    body: ProfileIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("settings:write")),
    db: Session = Depends(get_db),
) -> dict:
    tenant = ctx.tenant
    tenant.business_type = body.business_type
    tenant.currency = body.currency
    tenant.timezone = body.timezone
    # Assign a new dict so SQLAlchemy sees the JSON column as changed.
    tenant.settings = {
        **(tenant.settings or {}),
        "contact_email": body.contact_email.lower(),
        "contact_phone": body.contact_phone,
        "county": body.county.strip(),
        "town": body.town.strip() if body.town else None,
        "tax_rate_bps": body.tax_rate_bps,
    }
    if body.delivery_fee_minor is not None:
        tenant.settings = {**tenant.settings, "delivery_fee_minor": body.delivery_fee_minor}
    record_audit(db, request, action="tenant.profile_updated", entity_type="tenant", entity_id=tenant.id,
                 tenant_id=tenant.id, actor_user_id=ctx.user.id)
    db.commit()
    return _state(db, tenant)


@router.put("/tenants/{tenant_id}/onboarding/step")
def save_step(
    body: StepIn,
    ctx: TenantContext = Depends(require_permission("settings:write")),
    db: Session = Depends(get_db),
) -> dict:
    """Remembers where the owner stopped so they can resume later."""
    if body.step not in ONBOARDING_STEPS:
        raise HTTPException(status_code=422, detail=f"step must be one of {', '.join(ONBOARDING_STEPS)}")
    row = db.get(TenantOnboarding, ctx.tenant_id)
    if row is None:
        db.add(TenantOnboarding(tenant_id=ctx.tenant_id, current_step=body.step))
    else:
        row.current_step = body.step
    db.commit()
    return _state(db, ctx.tenant)


@router.post("/tenants/{tenant_id}/publish")
def publish_store(
    request: Request,
    ctx: TenantContext = Depends(require_permission("settings:write")),
    db: Session = Depends(get_db),
) -> dict:
    state = _state(db, ctx.tenant)
    if not state["ready_to_publish"]:
        missing = [c["key"] for c in state["checklist"] if c["required"] and not c["done"]]
        raise HTTPException(status_code=409, detail={"code": "not_ready", "missing": missing})
    if ctx.tenant.published_at is None:
        ctx.tenant.published_at = utcnow()
        record_audit(db, request, action="tenant.published", entity_type="tenant", entity_id=ctx.tenant_id,
                     tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
        db.commit()
    return _state(db, ctx.tenant)


@router.post("/tenants/{tenant_id}/unpublish")
def unpublish_store(
    request: Request,
    ctx: TenantContext = Depends(require_permission("settings:write")),
    db: Session = Depends(get_db),
) -> dict:
    if ctx.tenant.published_at is not None:
        ctx.tenant.published_at = None
        record_audit(db, request, action="tenant.unpublished", entity_type="tenant", entity_id=ctx.tenant_id,
                     tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
        db.commit()
    return _state(db, ctx.tenant)
