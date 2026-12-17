import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.billing.service import get_entitlements
from app.core.db import utcnow
from app.marketplace import document_rules, part_rules, rules, statement_rules
from app.catalog.models import Product
from app.marketplace.models import OrderPart, Vendor, VendorDocument
from app.orders.models import OrderItem
from app.payments.models import LedgerEntry


def marketplace_enabled(db: Session, tenant_id: uuid.UUID) -> bool:
    return get_entitlements(db, tenant_id).allows("marketplace")


def require_marketplace(db: Session, tenant_id: uuid.UUID) -> None:
    if not marketplace_enabled(db, tenant_id):
        raise HTTPException(status_code=403, detail="Your plan does not include the marketplace.")


def vendor_out(v: Vendor, *, staff: bool = False) -> dict:
    out = {"id": str(v.id), "name": v.name, "slug": v.slug, "description": v.description}
    if staff:
        out.update({
            "status": v.status, "contact_email": v.contact_email, "contact_phone": v.contact_phone, "commission_bps": v.commission_bps,
            "decision_note": v.decision_note, "created_at": v.created_at.isoformat(),
            "decided_at": v.decided_at.isoformat() if v.decided_at else None, "has_login": v.user_id is not None,
        })
    return out


def get_vendor(db: Session, tenant_id: uuid.UUID, vendor_id: uuid.UUID) -> Vendor:
    v = db.scalar(select(Vendor).where(Vendor.tenant_id == tenant_id, Vendor.id == vendor_id))
    if v is None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    return v


def apply(db: Session, tenant_id: uuid.UUID, data: dict) -> Vendor:
    clean, errs = rules.validate_application(data)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": errs})
    if db.scalar(select(Vendor.id).where(Vendor.tenant_id == tenant_id, func.lower(Vendor.contact_email) == clean["contact_email"], Vendor.status.in_(("applied", "approved", "suspended")))):
        raise HTTPException(status_code=409, detail="An application or seller account already exists for that email.")
    if db.scalar(select(Vendor.id).where(Vendor.tenant_id == tenant_id, Vendor.slug == clean["slug"])):
        raise HTTPException(status_code=409, detail="That shop address is taken. Choose another.")
    v = Vendor(tenant_id=tenant_id, status="applied", commission_bps=rules.DEFAULT_COMMISSION_BPS, **clean)
    db.add(v)
    db.flush()
    return v


def decide(db: Session, v: Vendor, *, decision: str, commission_bps: int | None, note: str, user_id: uuid.UUID) -> Vendor:
    target = {"approve": "approved", "reactivate": "approved", "reject": "rejected", "suspend": "suspended"}[decision]
    if not rules.can_transition(v.status, target):
        raise HTTPException(status_code=409, detail=f"A vendor that is {v.status} cannot be moved to {target}.")
    if commission_bps is not None:
        problem = rules.commission_problem(commission_bps)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        v.commission_bps = commission_bps
    v.status = target
    v.decision_note = note.strip()[:300]
    v.decided_by_user_id = user_id
    v.decided_at = utcnow()
    return v


def check_listable_vendor(db: Session, tenant_id: uuid.UUID, vendor_id: uuid.UUID) -> Vendor:
    """For assigning a product to a vendor: the shop must run the marketplace and the vendor must be approved."""
    require_marketplace(db, tenant_id)
    v = db.scalar(select(Vendor).where(Vendor.tenant_id == tenant_id, Vendor.id == vendor_id))
    if v is None:
        raise HTTPException(status_code=422, detail="vendor_id: vendor not found")
    if v.status != "approved":
        raise HTTPException(status_code=422, detail="Only an approved vendor can have products listed.")
    return v


def verification_required(tenant) -> bool:
    return bool((tenant.settings or {}).get("require_verified_sellers"))


