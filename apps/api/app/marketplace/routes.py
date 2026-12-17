import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.catalog import service as catalog_service
from app.catalog.models import Product
from app.core.db import get_db, utcnow
from app.notifications import links, templates
from app.notifications import service as outbox
from app.core.netinfo import client_ip
from app.core.ratelimit import limiter
from app.iam.deps import TenantContext, require_permission
from app.analytics import rules as range_rules
from app.core import pdf_docs
from app.marketplace import payout_rules, rules, service, statement_rules
from app.marketplace import document_rules
from app.marketplace import b2c_rules
from app.marketplace.models import PayoutDisbursement, Vendor, VendorDocument, VendorPayout
from app.marketplace.visibility import vendor_allows_sale
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["marketplace"])

APPLY_IP_LIMIT = (5, 3600)
APPLY_SHOP_LIMIT = (30, 86400)


class ApplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    slug: str = Field(max_length=60)
    contact_email: str = Field(max_length=320)
    contact_phone: str | None = Field(default=None, max_length=30)
    description: str = Field(default="", max_length=3000)


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject", "suspend", "reactivate"]
    commission_bps: int | None = None
    note: str = Field(default="", max_length=300)


class CommissionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commission_bps: int


def _public_tenant(db: Session, tenant: Tenant) -> Tenant:
    """Public vendor pages exist only for shops whose plan includes the marketplace."""
    if not service.marketplace_enabled(db, tenant.id):
        raise HTTPException(status_code=404, detail="Not found")
    return tenant


@router.post("/storefront/vendors/apply", status_code=201)
def apply(body: ApplyIn, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    _public_tenant(db, tenant)
    for key, (limit, window) in ((f"vapply-ip:{tenant.id}:{client_ip(request)}", APPLY_IP_LIMIT), (f"vapply-shop:{tenant.id}", APPLY_SHOP_LIMIT)):
        if not limiter.allow(key, limit, window):
            raise HTTPException(status_code=429, detail="Too many applications. Try again later.")
    v = service.apply(db, tenant.id, body.model_dump())
    record_audit(db, request, action="vendor.applied", entity_type="vendor", entity_id=v.id, tenant_id=tenant.id)
    db.commit()
    return {"status": "applied", "message": "Thank you. The shop will review your application and contact you."}


@router.get("/storefront/vendors")
def public_vendors(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    _public_tenant(db, tenant)
    rows = db.scalars(select(Vendor).where(Vendor.tenant_id == tenant.id, Vendor.status == "approved").order_by(Vendor.name))
    return {"vendors": [service.vendor_out(v) for v in rows]}


@router.get("/storefront/vendors/{slug}")
def public_vendor(
    slug: str, limit: int = Query(default=24, ge=1, le=100), offset: int = Query(default=0, ge=0),
    tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db),
) -> dict:
    _public_tenant(db, tenant)
    v = db.scalar(select(Vendor).where(Vendor.tenant_id == tenant.id, Vendor.slug == slug, Vendor.status == "approved"))
    if v is None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    stmt = select(Product).where(Product.tenant_id == tenant.id, Product.vendor_id == v.id, Product.status == "published")
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Product.created_at.desc(), Product.id).limit(limit).offset(offset)).all()
    return {"vendor": service.vendor_out(v), "products": [catalog_service.product_out(db, p).model_dump(mode="json") for p in rows], "total": total}


def tenant_name(db: Session, tenant_id: uuid.UUID) -> str:
    t = db.get(Tenant, tenant_id)
    return t.name if t else "the shop"


@router.get("/tenants/{tenant_id}/vendors/statements")
def statements(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db),
) -> dict:
    """Per-seller sales and commission for orders paid in the period, less refunds recorded in it. No money moves."""
    s, e, problem = range_rules.parse_range(start, end, range_rules.day_of(utcnow()))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    lo, hi = range_rules.utc_bounds(s, e)
    stmts = service.vendor_statements(db, ctx.tenant_id, lo, hi)
    return {"from": s.isoformat(), "to": e.isoformat(), "currency": "KES", "statements": stmts, "totals": statement_rules.totals(stmts),
            "notes": ["Nothing is paid out from here; record a payout to track what the shop paid.", "Refunds recorded in the period are subtracted, shared across an order's items by value.", "Commission uses each seller's current rate."]}


class PolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    require_verified_sellers: bool


@router.get("/tenants/{tenant_id}/vendors/policy")
def get_policy(ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db)) -> dict:
    service.require_marketplace(db, ctx.tenant_id)
    return {"require_verified_sellers": service.verification_required(ctx.tenant), "required_documents": list(document_rules.REQUIRED)}


@router.put("/tenants/{tenant_id}/vendors/policy")
def set_policy(body: PolicyIn, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> dict:
    """When on, a seller's products cannot be published, and no payout recorded for them, until an identity document and a
    business registration have been accepted. Products already live are not touched."""
    service.require_marketplace(db, ctx.tenant_id)
    ctx.tenant.settings = {**(ctx.tenant.settings or {}), "require_verified_sellers": body.require_verified_sellers}
    record_audit(db, request, action="vendor.policy_changed", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"require_verified_sellers": body.require_verified_sellers})
    db.commit()
    return {"require_verified_sellers": body.require_verified_sellers, "required_documents": list(document_rules.REQUIRED)}


@router.get("/tenants/{tenant_id}/vendors/statements.pdf")
def statements_pdf(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db),
) -> Response:
    s, e, problem = range_rules.parse_range(start, end, range_rules.day_of(utcnow()))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    lo, hi = range_rules.utc_bounds(s, e)
    stmts = service.vendor_statements(db, ctx.tenant_id, lo, hi)
    body = pdf_docs.statement_pdf(ctx.tenant.name, s.isoformat(), e.isoformat(), ctx.tenant.currency or "KES", stmts, statement_rules.totals(stmts))
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="seller-statements-{s.isoformat()}-{e.isoformat()}.pdf"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.get("/tenants/{tenant_id}/vendors")
def list_vendors(
    status: Literal["applied", "approved", "rejected", "suspended"] | None = None,
    ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db),
) -> dict:
    stmt = select(Vendor).where(Vendor.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(Vendor.status == status)
    rows = list(db.scalars(stmt.order_by(Vendor.created_at.desc()).limit(200)))
    docs: dict[str, list[dict]] = {}
    for vid, kind, status in db.execute(select(VendorDocument.vendor_id, VendorDocument.kind, VendorDocument.status).where(VendorDocument.tenant_id == ctx.tenant_id)):
        docs.setdefault(str(vid), []).append({"kind": kind, "status": status})
    pending = {vid: sum(1 for d in ds if d["status"] == "pending") for vid, ds in docs.items()}
    return {"enabled": service.marketplace_enabled(db, ctx.tenant_id), "default_commission_bps": rules.DEFAULT_COMMISSION_BPS,
            "max_commission_bps": rules.MAX_COMMISSION_BPS,
            "vendors": [{**service.vendor_out(v, staff=True), "verified": document_rules.verification(docs.get(str(v.id), []))["verified"], "documents_pending": pending.get(str(v.id), 0)} for v in rows]}


@router.post("/tenants/{tenant_id}/vendors/{vendor_id}/decision")
def decide(
    vendor_id: uuid.UUID, body: DecisionIn, request: Request,
    ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db),
) -> dict:
    service.require_marketplace(db, ctx.tenant_id)
    v = service.get_vendor(db, ctx.tenant_id, vendor_id)
    service.decide(db, v, decision=body.decision, commission_bps=body.commission_bps, note=body.note, user_id=ctx.user.id)
    record_audit(db, request, action=f"vendor.{body.decision}", entity_type="vendor", entity_id=v.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"commission_bps": v.commission_bps})
    subject, text = templates.vendor_decision(tenant_name(db, ctx.tenant_id), v.status, v.decision_note)
    outbox.queue_email(db, v.contact_email, subject, text)
    out = service.vendor_out(v, staff=True)
    db.commit()
    return out


