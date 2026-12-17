import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db
from app.customers import rules, service
from app.customers.models import Customer
from app.iam.deps import TenantContext, require_permission
from app.orders.models import Order

router = APIRouter(tags=["customers"])


class CustomerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    clear_email: bool = False
    notes: str | None = None
    tags: list[str] | None = None
    marketing_opt_in: bool | None = None


def _out(c: Customer, s: dict) -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {
        "id": str(c.id), "name": c.name, "phone": c.phone, "email": c.email, "tags": c.tags, "marketing_opt_in": c.marketing_opt_in,
        "orders": s["orders"], "spent_minor": s["spent_minor"], "segment": s["segment"],
        "first_order_at": iso(s["first_order_at"]), "last_order_at": iso(s["last_order_at"]), "created_at": c.created_at.isoformat(),
    }


@router.get("/tenants/{tenant_id}/customers")
def list_customers(
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission("customers:read")),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(Customer).where(Customer.tenant_id == ctx.tenant_id)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        # Phones are stored as 2547xxxxxxxx; staff type 07xx..., +2547xx... or part of the number, so match every form.
        digits = "".join(ch for ch in q if ch.isdigit())
        forms = {q.strip()} | ({digits, "254" + digits[1:]} if digits.startswith("0") and len(digits) > 1 else {digits} if digits else set())
        phone_match = [Customer.phone.like(f"%{f}%") for f in forms if f]
        stmt = stmt.where(or_(func.lower(Customer.name).like(like), *phone_match, func.lower(func.coalesce(Customer.email, "")).like(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Customer.created_at.desc(), Customer.id).limit(limit).offset(offset)).all()
    sums = service.summaries(db, ctx.tenant_id, [c.id for c in rows])
    return {"items": [_out(c, sums[c.id]) for c in rows], "total": total, "limit": limit, "offset": offset}


def _get(db: Session, ctx: TenantContext, customer_id: uuid.UUID) -> Customer:
    c = db.scalar(select(Customer).where(Customer.tenant_id == ctx.tenant_id, Customer.id == customer_id))
    if c is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return c


@router.get("/tenants/{tenant_id}/customers/{customer_id}")
def get_customer(customer_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("customers:read")), db: Session = Depends(get_db)) -> dict:
    c = _get(db, ctx, customer_id)
    orders = db.scalars(
        select(Order).where(Order.tenant_id == ctx.tenant_id, Order.customer_id == c.id).order_by(Order.created_at.desc()).limit(50)
    ).all()
    return {
        **_out(c, service.summaries(db, ctx.tenant_id, [c.id])[c.id]), "notes": c.notes,
        "recent_orders": [
            {"id": str(o.id), "number": o.number, "status": o.status, "total_minor": o.total_minor, "currency": o.currency, "created_at": o.created_at.isoformat()}
            for o in orders
        ],
    }


@router.patch("/tenants/{tenant_id}/customers/{customer_id}")
def update_customer(
    customer_id: uuid.UUID, body: CustomerPatch, request: Request,
    ctx: TenantContext = Depends(require_permission("customers:write")), db: Session = Depends(get_db),
) -> dict:
    c = _get(db, ctx, customer_id)
    fields = body.model_fields_set
    if "name" in fields and body.name is not None:
        c.name = body.name.strip()
    if body.email is not None:
        c.email = body.email.lower()
    if body.clear_email:
        c.email = None
    if "notes" in fields:
        note, problem = rules.clean_note(body.notes)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        c.notes = note or ""
    if body.tags is not None:
        tags, problem = rules.clean_tags(body.tags)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        c.tags = tags
    if body.marketing_opt_in is not None:
        c.marketing_opt_in = body.marketing_opt_in
    record_audit(db, request, action="customer.updated", entity_type="customer", entity_id=c.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"fields": sorted(fields)})
    db.commit()
    return {**_out(c, service.summaries(db, ctx.tenant_id, [c.id])[c.id]), "notes": c.notes}