def require_verified_if_policy(db: Session, tenant, vendor_id: uuid.UUID, action: str) -> None:
    """When the shop has chosen to require verified sellers, `action` (publishing their products, recording payouts) is refused until
    an identity document and a business registration have been accepted."""
    if not verification_required(tenant):
        return
    docs = [{"kind": k, "status": st} for k, st in db.execute(select(VendorDocument.kind, VendorDocument.status).where(VendorDocument.tenant_id == tenant.id, VendorDocument.vendor_id == vendor_id))]
    v = document_rules.verification(docs)
    if not v["verified"]:
        raise HTTPException(status_code=409, detail={"code": "seller_not_verified", "message": f"This shop requires verified sellers before {action}. Still missing an accepted: {', '.join(v['missing_labels'])}.", "missing": v["missing"]})


def vendor_statements(db: Session, tenant_id: uuid.UUID, lo, hi, only_vendor: uuid.UUID | None = None) -> list[dict]:
    """Per-seller sales (orders whose sale was recorded in [lo, hi)) less refunds recorded in [lo, hi), shared across each order's lines by value."""
    def ledger(kind: str):
        return select(LedgerEntry.order_id, func.sum(LedgerEntry.amount_minor)).where(
            LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == kind, LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi
        ).group_by(LedgerEntry.order_id)

    sold = {oid for oid, _ in db.execute(ledger("sale"))}
    refunded = {oid: -int(total) for oid, total in db.execute(ledger("refund"))}
    order_ids = sold | set(refunded)
    lines_by_order: dict = {}
    if order_ids:
        for oid, vid, qty, line in db.execute(
            select(OrderItem.order_id, Product.vendor_id, OrderItem.quantity, OrderItem.line_total_minor)
            .join(Product, (Product.tenant_id == OrderItem.tenant_id) & (Product.id == OrderItem.product_id))
            .where(OrderItem.tenant_id == tenant_id, OrderItem.order_id.in_(order_ids))
        ):
            lines_by_order.setdefault(oid, []).append({"vendor_id": str(vid) if vid else None, "units": int(qty), "line_minor": int(line)})
    rows: list[dict] = []
    for oid, lines in lines_by_order.items():
        if oid in sold:
            rows += [{"vendor_id": ln["vendor_id"], "units": ln["units"], "gross_minor": ln["line_minor"]} for ln in lines]
        if oid in refunded:
            rows += [{"vendor_id": v, "refund_minor": amt} for v, amt in statement_rules.refund_shares(lines, refunded[oid]).items()]
    q = select(Vendor).where(Vendor.tenant_id == tenant_id)
    if only_vendor:
        q = q.where(Vendor.id == only_vendor)
    vendors = {str(v.id): {"name": v.name, "commission_bps": v.commission_bps} for v in db.scalars(q)}
    return statement_rules.build_statements(rows, vendors)


def allocate_order(db: Session, order) -> int:
    """Creates one part per seller that has lines on this order (the "child orders"). Safe to call twice. Returns how many were created."""
    rows = db.execute(
        select(OrderItem.product_name, OrderItem.variant_label, OrderItem.quantity, OrderItem.unit_price_minor, Product.vendor_id)
        .join(Product, (Product.tenant_id == OrderItem.tenant_id) & (Product.id == OrderItem.product_id))
        .where(OrderItem.tenant_id == order.tenant_id, OrderItem.order_id == order.id)
    ).all()
    groups = part_rules.group_lines([
        {"vendor_id": str(v) if v else None, "name": n, "variant_label": lbl, "quantity": q, "unit_price_minor": u} for n, lbl, q, u, v in rows
    ])
    if not groups:
        return 0
    have = {str(v) for v in db.scalars(select(OrderPart.vendor_id).where(OrderPart.tenant_id == order.tenant_id, OrderPart.order_id == order.id))}
    made = 0
    for vid, g in groups.items():
        if vid in have:
            continue
        db.add(OrderPart(tenant_id=order.tenant_id, order_id=order.id, vendor_id=uuid.UUID(vid), lines=g["lines"], units=g["units"], gross_minor=g["gross_minor"]))
        made += 1
    return made
