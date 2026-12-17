"""Platform back-office reads. Every figure comes from database records; nothing is estimated.

Read access: any platform role. Audit trail: superadmin and security_auditor only.
Changes (suspend, plans) live next to their domains in tenancy/routes.py and billing/routes.py.
"""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.audit.service import record_audit
from app.billing import service as billing
from app.billing.models import Plan, Subscription
from app.catalog.models import Product
from app.core.db import get_db, set_rls_platform_read, utcnow
from app.iam.deps import require_platform_role
from app.iam.models import Membership, User
from app.iam.permissions import PLATFORM_ROLES
from app.tenancy.models import Tenant, TenantDomain
from app.tenancy.resolver import RESERVED_SLUGS
from app.tenancy.routes import SLUG_RE

router = APIRouter(prefix="/admin", tags=["admin"])

any_platform_role = require_platform_role(*sorted(PLATFORM_ROLES))
audit_viewer = require_platform_role("superadmin", "security_auditor")


def _counts():
    products = (
        select(func.count())
        .select_from(Product)
        .where(Product.tenant_id == Tenant.id, Product.status != "archived")
        .correlate(Tenant)
        .scalar_subquery()
    )
    members = (
        select(func.count()).select_from(Membership).where(Membership.tenant_id == Tenant.id).correlate(Tenant).scalar_subquery()
    )
    return products, members


def _filters(q: str | None, status: str | None, plan: str | None) -> list:
    conds = []
    if q:
        needle = q.strip().lower()
        conds.append(
            func.lower(Tenant.name).contains(needle, autoescape=True) | func.lower(Tenant.slug).contains(needle, autoescape=True)
        )
    if status:
        conds.append(Tenant.status == status)
    if plan:
        conds.append(Plan.code == plan)
    return conds


@router.get("/tenants")
def list_tenants(
    q: str | None = Query(default=None, max_length=100),
    status: str | None = Query(default=None, pattern="^(pending|active|suspended|archived)$"),
    plan: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(any_platform_role),
    db: Session = Depends(get_db),
) -> dict:
    set_rls_platform_read(db)  # product counts span shops; the role was checked by the dependency above
    products, members = _counts()
    joins = lambda s: s.outerjoin(Subscription, Subscription.tenant_id == Tenant.id).outerjoin(Plan, Plan.id == Subscription.plan_id)  # noqa: E731
    conds = _filters(q, status, plan)

    total = db.scalar(joins(select(func.count(Tenant.id)).select_from(Tenant)).where(*conds)) or 0
    rows = db.execute(
        joins(
            select(Tenant, Plan.code, Subscription.status, products.label("product_count"), members.label("member_count")).select_from(Tenant)
        )
        .where(*conds)
        .order_by(Tenant.created_at.desc(), Tenant.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "items": [
            {
                "id": str(t.id), "slug": t.slug, "name": t.name, "status": t.status,
                "published": t.published_at is not None, "plan_code": plan_code, "subscription_status": sub_status,
                "product_count": pc, "member_count": mc, "created_at": t.created_at.isoformat(),
            }
            for t, plan_code, sub_status, pc, mc in rows
        ],
        "total": total, "limit": limit, "offset": offset,
    }


@router.get("/tenants/{tenant_id}")
def tenant_detail(
    tenant_id: uuid.UUID,
    _: User = Depends(any_platform_role),
    db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Not found")
    set_rls_platform_read(db)
    products, members = _counts()
    pc, mc = db.execute(select(products, members).select_from(Tenant).where(Tenant.id == tenant_id)).one()
    sub = db.execute(
        select(Subscription, Plan).join(Plan, Plan.id == Subscription.plan_id).where(Subscription.tenant_id == tenant_id)
    ).first()
    domains = db.scalars(select(TenantDomain).where(TenantDomain.tenant_id == tenant_id).order_by(TenantDomain.domain)).all()
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.tenant_id == tenant_id).order_by(AuditEvent.created_at.desc()).limit(20)
    ).all()
    return {
        "id": str(tenant.id), "slug": tenant.slug, "name": tenant.name, "status": tenant.status,
        "business_type": tenant.business_type, "currency": tenant.currency, "timezone": tenant.timezone,
        "published_at": tenant.published_at.isoformat() if tenant.published_at else None,
        "approved_at": tenant.approved_at.isoformat() if tenant.approved_at else None,
        "created_at": tenant.created_at.isoformat(),
        "settings": tenant.settings or {},
        "subscription": None if sub is None else {
            "plan_code": sub[1].code, "status": sub[0].status,
            "trial_ends_at": sub[0].trial_ends_at.isoformat() if sub[0].trial_ends_at else None,
        },
        "product_count": pc, "member_count": mc,
        "domains": [{"domain": d.domain, "verified": d.verified_at is not None} for d in domains],
        "recent_activity": [
            {"action": e.action, "entity_type": e.entity_type, "created_at": e.created_at.isoformat()} for e in events
        ],
    }


