"""Sending a seller payout by M-Pesa B2C. Off unless the platform and the shop are both switched on.

Order of events (money safety): lock the payout, validate against the SAVED payout (never the request), write the disbursement row and
commit, only then call Safaricom, and settle from Safaricom's result callback. A callback is trusted only when it matches what we asked for."""
import uuid
from datetime import timedelta

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.config import get_settings
from app.core.db import get_db, set_rls_tenant, utcnow
from app.core.netinfo import client_ip
from app.iam.deps import TenantContext, require_permission, require_platform_role
from app.iam.models import User
from app.marketplace import b2c_rules, payout_rules, service
from app.marketplace.models import PayoutDisbursement, Vendor, VendorPayout
from app.notifications import links, templates
from app.notifications import service as outbox
from app.payments import callback_auth
from app.payments.daraja import DarajaClient, DarajaError, get_daraja
from app.tenancy.models import Tenant

router = APIRouter(tags=["marketplace"])


class SendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_net_minor: int  # the person types the amount they are about to send


class ResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: str  # "failed" (money did not leave) or "paid"
    reference: str | None = None  # M-Pesa code, required for "paid"


class TenantSwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _secret(tenant_id: uuid.UUID) -> str:
    return callback_auth.tenant_secret(get_settings().mpesa_callback_secret + ":b2c", tenant_id)


def _secret_ok(tenant_id: uuid.UUID, presented: str) -> bool:
    s = get_settings()
    return callback_auth.secret_ok(s.mpesa_callback_secret + ":b2c", tenant_id, presented)


def disb_out(d: PayoutDisbursement) -> dict:
    return {"id": str(d.id), "payout_id": str(d.payout_id), "status": d.status, "amount_minor": d.amount_minor, "receipt": d.receipt,
            "result_desc": d.result_desc, "created_at": d.created_at.isoformat(), "phone_last4": d.phone[-4:]}


def _mark_paid(db: Session, p: VendorPayout, reference: str, user_id: uuid.UUID | None) -> None:
    p.status, p.reference, p.paid_at, p.paid_by_user_id = "paid", reference, utcnow(), user_id
    v = db.scalar(select(Vendor).where(Vendor.tenant_id == p.tenant_id, Vendor.id == p.vendor_id))
    t = db.get(Tenant, p.tenant_id)
    if v is not None:
        subject, text = templates.payout_paid(t.name if t else "Shop", links.money(p.net_minor, p.currency), reference, f"{p.period_start} to {p.period_end}")
        outbox.queue_email(db, v.contact_email, subject, text)