@router.patch("/tenants/{tenant_id}/vendors/{vendor_id}/commission")
def set_commission(
    vendor_id: uuid.UUID, body: CommissionIn, request: Request,
    ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db),
) -> dict:
    service.require_marketplace(db, ctx.tenant_id)
    problem = rules.commission_problem(body.commission_bps)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    v = service.get_vendor(db, ctx.tenant_id, vendor_id)
    v.commission_bps = body.commission_bps
    record_audit(db, request, action="vendor.commission_changed", entity_type="vendor", entity_id=v.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"commission_bps": body.commission_bps})
    out = service.vendor_out(v, staff=True)
    db.commit()
    return out


# ---------- seller payouts (records of what the shop paid; no money moves here) ----------

class PayoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vendor_id: uuid.UUID
    start: str = Field(alias="from", max_length=10)
    end: str = Field(alias="to", max_length=10)


class PaidIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: str = Field(max_length=40)


def payout_out(p: VendorPayout, vendor_name: str = "") -> dict:
    return {
        "id": str(p.id), "vendor_id": str(p.vendor_id), "vendor": vendor_name, "from": p.period_start.isoformat(), "to": p.period_end.isoformat(),
        "currency": p.currency, "units": p.units, "gross_minor": p.gross_minor, "refund_minor": p.refund_minor, "commission_bps": p.commission_bps,
        "commission_minor": p.commission_minor, "net_minor": p.net_minor, "status": p.status, "reference": p.reference,
        "paid_at": p.paid_at.isoformat() if p.paid_at else None, "created_at": p.created_at.isoformat(),
    }


