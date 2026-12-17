"""Subscription invoices paid by M-Pesa, and the job that moves subscriptions through trial, grace and cancellation."""
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.billing import lifecycle
from app.billing.models import Invoice, Plan, Subscription, SubscriptionReminder
from app.core.config import get_settings
from app.core.db import utcnow
from app.iam.models import Membership, User
from app.notifications import service as outbox
from app.notifications import templates
from app.payments import rules
from app.payments.daraja import DarajaClient, DarajaError
from app.payments.models import PaymentAttempt
from app.tenancy.models import Tenant

UNFINISHED = ("open", "pending", "review")


def callback_url(settings) -> str:
    from app.payments.callback_auth import tenant_secret

    return f"{settings.mpesa_callback_base_url.rstrip('/')}/api/v1/billing/mpesa/callback/{tenant_secret(settings.mpesa_callback_secret, 'platform-billing')}"


def billing_link() -> str:
    return f"{get_settings().web_base_url.rstrip('/')}/dashboard"


def create_invoice(db: Session, tenant: Tenant, plan_code: str, cycle: str) -> Invoice:
    if cycle not in lifecycle.PERIOD_DAYS:
        raise HTTPException(status_code=422, detail="cycle must be monthly or annual")
    plan = db.scalar(select(Plan).where(Plan.code == plan_code, Plan.is_active.is_(True)))
    if plan is None:
        raise HTTPException(status_code=422, detail="Unknown or inactive plan")
    amount = lifecycle.invoice_amount(plan.price_monthly_minor, plan.price_annual_minor, cycle)
    if amount <= 0:
        raise HTTPException(status_code=422, detail="That plan is free; there is nothing to pay.")
    if plan.currency != "KES" or amount % 100 != 0:
        raise HTTPException(status_code=422, detail="M-Pesa takes whole Kenya shillings only; this plan's price cannot be paid that way.")
    existing = db.scalar(select(Invoice).where(Invoice.tenant_id == tenant.id, Invoice.status.in_(UNFINISHED)).with_for_update())
    if existing is not None:
        if existing.status in ("pending", "review"):
            raise HTTPException(status_code=409, detail="A payment is already in progress. Wait for it to finish first.")
        existing.status = "void"  # an unpaid invoice is replaced by the new choice
        db.flush()
    inv = Invoice(tenant_id=tenant.id, plan_id=plan.id, cycle=cycle, amount_minor=amount, currency=plan.currency)
    db.add(inv)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(status_code=409, detail="An invoice is already open. Please try again.")
    return inv


def start_payment(db: Session, invoice: Invoice, *, phone: str, daraja: DarajaClient, settings) -> None:
    if not daraja.configured:
        raise HTTPException(status_code=503, detail="Payments are not available yet.")
    if invoice.status != "open":
        raise HTTPException(status_code=409, detail="This invoice is not waiting for payment.")
    try:
        res = daraja.stk_push(
            phone=phone, amount_kes=invoice.amount_minor // 100, account_ref=f"INV{invoice.id.hex[:8].upper()}",
            description="Subscription", callback_url=callback_url(settings),
        )
    except DarajaError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    invoice.phone = phone
    invoice.merchant_request_id = res["merchant_request_id"]
    invoice.checkout_request_id = res["checkout_request_id"]
    invoice.status = "pending"


def apply_paid_invoice(db: Session, invoice: Invoice, *, now: datetime | None = None) -> Subscription:
    """Gives the tenant what the invoice paid for: the plan, active status and a new paid-through date."""
    now = now or utcnow()
    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == invoice.tenant_id).with_for_update())
    base = None
    if sub is None:
        sub = Subscription(tenant_id=invoice.tenant_id, plan_id=invoice.plan_id, status="active")
        db.add(sub)
    else:
        base = sub.trial_ends_at if sub.status == "trialing" else sub.current_period_end
    sub.plan_id = invoice.plan_id
    sub.status = "active"
    sub.trial_ends_at = None
    sub.current_period_end = lifecycle.extend_period(base, now, invoice.cycle)
    invoice.status = "paid"
    invoice.paid_at = now
    return sub


def _receipt_taken(db: Session, receipt: str, exclude: uuid.UUID | None = None) -> bool:
    q = select(Invoice.id).where(Invoice.mpesa_receipt == receipt)
    if exclude is not None:
        q = q.where(Invoice.id != exclude)
    return bool(db.scalar(q)) or bool(db.scalar(select(PaymentAttempt.id).where(PaymentAttempt.mpesa_receipt == receipt)))


def handle_callback(db: Session, payload: dict) -> str:
    stk = (payload.get("Body") or {}).get("stkCallback")
    if not isinstance(stk, dict) or not stk.get("CheckoutRequestID"):
        return "malformed"
    inv = db.scalar(select(Invoice).where(Invoice.checkout_request_id == str(stk["CheckoutRequestID"])).with_for_update())
    if inv is None:
        return "unknown"
    if inv.status != "pending":
        return "duplicate"
    try:
        code = int(stk.get("ResultCode"))
    except (TypeError, ValueError):
        return "malformed"
    inv.result_code, inv.result_desc = code, str(stk.get("ResultDesc", ""))[:300]
    if code != 0:
        inv.status = "open"  # the owner can try again
        return "failed"
    items = (stk.get("CallbackMetadata") or {}).get("Item") or []
    meta = {i.get("Name"): i.get("Value") for i in items if isinstance(i, dict)}
    try:
        paid_minor = int((Decimal(str(meta.get("Amount"))) * 100).to_integral_value())
    except (InvalidOperation, TypeError):
        paid_minor = -1
    receipt = str(meta.get("MpesaReceiptNumber") or "")[:32]
    if paid_minor != inv.amount_minor or not rules.sale_entry_valid(paid_minor, receipt) or _receipt_taken(db, receipt):
        inv.status = "review"
        return "needs_review"
    try:
        with db.begin_nested():
            inv.mpesa_receipt = receipt
            db.flush()
    except IntegrityError:
        inv.mpesa_receipt = None
        inv.status = "review"
        return "needs_review"
    apply_paid_invoice(db, inv)
    return "paid"