@router.get("/audit")
def audit_trail(
    tenant_id: uuid.UUID | None = None,
    action: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(audit_viewer),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(AuditEvent)
    if tenant_id:
        stmt = stmt.where(AuditEvent.tenant_id == tenant_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id).limit(limit).offset(offset)).all()
    return {
        "items": [
            {
                "id": str(e.id), "tenant_id": str(e.tenant_id) if e.tenant_id else None,
                "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
                "action": e.action, "entity_type": e.entity_type, "entity_id": e.entity_id,
                "request_id": e.request_id, "created_at": e.created_at.isoformat(), "meta": e.meta,
            }
            for e in rows
        ],
        "total": total, "limit": limit, "offset": offset,
    }


@router.get("/dashboard")
def dashboard(_: User = Depends(any_platform_role), db: Session = Depends(get_db)) -> dict:
    now = utcnow()
    set_rls_platform_read(db)

    by_status = {s: n for s, n in db.execute(select(Tenant.status, func.count()).group_by(Tenant.status))}
    by_plan = [
        {"plan_code": code, "status": status, "tenants": n}
        for code, status, n in db.execute(
            select(Plan.code, Subscription.status, func.count())
            .join(Subscription, Subscription.plan_id == Plan.id)
            .group_by(Plan.code, Subscription.status)
            .order_by(Plan.code, Subscription.status)
        )
    ]
    # Contracted, not collected: the monthly price of active paid subscriptions. Nothing bills yet.
    contracted_mrr = {
        cur: int(total)
        for cur, total in db.execute(
            select(Plan.currency, func.sum(Plan.price_monthly_minor))
            .join(Subscription, Subscription.plan_id == Plan.id)
            .where(Subscription.status == "active", Plan.price_monthly_minor > 0)
            .group_by(Plan.currency)
        )
    }
    return {
        "generated_at": now.isoformat(),
        "tenants": {
            "total": sum(by_status.values()),
            "by_status": by_status,
            "published": db.scalar(
                select(func.count()).select_from(Tenant).where(Tenant.status == "active", Tenant.published_at.is_not(None))
            ) or 0,
            "new_last_30_days": db.scalar(
                select(func.count()).select_from(Tenant).where(Tenant.created_at >= now - timedelta(days=30))
            ) or 0,
        },
        "subscriptions": {
            "by_plan_and_status": by_plan,
            "trialing": db.scalar(select(func.count()).select_from(Subscription).where(Subscription.status == "trialing")) or 0,
            "trials_ending_within_7_days": db.scalar(
                select(func.count()).select_from(Subscription).where(
                    Subscription.status == "trialing",
                    Subscription.trial_ends_at.is_not(None),
                    Subscription.trial_ends_at <= now + timedelta(days=7),
                )
            ) or 0,
            "contracted_mrr_minor_by_currency": contracted_mrr,
        },
        "usage": {
            "users": db.scalar(select(func.count()).select_from(User)) or 0,
            "products": db.scalar(select(func.count()).select_from(Product).where(Product.status != "archived")) or 0,
        },
        # Metrics the spec asks for that have no data source yet, listed so no one mistakes absence for zero.
        "not_yet_available": [
            "gmv", "arr", "churn", "outstanding_invoices", "billing_payment_success_rate", "payment_callback_failures",
            "ai_usage_and_cost", "background_job_status", "security_events",
        ],
    }


class TenantCreateByStaff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=3, max_length=40)
    owner_email: str = Field(min_length=3, max_length=254)
    business_type: str = Field(default="general", max_length=60)
    plan_code: str | None = Field(default=None, max_length=40)


@router.post("/tenants", status_code=201)
def create_tenant_for_owner(
    body: TenantCreateByStaff, request: Request,
    staff: User = Depends(require_platform_role("superadmin")), db: Session = Depends(get_db),
) -> dict:
    """Superadmin creates a shop for a business that has already registered an account. The shop is approved at once
    (a person at the platform made it) and the named account becomes its owner. No account is created and no password
    is set here: the owner signs in with their own."""
    slug = body.slug.strip().lower()
    if not SLUG_RE.match(slug) or slug in RESERVED_SLUGS:
        raise HTTPException(status_code=422, detail="Invalid or reserved store URL")
    owner = db.scalar(select(User).where(func.lower(User.email) == body.owner_email.strip().lower()))
    if owner is None:
        raise HTTPException(status_code=404, detail="No account with that email. Ask the owner to register first.")
    tenant = Tenant(slug=slug, name=body.name.strip(), business_type=body.business_type, status="active", approved_at=utcnow())
    db.add(tenant)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Store URL already taken")
    db.add(Membership(tenant_id=tenant.id, user_id=owner.id, role_key="owner"))
    if body.plan_code:
        billing.assign_plan(db, tenant.id, body.plan_code)
    else:
        billing.assign_default_plan(db, tenant.id)
    record_audit(db, request, action="tenant.created_by_staff", entity_type="tenant", entity_id=tenant.id, tenant_id=tenant.id,
                 actor_user_id=staff.id, meta={"owner_user_id": str(owner.id), "plan": body.plan_code or "default"})
    out = {"id": str(tenant.id), "slug": tenant.slug, "name": tenant.name, "status": tenant.status, "owner_email": owner.email}
    db.commit()
    return out
