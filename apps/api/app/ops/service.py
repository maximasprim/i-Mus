"""Collects aggregate counts per shop for the platform summary. Each shop is read inside its own RLS scope (the policy
stays strict; there is no cross-shop bypass), and only counts and money totals are taken: no customer rows, emails or text."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.ai import service as ai_service
from app.ai.models import AIUsage
from app.billing.models import Invoice, Plan, Subscription
from app.catalog.models import Product
from app.core.db import set_rls_tenant
from app.notifications.models import EmailOutbox
from app.ops import rules
from app.orders.models import Order
from app.payments.models import PaymentAttempt
from app.tenancy.models import ONBOARDING_STEPS, Tenant, TenantDomain, TenantOnboarding

SHOP_CAP = 500  # one set of small queries per shop; beyond this the summary needs a reporting table, noted in docs/status.md


def _aware(dt: datetime | None) -> datetime | None:
    return None if dt is None else (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt)


def _shop(db: Session, t: Tenant, sub: Subscription | None, plan: Plan | None, step: str | None, now: datetime) -> dict:
    set_rls_tenant(db, t.id)
    lo, hi = ai_service._month_bounds()
    calls, errors, cost = db.execute(
        select(func.count(), func.coalesce(func.sum(case((AIUsage.status == "error", 1), else_=0)), 0), func.coalesce(func.sum(AIUsage.cost_micros), 0))
        .where(AIUsage.tenant_id == t.id, AIUsage.created_at >= lo, AIUsage.created_at < hi)
    ).one()
    return {
        "id": str(t.id), "slug": t.slug, "name": t.name, "status": t.status, "created_at": _aware(t.created_at), "published": t.published_at is not None,
        "onboarding_step": step or ONBOARDING_STEPS[0], "sub_status": sub.status if sub else None,
        "trial_ends_at": _aware(sub.trial_ends_at) if sub else None, "paid": bool(plan and plan.price_monthly_minor > 0),
        "products": db.scalar(select(func.count()).select_from(Product).where(Product.tenant_id == t.id, Product.status == "published")) or 0,
        "orders_30d": db.scalar(select(func.count()).select_from(Order).where(Order.tenant_id == t.id, Order.created_at >= now - timedelta(days=30))) or 0,
        "payments_review": db.scalar(select(func.count()).select_from(PaymentAttempt).where(PaymentAttempt.tenant_id == t.id, PaymentAttempt.status == "needs_review")) or 0,
        "ai_calls": int(calls), "ai_errors": int(errors), "ai_cost_micros": int(cost),
        "ai_counted": ai_service.used_this_month(db, t.id), "ai_limit": ai_service.monthly_limit(db, t.id),
    }


def summary(db: Session, now: datetime) -> dict:
    rows = db.execute(
        select(Tenant, Subscription, Plan, TenantOnboarding.current_step).select_from(Tenant)
        .outerjoin(Subscription, Subscription.tenant_id == Tenant.id).outerjoin(Plan, Plan.id == Subscription.plan_id)
        .outerjoin(TenantOnboarding, TenantOnboarding.tenant_id == Tenant.id)
        .where(Tenant.status != "archived").order_by(Tenant.created_at).limit(SHOP_CAP)
    ).all()
    shops = [_shop(db, t, sub, plan, step, now) for t, sub, plan, step in rows]
    set_rls_tenant(db, uuid.UUID(int=0))  # leave no shop scope active on this connection
    globals_ = {
        "email_failed": db.scalar(select(func.count()).select_from(EmailOutbox).where(EmailOutbox.status == "failed")) or 0,
        "email_stuck": db.scalar(select(func.count()).select_from(EmailOutbox).where(EmailOutbox.status == "queued", EmailOutbox.created_at < now - timedelta(hours=1))) or 0,
        "invoices_review": db.scalar(select(func.count()).select_from(Invoice).where(Invoice.status == "review")) or 0,
        "domains_unverified": db.scalar(select(func.count()).select_from(TenantDomain).where(TenantDomain.verified_at.is_(None), TenantDomain.created_at < now - timedelta(days=7))) or 0,
    }
    out = rules.summarise(shops, globals_, now)
    out.update(generated_at=now.isoformat(), uses_ai=False, shop_cap=SHOP_CAP, capped=len(rows) >= SHOP_CAP)
    return out