@router.get("/tenants/{tenant_id}/vendors/payouts")
def list_payouts(
    status: Literal["pending", "paid", "cancelled"] | None = None,
    ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db),
) -> dict:
    stmt = select(VendorPayout, Vendor.name).join(Vendor, (Vendor.tenant_id == VendorPayout.tenant_id) & (Vendor.id == VendorPayout.vendor_id)).where(VendorPayout.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(VendorPayout.status == status)
    out = [payout_out(p, n) for p, n in db.execute(stmt.order_by(VendorPayout.created_at.desc()).limit(200))]
    # Latest M-Pesa payment attempt per payout (if any), so the dashboard can show its state.
    latest: dict[str, PayoutDisbursement] = {}
    for d in db.scalars(select(PayoutDisbursement).where(PayoutDisbursement.tenant_id == ctx.tenant_id).order_by(PayoutDisbursement.created_at)):
        latest[str(d.payout_id)] = d
    for o in out:
        d = latest.get(o["id"])
        o["disbursement"] = {"id": str(d.id), "status": d.status, "result_desc": d.result_desc, "receipt": d.receipt} if d else None
    from app.core.config import get_settings

    return {"payouts": out, "b2c_available": bool(get_settings().mpesa_b2c_enabled and (ctx.tenant.settings or {}).get("b2c_enabled"))}


@router.post("/tenants/{tenant_id}/vendors/payouts", status_code=201)
def create_payout(body: PayoutIn, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> dict:
    """Records what the shop owes this seller for a finished period. Refuses overlapping periods so a sale is never owed twice."""
    service.require_marketplace(db, ctx.tenant_id)
    v = service.get_vendor(db, ctx.tenant_id, body.vendor_id)
    service.require_verified_if_policy(db, ctx.tenant, v.id, "a payout can be recorded")
    s, e, problem = range_rules.parse_range(body.start, body.end, range_rules.day_of(utcnow()))
    problem = problem or payout_rules.period_problem(s, e, range_rules.day_of(utcnow()))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    existing = [(p.period_start, p.period_end) for p in db.scalars(select(VendorPayout).where(VendorPayout.tenant_id == ctx.tenant_id, VendorPayout.vendor_id == v.id, VendorPayout.status != "cancelled"))]
    if payout_rules.overlaps(s, e, existing):
        raise HTTPException(status_code=409, detail="This seller already has a payout that covers some of those days.")
    lo, hi = range_rules.utc_bounds(s, e)
    stmts = service.vendor_statements(db, ctx.tenant_id, lo, hi, only_vendor=v.id)
    st = stmts[0] if stmts else None
    if st is None or st["net_to_seller_minor"] <= 0:
        raise HTTPException(status_code=422, detail="Nothing is owed to this seller for that period.")
    tenant = db.get(Tenant, ctx.tenant_id)
    p = VendorPayout(
        tenant_id=ctx.tenant_id, vendor_id=v.id, period_start=s, period_end=e, currency=tenant.currency if tenant else "KES", units=st["units"],
        gross_minor=st["gross_minor"], refund_minor=st["refund_minor"], commission_bps=st["commission_bps"], commission_minor=st["commission_minor"],
        net_minor=st["net_to_seller_minor"], created_by_user_id=ctx.user.id,
    )
    db.add(p)
    db.flush()
    record_audit(db, request, action="vendor.payout_created", entity_type="vendor_payout", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"net_minor": p.net_minor})
    out = payout_out(p, v.name)
    db.commit()
    return out


def _payout(db: Session, tenant_id: uuid.UUID, payout_id: uuid.UUID) -> VendorPayout:
    p = db.scalar(select(VendorPayout).where(VendorPayout.tenant_id == tenant_id, VendorPayout.id == payout_id))
    if p is None:
        raise HTTPException(status_code=404, detail="Payout not found")
    return p


@router.post("/tenants/{tenant_id}/vendors/payouts/{payout_id}/paid")
def mark_paid(payout_id: uuid.UUID, body: PaidIn, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> dict:
    p = _payout(db, ctx.tenant_id, payout_id)
    if db.scalar(select(func.count()).select_from(PayoutDisbursement).where(PayoutDisbursement.payout_id == p.id, PayoutDisbursement.status.in_(b2c_rules.BLOCKING))):
        raise HTTPException(status_code=409, detail="An M-Pesa payment exists for this payout. Check its status first.")
    if not payout_rules.can_transition(p.status, "paid"):
        raise HTTPException(status_code=409, detail=f"A payout that is {p.status} cannot be marked paid.")
    problem = payout_rules.reference_problem(body.reference)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    p.status, p.reference, p.paid_at, p.paid_by_user_id = "paid", body.reference.strip(), utcnow(), ctx.user.id
    v = service.get_vendor(db, ctx.tenant_id, p.vendor_id)
    subject, text = templates.payout_paid(tenant_name(db, ctx.tenant_id), links.money(p.net_minor, p.currency), p.reference, f"{p.period_start} to {p.period_end}")
    outbox.queue_email(db, v.contact_email, subject, text)
    record_audit(db, request, action="vendor.payout_paid", entity_type="vendor_payout", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"net_minor": p.net_minor})
    out = payout_out(p, v.name)
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/vendors/payouts/{payout_id}/cancel")
def cancel_payout(payout_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> dict:
    p = _payout(db, ctx.tenant_id, payout_id)
    if db.scalar(select(func.count()).select_from(PayoutDisbursement).where(PayoutDisbursement.payout_id == p.id, PayoutDisbursement.status.in_(b2c_rules.BLOCKING))):
        raise HTTPException(status_code=409, detail="An M-Pesa payment exists for this payout. Check its status first.")
    if not payout_rules.can_transition(p.status, "cancelled"):
        raise HTTPException(status_code=409, detail=f"A payout that is {p.status} cannot be cancelled.")
    p.status = "cancelled"
    record_audit(db, request, action="vendor.payout_cancelled", entity_type="vendor_payout", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    out = payout_out(p)
    db.commit()
    return out
