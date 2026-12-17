import uuid
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import utcnow
from app.inventory import service as inventory
from app.orders import service as orders
from app.orders.models import Order
from app.payments.daraja import DarajaClient, DarajaError
from app.payments import callback_auth, rules
from app.payments.models import LedgerEntry, PaymentAttempt, Refund
from app.webhooks import service as webhooks
from app.loyalty import service as loyalty


def callback_url(settings, tenant_id: uuid.UUID) -> str:
    secret = callback_auth.tenant_secret(settings.mpesa_callback_secret, tenant_id)
    return f"{settings.mpesa_callback_base_url.rstrip('/')}/api/v1/payments/mpesa/callback/{tenant_id}/{secret}"


def start_payment(db: Session, order: Order, *, phone: str, daraja: DarajaClient, settings) -> PaymentAttempt:
    if not daraja.configured:
        raise HTTPException(status_code=503, detail="Payments are not available for this store yet.")
    if order.status != "pending_payment":
        raise HTTPException(status_code=409, detail="This order is not waiting for payment.")
    if order.currency != "KES":
        raise HTTPException(status_code=422, detail="M-Pesa payments are in KES only.")
    if order.total_minor % 100 != 0:
        # Daraja takes whole shillings. We never round a customer's charge, so these orders wait for
        # a pricing rule (round at checkout) that the shop owner chooses. See docs/status.md.
        raise HTTPException(status_code=422, detail="This order total is not a whole number of shillings and cannot be paid by M-Pesa yet.")
    if db.scalar(select(PaymentAttempt.id).where(PaymentAttempt.tenant_id == order.tenant_id, PaymentAttempt.order_id == order.id, PaymentAttempt.status == "pending")):
        raise HTTPException(status_code=409, detail="A payment prompt is already open. Check your phone, or wait a minute and try again.")

    attempt = PaymentAttempt(tenant_id=order.tenant_id, order_id=order.id, phone=phone, amount_minor=order.total_minor, currency=order.currency)
    db.add(attempt)
    db.flush()
    try:
        res = daraja.stk_push(
            phone=phone, amount_kes=order.total_minor // 100, account_ref=f"ORD{order.number}",
            description=f"Order {order.number}", callback_url=callback_url(settings, order.tenant_id),
        )
    except DarajaError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    attempt.merchant_request_id = res["merchant_request_id"]
    attempt.checkout_request_id = res["checkout_request_id"]
    orders.transition(db, order, "payment_processing", note="M-Pesa prompt sent", by_system=True)
    return attempt


def _fail(db: Session, attempt: PaymentAttempt, order: Order, code: int) -> None:
    attempt.status = "failed"
    if order.status == "payment_processing":
        orders.transition(db, order, "pending_payment", note=f"Payment not completed ({code})", by_system=True)


def _metadata(stk: dict) -> dict:
    items = (stk.get("CallbackMetadata") or {}).get("Item") or []
    return {i.get("Name"): i.get("Value") for i in items if isinstance(i, dict)}


def handle_callback(db: Session, tenant_id: uuid.UUID, payload: dict) -> str:
    """Applies a Daraja result. Returns a short outcome label (used by tests and logs). Safe to call twice
    with the same payload: only a pending attempt can change."""
    stk = (payload.get("Body") or {}).get("stkCallback")
    if not isinstance(stk, dict) or not stk.get("CheckoutRequestID"):
        return "malformed"
    attempt = db.scalar(
        select(PaymentAttempt).where(PaymentAttempt.tenant_id == tenant_id, PaymentAttempt.checkout_request_id == str(stk["CheckoutRequestID"])).with_for_update()
    )
    if attempt is None:
        return "unknown"
    if attempt.status != "pending":
        return "duplicate"
    order = db.scalar(select(Order).where(Order.tenant_id == tenant_id, Order.id == attempt.order_id).with_for_update())

    try:
        code = int(stk.get("ResultCode"))
    except (TypeError, ValueError):
        return "malformed"
    attempt.result_code = code
    attempt.result_desc = str(stk.get("ResultDesc", ""))[:300]

    if code != 0:
        _fail(db, attempt, order, code)
        return "failed"

    meta = _metadata(stk)
    try:
        paid_minor = int((Decimal(str(meta.get("Amount"))) * 100).to_integral_value())
    except (InvalidOperation, TypeError):
        paid_minor = -1
    receipt = str(meta.get("MpesaReceiptNumber") or "")[:32] or None
    if paid_minor != attempt.amount_minor or not rules.sale_entry_valid(paid_minor, receipt):
        attempt.status = "needs_review"
        attempt.mpesa_receipt = None
        return "needs_review"
    try:
        with db.begin_nested():
            attempt.mpesa_receipt = receipt
            db.flush()
    except IntegrityError:  # this receipt number already belongs to another attempt
        attempt.mpesa_receipt = None
        attempt.status = "needs_review"
        return "needs_review"
    attempt.status = "succeeded"
    record_sale(db, order, attempt, receipt)
    if order.status in ("payment_processing", "pending_payment"):
        orders.transition(db, order, "paid", note=f"M-Pesa {receipt}", by_system=True)
        return "paid"
    return "paid_order_not_open"  # order was cancelled meanwhile: money received, a person must refund


