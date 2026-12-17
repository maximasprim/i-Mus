"""Platform analytics. Three kinds of money are kept apart on purpose:
  saas        what shops paid the platform for plans (the platform's own revenue)
  shop_sales  what shoppers paid shops (GMV: not the platform's revenue)
  marketplace what shops owe their own marketplace sellers (collected by the shop, not the platform)
All figures come from database records. Run inside a transaction where set_rls_platform_read was called."""
from collections import defaultdict
from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.ai.models import AIUsage
from app.analytics import rules
from app.billing.models import Invoice, Plan, Subscription
from app.marketplace.models import VendorPayout
from app.payments.models import LedgerEntry, PaymentAttempt
from app.tenancy.models import Tenant


def _by_currency(rows) -> dict[str, int]:
    return {cur: int(v) for cur, v in rows}


def report(db: Session, start: date, end: date) -> dict:
    lo, hi = rules.utc_bounds(start, end)
    # SaaS revenue
    paid = _by_currency(db.execute(select(Invoice.currency, func.coalesce(func.sum(Invoice.amount_minor), 0)).where(Invoice.status == "paid", Invoice.paid_at >= lo, Invoice.paid_at < hi).group_by(Invoice.currency)))
    inv_counts = dict(db.execute(select(Invoice.status, func.count()).where(Invoice.created_at >= lo, Invoice.created_at < hi).group_by(Invoice.status)).all())
    outstanding = _by_currency(db.execute(select(Invoice.currency, func.coalesce(func.sum(Invoice.amount_minor), 0)).where(Invoice.status.in_(("open", "pending", "review"))).group_by(Invoice.currency)))
    mrr = _by_currency(db.execute(select(Plan.currency, func.sum(Plan.price_monthly_minor)).join(Subscription, Subscription.plan_id == Plan.id).where(Subscription.status == "active", Plan.price_monthly_minor > 0).group_by(Plan.currency)))
    new_subs = db.scalar(select(func.count()).select_from(Subscription).where(Subscription.created_at >= lo, Subscription.created_at < hi)) or 0
    cancelled = db.scalar(select(func.count()).select_from(Subscription).where(Subscription.status == "cancelled", Subscription.updated_at >= lo, Subscription.updated_at < hi)) or 0
    trialing = db.scalar(select(func.count()).select_from(Subscription).where(Subscription.status == "trialing")) or 0
    ended_trials = db.scalar(select(func.count()).select_from(Subscription).where(Subscription.trial_ends_at.is_not(None), Subscription.trial_ends_at >= lo, Subscription.trial_ends_at < hi)) or 0
    converted = db.scalar(select(func.count()).select_from(Subscription).join(Plan, Plan.id == Subscription.plan_id).where(
        Subscription.trial_ends_at.is_not(None), Subscription.trial_ends_at >= lo, Subscription.trial_ends_at < hi, Subscription.status.in_(("active", "past_due")), Plan.price_monthly_minor > 0)) or 0
    active_subs = db.scalar(select(func.count()).select_from(Subscription).where(Subscription.status.in_(("active", "past_due", "trialing")))) or 0
    # Shop sales (GMV)
    gmv_sales = _by_currency(db.execute(select(LedgerEntry.currency, func.coalesce(func.sum(LedgerEntry.amount_minor), 0)).where(LedgerEntry.kind == "sale", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi).group_by(LedgerEntry.currency)))
    gmv_refunds = _by_currency(db.execute(select(LedgerEntry.currency, func.coalesce(func.sum(-LedgerEntry.amount_minor), 0)).where(LedgerEntry.kind == "refund", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi).group_by(LedgerEntry.currency)))
    selling = db.scalar(select(func.count(func.distinct(LedgerEntry.tenant_id))).where(LedgerEntry.kind == "sale", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi)) or 0
    attempts = dict(db.execute(select(PaymentAttempt.status, func.count()).where(PaymentAttempt.created_at >= lo, PaymentAttempt.created_at < hi).group_by(PaymentAttempt.status)).all())
    # Marketplace seller funds
    payouts: dict[str, dict[str, int]] = defaultdict(lambda: {"pending_minor": 0, "paid_minor": 0, "commission_minor": 0})
    for cur, status, net, comm in db.execute(select(VendorPayout.currency, VendorPayout.status, func.sum(VendorPayout.net_minor), func.sum(VendorPayout.commission_minor)).where(VendorPayout.created_at >= lo, VendorPayout.created_at < hi, VendorPayout.status != "cancelled").group_by(VendorPayout.currency, VendorPayout.status)):
        if status == "paid":
            payouts[cur]["paid_minor"] += int(net)
        else:
            payouts[cur]["pending_minor"] += int(net)
        payouts[cur]["commission_minor"] += int(comm)
    # AI
    calls, cost, errors = db.execute(select(func.count(), func.coalesce(func.sum(AIUsage.cost_micros), 0), func.coalesce(func.sum(case((AIUsage.status == "error", 1), else_=0)), 0)).where(AIUsage.created_at >= lo, AIUsage.created_at < hi)).one()
    tenants = dict(db.execute(select(Tenant.status, func.count()).group_by(Tenant.status)).all())
    ok_inv, bad_inv = inv_counts.get("paid", 0), inv_counts.get("void", 0)
    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "saas_revenue": {
            "what": "Plan payments from shops to the platform. This is the platform's own revenue.",
            "collected_minor_by_currency": paid, "outstanding_minor_by_currency": outstanding,
            "invoices_created": {k: int(v) for k, v in inv_counts.items()},
            "contracted_mrr_minor_by_currency": mrr, "contracted_arr_minor_by_currency": {c: v * 12 for c, v in mrr.items()},
            "arr_note": "MRR is the monthly price of active paid plans; ARR is 12 times that. Both are contracted figures, not cash received.",
            "billing_payment_success_pct": rules_pct(ok_inv, ok_inv + bad_inv + inv_counts.get("review", 0)),
        },
        "subscriptions": {
            "active_or_trialing": int(active_subs), "new_in_range": int(new_subs), "trialing_now": int(trialing), "trials_ended_in_range": int(ended_trials),
            "trials_converted_to_paid": int(converted), "trial_conversion_pct": rules_pct(int(converted), int(ended_trials)),
            "cancelled_in_range": int(cancelled), "cancel_note": "Cancellations are counted by when the subscription record last changed to cancelled, so a later edit would move it.",
        },
        "shop_sales": {
            "what": "Money shoppers paid to shops (gross merchandise value). Not the platform's revenue.",
            "sales_minor_by_currency": gmv_sales, "refunds_minor_by_currency": gmv_refunds, "shops_with_sales": int(selling),
            "payment_attempts": {k: int(v) for k, v in attempts.items()}, "payment_attempts_needing_review": int(attempts.get("needs_review", 0)),
        },
        "marketplace_seller_funds": {
            "what": "Net amounts shops owe their marketplace sellers for periods closed in the range. The shop collects this money; the platform does not hold or move it.",
            "by_currency": {c: v for c, v in payouts.items()},
        },
        "ai": {"calls": int(calls), "failed_calls": int(errors), "estimated_cost_usd": round(int(cost) / 1_000_000, 4)},
        "shops": {"by_status": {k: int(v) for k, v in tenants.items()}, "total": int(sum(tenants.values()))},
    }


def rules_pct(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole > 0 else None
