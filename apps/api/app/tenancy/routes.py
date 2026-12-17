import re
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.billing import service as billing
from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, get_current_user, require_permission, require_platform_role
from app.iam.models import Membership, User
from app.iam.permissions import TENANT_ROLES
from app.tenancy.models import Tenant, TenantDomain
from app.tenancy.resolver import RESERVED_SLUGS, normalize_host

router = APIRouter(tags=["tenants"])

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")


class TenantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str
    business_type: str = Field(default="general", max_length=60)
    currency: str = Field(default="KES", min_length=3, max_length=3)
    plan_code: str | None = None  # defaults to the starter plan


class TenantOut(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    status: str
    role_key: str | None = None


class MemberIn(BaseModel):
    email: str
    role_key: str


class DomainIn(BaseModel):
    domain: str


class StatusIn(BaseModel):
    status: str


@router.post("/tenants", response_model=TenantOut, status_code=201)
def create_tenant(
    body: TenantCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantOut:
    slug = body.slug.lower()
    if not SLUG_RE.match(slug) or slug in RESERVED_SLUGS:
        raise HTTPException(status_code=422, detail="Invalid or reserved store URL")
    chosen_plan = billing.check_signup_plan(db, body.plan_code) if body.plan_code else None
    tenant = Tenant(
        slug=slug,
        name=body.name.strip(),
        business_type=body.business_type,
        currency=body.currency.upper(),
        status="active",
        approved_at=None if get_settings().require_tenant_approval else utcnow(),
    )
    db.add(tenant)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Store URL already taken")
    db.add(Membership(tenant_id=tenant.id, user_id=user.id, role_key="owner"))
    if chosen_plan is not None:
        billing.start_subscription(db, tenant.id, chosen_plan)
    else:
        billing.assign_default_plan(db, tenant.id)
    record_audit(
        db, request, action="tenant.created", entity_type="tenant", entity_id=tenant.id,
        tenant_id=tenant.id, actor_user_id=user.id,
    )
    db.commit()
    return TenantOut(id=tenant.id, slug=tenant.slug, name=tenant.name, status=tenant.status, role_key="owner")


@router.get("/tenants", response_model=list[TenantOut])
def my_tenants(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[TenantOut]:
    rows = db.execute(
        select(Tenant, Membership.role_key)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Membership.user_id == user.id)
        .order_by(Tenant.name)
    ).all()
    return [TenantOut(id=t.id, slug=t.slug, name=t.name, status=t.status, role_key=r) for t, r in rows]


@router.post("/tenants/{tenant_id}/members", status_code=201)
def add_member(
    body: MemberIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("staff:write")),
    db: Session = Depends(get_db),
) -> dict:
    if body.role_key not in TENANT_ROLES or body.role_key in ("owner", "vendor"):  # sellers are linked from the Marketplace sellers screen
        raise HTTPException(status_code=422, detail="Unknown or non-assignable role")
    billing.enforce_staff_limit(db, ctx.tenant_id)
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    db.add(Membership(tenant_id=ctx.tenant_id, user_id=target.id, role_key=body.role_key))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="User is already a member")
    record_audit(
        db, request, action="member.added", entity_type="membership", entity_id=target.id,
        tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"role_key": body.role_key},
    )
    db.commit()
    return {"user_id": str(target.id), "role_key": body.role_key}


@router.post("/tenants/{tenant_id}/domains", status_code=201)
def add_domain(
    body: DomainIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("domains:write")),
    db: Session = Depends(get_db),
) -> dict:
    billing.require_feature(db, ctx.tenant_id, "custom_domain")
    domain = normalize_host(body.domain)
    if not DOMAIN_RE.match(domain):
        raise HTTPException(status_code=422, detail="Invalid domain")
    record = TenantDomain(tenant_id=ctx.tenant_id, domain=domain, verification_token=secrets.token_urlsafe(24))
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Domain is already registered")
    record_audit(
        db, request, action="domain.added", entity_type="domain", entity_id=record.id,
        tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id,
    )
    db.commit()
    # The domain does NOT resolve until ownership is verified (DNS TXT check: not yet implemented).
    return {"domain": domain, "verified": False, "txt_record_name": f"_verify.{domain}", "txt_record_value": record.verification_token}


admin_router = APIRouter(prefix="/admin", tags=["admin"])


@admin_router.patch("/tenants/{tenant_id}/status")
def set_tenant_status(
    tenant_id: uuid.UUID,
    body: StatusIn,
    request: Request,
    admin: User = Depends(require_platform_role("superadmin", "platform_ops")),
    db: Session = Depends(get_db),
) -> dict:
    if body.status not in ("active", "suspended", "archived"):
        raise HTTPException(status_code=422, detail="Invalid status")
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Not found")
    previous = tenant.status
    tenant.status = body.status
    record_audit(
        db, request, action="tenant.status_changed", entity_type="tenant", entity_id=tenant.id,
        tenant_id=tenant.id, actor_user_id=admin.id, meta={"from": previous, "to": body.status},
    )
    db.commit()
    return {"id": str(tenant.id), "status": tenant.status}


@admin_router.post("/tenants/{tenant_id}/approve")
def approve_tenant(
    tenant_id: uuid.UUID, request: Request,
    admin: User = Depends(require_platform_role("superadmin", "platform_ops")), db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Not found")
    if tenant.approved_at is None:
        tenant.approved_at = utcnow()
        record_audit(db, request, action="tenant.approved", entity_type="tenant", entity_id=tenant.id, tenant_id=tenant.id, actor_user_id=admin.id)
    db.commit()
    return {"id": str(tenant.id), "approved": True}


@admin_router.post("/tenants/{tenant_id}/revoke-approval")
def revoke_tenant_approval(
    tenant_id: uuid.UUID, request: Request,
    admin: User = Depends(require_platform_role("superadmin", "platform_ops")), db: Session = Depends(get_db),
) -> dict:
    """Withdraws approval and takes the store off the public web until it is approved again."""
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Not found")
    if tenant.approved_at is not None or tenant.published_at is not None:
        tenant.approved_at = None
        tenant.published_at = None
        record_audit(db, request, action="tenant.approval_revoked", entity_type="tenant", entity_id=tenant.id, tenant_id=tenant.id, actor_user_id=admin.id)
    db.commit()
    return {"id": str(tenant.id), "approved": False}
