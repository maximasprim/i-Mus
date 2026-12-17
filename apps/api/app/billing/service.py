"""Entitlements: what a tenant's plan allows. Enforced on the server, never in the UI."""

import uuid
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.billing import overrides as plan_overrides
from app.billing.models import Plan, Subscription
from app.billing.seed import DEFAULT_PLAN_CODE
from app.catalog.models import Product
from app.iam.models import Membership
from app.tenancy.models import Tenant

# Used only when a tenant has no subscription row (should not happen; fails safe to the smallest plan).
FALLBACK_LIMITS = {"max_products": 25, "max_staff": 1}


@dataclass(frozen=True)
class Entitlements:
    plan_code: str
    status: str
    limits: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict)

    def limit(self, key: str) -> int | None:
        return self.limits.get(key)  # None means unlimited

    def allows(self, feature: str) -> bool:
        return bool(self.features.get(feature))


def get_entitlements(db: Session, tenant_id: uuid.UUID) -> Entitlements:
    row = db.execute(
        select(Subscription, Plan)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(Subscription.tenant_id == tenant_id)
    ).first()
    if row is None:
        return Entitlements(plan_code="none", status="none", limits=dict(FALLBACK_LIMITS))
    sub, plan = row
    if sub.status == "cancelled":
        return Entitlements(plan_code=plan.code, status=sub.status, limits={"max_products": 0, "max_staff": 1})
    tenant = db.get(Tenant, tenant_id)
    features, limits = plan_overrides.merge(plan.features, plan.limits, ((tenant.settings or {}).get("entitlement_overrides") if tenant else None))
    return Entitlements(plan_code=plan.code, status=sub.status, limits=limits, features=features)


def assign_plan(db: Session, tenant_id: uuid.UUID, plan_code: str, status: str = "active") -> Subscription:
    plan = db.scalar(select(Plan).where(Plan.code == plan_code, Plan.is_active.is_(True)))
    if plan is None:
        raise HTTPException(status_code=422, detail="Unknown or inactive plan")
    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if sub is None:
        sub = Subscription(tenant_id=tenant_id, plan_id=plan.id, status=status)
        db.add(sub)
    else:
        sub.plan_id = plan.id
        sub.status = status
    return sub


def assign_default_plan(db: Session, tenant_id: uuid.UUID) -> None:
    """Best effort at signup: if the default plan is missing, entitlements fall back to the smallest limits."""
    if db.scalar(select(Plan).where(Plan.code == DEFAULT_PLAN_CODE)) is not None:
        assign_plan(db, tenant_id, DEFAULT_PLAN_CODE)


def _limit_error(what: str, limit: int, plan_code: str) -> HTTPException:
    return HTTPException(
        status_code=403,
        detail={"code": "plan_limit_reached", "message": f"Your {plan_code} plan allows {limit} {what}. Upgrade to add more."},
    )


def enforce_product_limit(db: Session, tenant_id: uuid.UUID) -> None:
    ent = get_entitlements(db, tenant_id)
    limit = ent.limit("max_products")
    if limit is None:
        return
    used = db.scalar(
        select(func.count()).select_from(Product).where(Product.tenant_id == tenant_id, Product.status != "archived")
    ) or 0
    if used >= limit:
        raise _limit_error("products", limit, ent.plan_code)


def enforce_staff_limit(db: Session, tenant_id: uuid.UUID) -> None:
    ent = get_entitlements(db, tenant_id)
    limit = ent.limit("max_staff")
    if limit is None:
        return
    used = db.scalar(select(func.count()).select_from(Membership).where(Membership.tenant_id == tenant_id, Membership.role_key != "vendor")) or 0  # marketplace sellers are not staff
    if used >= limit:
        raise _limit_error("staff accounts", limit, ent.plan_code)


def require_feature(db: Session, tenant_id: uuid.UUID, feature: str) -> None:
    ent = get_entitlements(db, tenant_id)
    if not ent.allows(feature):
        raise HTTPException(
            status_code=403,
            detail={"code": "feature_not_in_plan", "message": f"{feature.replace('_', ' ')} is not included in your {ent.plan_code} plan."},
        )


def check_signup_plan(db: Session, plan_code: str) -> Plan:
    """A plan can be chosen at signup only if it is free or starts with a trial.

    Paid plans without a trial need a payment first; billing is not built yet, so they are refused.
    """
    plan = db.scalar(select(Plan).where(Plan.code == plan_code, Plan.is_active.is_(True)))
    if plan is None:
        raise HTTPException(status_code=422, detail="Unknown or inactive plan")
    if plan.price_monthly_minor > 0 and plan.trial_days == 0:
        raise HTTPException(status_code=422, detail="This plan requires payment, which is not available yet")
    return plan


def start_subscription(db: Session, tenant_id: uuid.UUID, plan: Plan) -> Subscription:
    from datetime import timedelta

    from app.core.db import utcnow

    on_trial = plan.trial_days > 0
    sub = Subscription(
        tenant_id=tenant_id,
        plan_id=plan.id,
        status="trialing" if on_trial else "active",
        trial_ends_at=utcnow() + timedelta(days=plan.trial_days) if on_trial else None,
    )
    db.add(sub)
    return sub