def reconcile_pending(
    db: Session, tenant_id: uuid.UUID, daraja: DarajaClient, *, older_than: timedelta = timedelta(minutes=3),
    give_up_after: timedelta = timedelta(minutes=30), now: datetime | None = None,
) -> dict[str, int]:
    """For prompts whose callback has not arrived: ask Safaricom what happened.

    - Failed or cancelled: the attempt fails and the order reopens, exactly as the callback would have done.
    - Succeeded: held as needs_review. The status check returns no receipt or amount, so we cannot verify the
      payment matches the order; a person confirms it against the M-Pesa statement. (Deliberately conservative.)
    - Still processing: left alone until give_up_after, then held as needs_review.
    """
    now = now or utcnow()
    base = select(PaymentAttempt).where(PaymentAttempt.tenant_id == tenant_id, PaymentAttempt.status == "pending", PaymentAttempt.checkout_request_id.is_not(None))
    ancient = set(db.scalars(base.with_only_columns(PaymentAttempt.id).where(PaymentAttempt.created_at < now - give_up_after)))
    due = db.scalars(base.where(PaymentAttempt.created_at < now - older_than).with_for_update(skip_locked=True)).all()
    counts = {"failed": 0, "needs_review": 0, "waiting": 0}
    for a in due:
        order = db.scalar(select(Order).where(Order.tenant_id == tenant_id, Order.id == a.order_id).with_for_update())
        try:
            res = daraja.stk_query(a.checkout_request_id)
        except DarajaError:
            res = {"result_code": None, "result_desc": "M-Pesa could not be reached"}
        code = res["result_code"]
        if code is not None and code != 0:
            a.result_code, a.result_desc = code, res["result_desc"]
            _fail(db, a, order, code)
            counts["failed"] += 1
        elif code == 0 or a.id in ancient:
            a.status = "needs_review"
            a.result_code = code
            a.result_desc = "M-Pesa reports success but no receipt is available; confirm on the statement" if code == 0 else "No confirmation from M-Pesa; check the statement"
            record_audit(db, None, action="payment.needs_review", entity_type="order", entity_id=a.order_id, tenant_id=tenant_id, meta={"outcome": "reconciliation", "mpesa_code": code})
            counts["needs_review"] += 1
        else:
            counts["waiting"] += 1
    return counts


# ---------- ledger, review and refunds ----------

def record_sale(db: Session, order: Order, attempt: PaymentAttempt, receipt: str, *, user_id: uuid.UUID | None = None) -> None:
    db.add(LedgerEntry(
        tenant_id=order.tenant_id, order_id=order.id, kind="sale", amount_minor=attempt.amount_minor,
        currency=attempt.currency, reference=receipt, created_by_user_id=user_id,
    ))


def order_money(db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID) -> dict[str, int]:
    """Money position of one order, read from the ledger (the only source of truth for money)."""
    def total(kind: str) -> int:
        return int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount_minor), 0)).where(
            LedgerEntry.tenant_id == tenant_id, LedgerEntry.order_id == order_id, LedgerEntry.kind == kind)) or 0)

    paid, refunded = total("sale"), -total("refund")
    return {"paid_minor": paid, "refunded_minor": refunded, "refundable_minor": rules.refundable_minor(paid, refunded)}