def resolve_invoice(db: Session, invoice: Invoice, *, action: str, receipt: str | None) -> str:
    """Platform staff settle an invoice held in review, after checking the M-Pesa statement."""
    if invoice.status != "review":
        raise HTTPException(status_code=409, detail="This invoice is not waiting for review.")
    if action == "reject":
        invoice.status = "open"
        return "reopened"
    receipt = (receipt or "").strip().upper()
    if not rules.sale_entry_valid(invoice.amount_minor, receipt):
        raise HTTPException(status_code=422, detail="Enter the M-Pesa transaction code from the statement (10 letters and numbers).")
    if _receipt_taken(db, receipt, exclude=invoice.id):
        raise HTTPException(status_code=409, detail="That M-Pesa code already belongs to another payment.")
    invoice.mpesa_receipt = receipt
    apply_paid_invoice(db, invoice)
    return "confirmed"


def reconcile_pending(db: Session, daraja: DarajaClient, *, now: datetime | None = None,
                      older_than: timedelta = timedelta(minutes=3), give_up_after: timedelta = timedelta(minutes=30)) -> dict[str, int]:
    """Same conservative approach as order payments: a failed prompt reopens the invoice; anything that looks
    like success, or never resolves, is held for a person because the status check returns no receipt or amount."""
    now = now or utcnow()
    counts = {"reopened": 0, "review": 0, "waiting": 0}
    rows = db.scalars(select(Invoice).where(Invoice.status == "pending", Invoice.checkout_request_id.is_not(None), Invoice.updated_at < now - older_than).with_for_update(skip_locked=True)).all()
    for inv in rows:
        try:
            res = daraja.stk_query(inv.checkout_request_id)
        except DarajaError:
            res = {"result_code": None, "result_desc": "M-Pesa could not be reached"}
        code = res["result_code"]
        updated = lifecycle._aware(inv.updated_at, now)
        if code is not None and code != 0:
            inv.status, inv.result_code, inv.result_desc = "open", code, res["result_desc"]
            counts["reopened"] += 1
        elif code == 0 or updated < now - give_up_after:
            inv.status, inv.result_code = "review", code
            inv.result_desc = "M-Pesa reports success but no receipt is available; confirm on the statement" if code == 0 else "No confirmation from M-Pesa; check the statement"
            counts["review"] += 1
        else:
            counts["waiting"] += 1
    return counts


def _owner_emails(db: Session, tenant_id: uuid.UUID) -> list[str]:
    return list(db.scalars(
        select(User.email).join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant_id, Membership.role_key == "owner", User.is_active.is_(True))
    ))


def run_lifecycle(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Moves subscriptions through trial -> grace -> cancelled and sends each due reminder once."""
    now = now or utcnow()
    out = {"past_due": 0, "cancelled": 0, "reminders": 0}
    rows = db.execute(
        select(Subscription, Plan, Tenant).join(Plan, Plan.id == Subscription.plan_id).join(Tenant, Tenant.id == Subscription.tenant_id)
        .where(Subscription.status.in_(("trialing", "active", "past_due")), Tenant.status != "archived")
    ).all()
    for sub, plan, tenant in rows:
        new = lifecycle.evaluate(sub.status, plan.price_monthly_minor, sub.trial_ends_at, sub.current_period_end, now)
        if new != sub.status:
            sub.status = new
            out[new] += 1
            record_audit(db, None, action=f"subscription.{new}", entity_type="subscription", entity_id=sub.id, tenant_id=tenant.id)
            if new == "cancelled":
                subject, body = templates.subscription_cancelled(tenant.name, plan.name, billing_link())
                for to in _owner_emails(db, tenant.id):
                    outbox.queue_email(db, to, subject, body)
        if plan.price_monthly_minor <= 0 or sub.status == "cancelled":
            continue
        due = lifecycle.due_date(sub.status, sub.trial_ends_at, sub.current_period_end)
        if due is None:
            continue
        key = lifecycle._aware(due, now).date().isoformat()
        sent = set(db.scalars(select(SubscriptionReminder.offset_days).where(SubscriptionReminder.tenant_id == tenant.id, SubscriptionReminder.due_key == key)))
        for offset in lifecycle.reminders_due(due, now, sent):
            subject, body = templates.subscription_reminder(tenant.name, plan.name, offset, sub.status, billing_link())
            for to in _owner_emails(db, tenant.id):
                outbox.queue_email(db, to, subject, body)
            db.add(SubscriptionReminder(tenant_id=tenant.id, due_key=key, offset_days=offset))
            out["reminders"] += 1
    return out