@router.post("/tenants/{tenant_id}/vendors/payouts/{payout_id}/send-mpesa", status_code=202)
def send_mpesa(payout_id: uuid.UUID, body: SendIn, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")),
               db: Session = Depends(get_db), daraja: DarajaClient = Depends(get_daraja)) -> dict:
    settings = get_settings()
    service.require_marketplace(db, ctx.tenant_id)
    p = db.scalar(select(VendorPayout).where(VendorPayout.tenant_id == ctx.tenant_id, VendorPayout.id == payout_id).with_for_update())
    if p is None:
        raise HTTPException(status_code=404, detail="Payout not found")
    service.require_verified_if_policy(db, ctx.tenant, p.vendor_id, "a payout can be sent")
    v = service.get_vendor(db, ctx.tenant_id, p.vendor_id)
    if v.status != "approved":
        raise HTTPException(status_code=409, detail="Only an approved seller can be paid automatically.")
    live = list(db.scalars(select(PayoutDisbursement.status).where(PayoutDisbursement.payout_id == p.id)))
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = db.scalar(select(func.coalesce(func.sum(PayoutDisbursement.amount_minor), 0)).where(
        PayoutDisbursement.tenant_id == ctx.tenant_id, PayoutDisbursement.created_at >= start, PayoutDisbursement.status.in_(b2c_rules.BLOCKING))) or 0
    phone = b2c_rules.normalize_phone(v.contact_phone)
    problem = b2c_rules.send_problem(
        enabled=daraja.b2c_configured, tenant_enabled=bool((ctx.tenant.settings or {}).get("b2c_enabled")), payout_status=p.status, net_minor=p.net_minor,
        confirm_minor=body.confirm_net_minor, phone=phone, live_statuses=live, max_minor=settings.b2c_max_payout_minor,
        sent_today_minor=int(sent_today), daily_cap_minor=settings.b2c_daily_cap_minor,
    )
    if problem:
        raise HTTPException(status_code=422 if "switched on" not in problem else 409, detail=problem)
    d = PayoutDisbursement(tenant_id=ctx.tenant_id, payout_id=p.id, originator_id=b2c_rules.new_originator_id(), phone=phone, amount_minor=p.net_minor,
                           requested_by_user_id=ctx.user.id)
    db.add(d)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A payment for this payout is already in progress.")
    record_audit(db, request, action="vendor.payout_send_requested", entity_type="vendor_payout", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id,
                 meta={"net_minor": p.net_minor, "disbursement": str(d.id)})
    db.commit()  # the attempt is on record before any money can move
    set_rls_tenant(db, ctx.tenant_id)  # the commit ended the transaction that carried the shop scope
    base = settings.mpesa_callback_base_url.rstrip("/")
    sec = _secret(ctx.tenant_id)
    try:
        r = daraja.b2c_pay(originator_id=d.originator_id, phone=phone, amount_kes=p.net_minor // 100, remarks=f"Payout {p.period_start} to {p.period_end}",
                           result_url=f"{base}/payments/mpesa/b2c/result/{ctx.tenant_id}/{sec}", timeout_url=f"{base}/payments/mpesa/b2c/timeout/{ctx.tenant_id}/{sec}")
        d.status, d.conversation_id = "accepted", (r.get("conversation_id") or None)
    except DarajaError as exc:
        d.status = "failed" if exc.definite else "unknown"  # unknown blocks a retry until settled
        d.result_desc = str(exc)[:300]
    record_audit(db, request, action=f"vendor.payout_send_{d.status}", entity_type="vendor_payout", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id,
                 meta={"disbursement": str(d.id)})
    out = disb_out(d)
    db.commit()
    if d.status == "failed":
        raise HTTPException(status_code=502, detail=f"M-Pesa did not accept the payment: {out['result_desc']}")
    return out


@router.get("/tenants/{tenant_id}/vendors/payouts/{payout_id}/disbursements")
def list_disbursements(payout_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(PayoutDisbursement).where(PayoutDisbursement.tenant_id == ctx.tenant_id, PayoutDisbursement.payout_id == payout_id).order_by(PayoutDisbursement.created_at.desc()))
    return {"disbursements": [disb_out(d) for d in rows]}


@router.post("/tenants/{tenant_id}/vendors/disbursements/{disbursement_id}/resolve")
def resolve(disbursement_id: uuid.UUID, body: ResolveIn, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> dict:
    """For a payment Safaricom never confirmed: after checking the shop's M-Pesa statement, say whether the money left."""
    d = db.scalar(select(PayoutDisbursement).where(PayoutDisbursement.tenant_id == ctx.tenant_id, PayoutDisbursement.id == disbursement_id).with_for_update())
    if d is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    if not b2c_rules.can_resolve(d.status):
        raise HTTPException(status_code=409, detail=f"A payment that is {d.status} cannot be settled by hand.")
    p = db.scalar(select(VendorPayout).where(VendorPayout.tenant_id == ctx.tenant_id, VendorPayout.id == d.payout_id).with_for_update())
    if body.outcome == "failed":
        d.status, d.result_desc = "failed", "Marked as not sent after checking the M-Pesa statement."
    elif body.outcome == "paid":
        problem = payout_rules.reference_problem(body.reference)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        d.status, d.receipt, d.result_desc = "succeeded", (body.reference or "").strip().upper()[:32], "Marked as sent after checking the M-Pesa statement."
        if p is not None and p.status == "pending":
            _mark_paid(db, p, d.receipt, ctx.user.id)
    else:
        raise HTTPException(status_code=422, detail="Outcome must be failed or paid.")
    record_audit(db, request, action="vendor.payout_send_resolved", entity_type="vendor_payout", entity_id=d.payout_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"outcome": body.outcome})
    out = disb_out(d)
    db.commit()
    return out