def record_refund(
    db: Session, order: Order, *, amount_minor: int, reference: str, reason: str | None, user_id: uuid.UUID, restock: bool = False,
) -> Refund:
    """Records a refund the shop has already sent by M-Pesa. The caller must hold the order row lock."""
    reference = reference.strip().upper()
    if not rules.RECEIPT_RE.match(reference):
        raise HTTPException(status_code=422, detail="Enter the M-Pesa transaction code of the refund (10 letters and numbers).")
    money = order_money(db, order.tenant_id, order.id)
    problem = rules.refund_block_reason(order.status, money["paid_minor"], money["refunded_minor"], amount_minor)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if db.scalar(select(Refund.id).where(Refund.tenant_id == order.tenant_id, Refund.mpesa_reference == reference)):
        raise HTTPException(status_code=409, detail="That M-Pesa code is already recorded as a refund.")
    final = rules.refund_final_status(money["paid_minor"], money["refunded_minor"] + amount_minor)
    if restock:
        sold, returned = inventory.units_sold_and_returned(db, order)
        why = rules.restock_block_reason(final, sold, returned)
        if why:
            raise HTTPException(status_code=422, detail=why)

    refund = Refund(
        tenant_id=order.tenant_id, order_id=order.id, amount_minor=amount_minor, currency=order.currency,
        mpesa_reference=reference, reason=(reason or None), created_by_user_id=user_id,
    )
    try:
        with db.begin_nested():
            db.add(refund)
            db.add(LedgerEntry(
                tenant_id=order.tenant_id, order_id=order.id, kind="refund", amount_minor=-amount_minor,
                currency=order.currency, reference=reference, created_by_user_id=user_id,
            ))
            db.flush()
    except IntegrityError:  # a concurrent request recorded the same code first
        raise HTTPException(status_code=409, detail="That M-Pesa code is already recorded as a refund.")

    loyalty.on_refund(db, order, amount_minor, reference)  # takes back the same share of the points the order earned
    if order.status != "cancelled":  # a cancelled order that received a late payment keeps its status
        if order.status != "refund_pending":
            orders.transition(db, order, "refund_pending", actor_user_id=user_id, note="Refund recorded", by_system=True)
        orders.transition(db, order, final, actor_user_id=user_id, note=f"Refund {reference}", by_system=True)
    webhooks.emit(db, order.tenant_id, "refund.recorded", lambda: {"order_number": order.number, "amount_minor": amount_minor, "currency": order.currency, "reference": reference, "reason": reason or None, "order_status": order.status})
    if restock:
        try:
            inventory.restock_for_order(db, order, actor_user_id=user_id)
        except inventory.StockConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc))
    return refund


def resolve_review(
    db: Session, order: Order, attempt: PaymentAttempt, *, action: str, receipt: str | None, user_id: uuid.UUID,
) -> str:
    """A person settles an attempt held as needs_review, by checking the M-Pesa statement.

    confirm: the statement shows this exact amount; the receipt number comes from the statement.
    reject:  the money never arrived; the attempt fails and the order reopens.
    """
    if attempt.status != "needs_review":
        raise HTTPException(status_code=409, detail="This payment is not waiting for review.")
    if action == "reject":
        attempt.status = "failed"
        if order.status == "payment_processing":
            orders.transition(db, order, "pending_payment", actor_user_id=user_id, note="Payment rejected after review", by_system=True)
        return "rejected"
    receipt = (receipt or "").strip().upper()
    if not rules.sale_entry_valid(attempt.amount_minor, receipt):
        raise HTTPException(status_code=422, detail="Enter the M-Pesa transaction code from the statement (10 letters and numbers).")
    try:
        with db.begin_nested():
            attempt.mpesa_receipt = receipt
            db.flush()
    except IntegrityError:
        attempt.mpesa_receipt = None
        raise HTTPException(status_code=409, detail="That M-Pesa code already belongs to another payment.")
    attempt.status = "succeeded"
    record_sale(db, order, attempt, receipt, user_id=user_id)
    if order.status in ("payment_processing", "pending_payment"):
        orders.transition(db, order, "paid", actor_user_id=user_id, note=f"M-Pesa {receipt} (confirmed by staff)", by_system=True)
    return "confirmed"