def settle(db: Session, tenant_id: uuid.UUID, payload: dict) -> str:
    """Applies Safaricom's result. Idempotent: only a live, unsettled attempt can change. Returns a short label."""
    parsed = b2c_rules.parse_result(payload)
    if parsed is None:
        return "malformed"
    d = db.scalar(select(PayoutDisbursement).where(PayoutDisbursement.tenant_id == tenant_id, PayoutDisbursement.originator_id == parsed["originator"]).with_for_update())
    if d is None:
        return "unknown"
    if d.status not in ("initiated", "accepted", "unknown"):
        return "duplicate"
    status = b2c_rules.result_status(d.amount_minor, parsed)
    d.status, d.result_code, d.result_desc = status, parsed["code"], parsed["desc"]
    d.conversation_id = d.conversation_id or (parsed["conversation"] or None)
    if status == "succeeded":
        d.receipt = parsed["receipt"]
        p = db.scalar(select(VendorPayout).where(VendorPayout.tenant_id == tenant_id, VendorPayout.id == d.payout_id).with_for_update())
        if p is not None and p.status == "pending":
            _mark_paid(db, p, d.receipt, d.requested_by_user_id)
    return status


@router.post("/payments/mpesa/b2c/result/{tenant_id}/{secret}")
def b2c_result(tenant_id: uuid.UUID, secret: str, request: Request, payload: dict = Body(...), db: Session = Depends(get_db)) -> dict:
    from app.payments import callback_auth as ca

    s = get_settings()
    if not _secret_ok(tenant_id, secret) or not ca.ip_allowed(client_ip(request), s.mpesa_callback_allowed_ips):
        raise HTTPException(status_code=404, detail="Not found")
    set_rls_tenant(db, tenant_id)
    outcome = settle(db, tenant_id, payload)
    if outcome in ("needs_review", "failed", "succeeded"):
        record_audit(db, request, action=f"vendor.payout_send_{outcome}", entity_type="tenant", entity_id=tenant_id, tenant_id=tenant_id, meta={"outcome": outcome})
    db.commit()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.post("/payments/mpesa/b2c/timeout/{tenant_id}/{secret}")
def b2c_timeout(tenant_id: uuid.UUID, secret: str, request: Request, payload: dict = Body(...), db: Session = Depends(get_db)) -> dict:
    """Safaricom gave up waiting. The money may or may not have moved, so the attempt becomes "unknown" and stays blocked until settled."""
    s = get_settings()
    if not _secret_ok(tenant_id, secret) or not callback_auth.ip_allowed(client_ip(request), s.mpesa_callback_allowed_ips):
        raise HTTPException(status_code=404, detail="Not found")
    set_rls_tenant(db, tenant_id)
    res = payload.get("Result") if isinstance(payload.get("Result"), dict) else payload
    oid = str((res or {}).get("OriginatorConversationID") or "")[:64]
    d = db.scalar(select(PayoutDisbursement).where(PayoutDisbursement.tenant_id == tenant_id, PayoutDisbursement.originator_id == oid).with_for_update()) if oid else None
    if d is not None and d.status in ("initiated", "accepted"):
        d.status, d.result_desc = "unknown", "Safaricom timed out. Check the M-Pesa statement, then settle this payment."
    db.commit()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.put("/admin/tenants/{tenant_id}/b2c")
def switch_tenant(tenant_id: uuid.UUID, body: TenantSwitchIn, request: Request, staff: User = Depends(require_platform_role("superadmin")), db: Session = Depends(get_db)) -> dict:
    """Platform team only: lets one shop use automatic seller payouts."""
    t = db.get(Tenant, tenant_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Shop not found")
    t.settings = {**(t.settings or {}), "b2c_enabled": body.enabled}
    record_audit(db, request, action="tenant.b2c_switched", entity_type="tenant", entity_id=t.id, tenant_id=t.id, actor_user_id=staff.id, meta={"enabled": body.enabled})
    db.commit()
    return {"tenant_id": str(t.id), "b2c_enabled": body.enabled}
