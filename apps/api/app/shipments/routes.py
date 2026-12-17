import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.notifications import links, templates
from app.notifications import service as outbox
from app.orders import service as orders
from app.orders.models import Order
from app.shipments import rules
from app.shipments.models import Shipment
from app.tenancy.models import Tenant
from app.webhooks import service as webhooks

router = APIRouter(tags=["shipments"])


class ShipmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    carrier: str = Field(max_length=100)
    tracking_number: str | None = Field(default=None, max_length=100)
    tracking_url: str | None = Field(default=None, max_length=600)
    note: str | None = Field(default=None, max_length=500)
    notify: bool = True


class ShipmentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    carrier: str | None = Field(default=None, max_length=100)
    tracking_number: str | None = Field(default=None, max_length=100)
    tracking_url: str | None = Field(default=None, max_length=600)
    note: str | None = Field(default=None, max_length=500)
    status: str | None = Field(default=None, max_length=12)


def public_out(s: Shipment) -> dict:
    """What a shopper may see."""
    return {"id": str(s.id), "carrier": s.carrier, "tracking_number": s.tracking_number, "tracking_url": s.tracking_url, "status": s.status,
            "shipped_at": s.shipped_at.isoformat(), "delivered_at": s.delivered_at.isoformat() if s.delivered_at else None}


def staff_out(s: Shipment) -> dict:
    return {**public_out(s), "note": s.note}


def for_order(db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID) -> list[Shipment]:
    return list(db.scalars(select(Shipment).where(Shipment.tenant_id == tenant_id, Shipment.order_id == order_id).order_by(Shipment.shipped_at, Shipment.id)).all())


def _order(db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID, *, lock: bool = False) -> Order:
    q = select(Order).where(Order.tenant_id == tenant_id, Order.id == order_id)
    o = db.scalar(q.with_for_update() if lock else q)
    if o is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return o


def _event(s: Shipment, o: Order) -> dict:
    return {"order_number": o.number, **public_out(s)}


@router.get("/tenants/{tenant_id}/orders/{order_id}/shipments")
def list_shipments(order_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db)) -> dict:
    o = _order(db, ctx.tenant_id, order_id)
    return {"order_status": o.status, "carriers": list(rules.CARRIERS), "shipments": [staff_out(s) for s in for_order(db, ctx.tenant_id, o.id)]}


@router.post("/tenants/{tenant_id}/orders/{order_id}/shipments", status_code=201)
def add_shipment(order_id: uuid.UUID, body: ShipmentIn, request: Request, ctx: TenantContext = Depends(require_permission("shipments:write")), db: Session = Depends(get_db)) -> dict:
    o = _order(db, ctx.tenant_id, order_id, lock=True)
    errs = rules.input_problems(body.carrier, body.tracking_number, body.tracking_url)
    if errs:
        raise HTTPException(status_code=422, detail="; ".join(errs))
    why = rules.can_ship(o.status)
    if why:
        raise HTTPException(status_code=422, detail=why)
    have = db.scalar(select(func.count()).select_from(Shipment).where(Shipment.tenant_id == ctx.tenant_id, Shipment.order_id == o.id)) or 0
    if have >= rules.MAX_PER_ORDER:
        raise HTTPException(status_code=422, detail=f"An order can have up to {rules.MAX_PER_ORDER} parcels.")
    if rules.should_dispatch(o.status):
        try:
            orders.transition(db, o, "dispatched", actor_user_id=ctx.user.id, note="Parcel handed to " + (rules.clean(body.carrier, 60) or "courier"))
        except orders.InvalidTransition as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    s = Shipment(tenant_id=ctx.tenant_id, order_id=o.id, carrier=rules.clean(body.carrier, 60) or "", tracking_number=rules.clean(body.tracking_number, 60),
                 tracking_url=rules.clean(body.tracking_url, 500), note=rules.clean(body.note, 300), created_by=ctx.user.id)
    db.add(s)
    db.flush()
    if body.notify and o.customer_email:
        tenant = db.get(Tenant, ctx.tenant_id)
        subject, text = templates.order_shipped(tenant.name if tenant else "the shop", o.number, s.carrier, s.tracking_number, s.tracking_url)
        outbox.queue_email(db, o.customer_email, subject, text)
    webhooks.emit(db, ctx.tenant_id, "shipment.shipped", lambda: _event(s, o))
    record_audit(db, request, action="shipment.created", entity_type="order", entity_id=o.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"carrier": s.carrier})
    db.commit()
    return {**staff_out(s), "order_status": o.status}


@router.patch("/tenants/{tenant_id}/shipments/{shipment_id}")
def update_shipment(shipment_id: uuid.UUID, body: ShipmentPatch, request: Request, ctx: TenantContext = Depends(require_permission("shipments:write")), db: Session = Depends(get_db)) -> dict:
    s = db.scalar(select(Shipment).where(Shipment.tenant_id == ctx.tenant_id, Shipment.id == shipment_id))
    if s is None:
        raise HTTPException(status_code=404, detail="Parcel not found")
    o = _order(db, ctx.tenant_id, s.order_id, lock=True)
    data = body.model_dump(exclude_unset=True)
    carrier = data.get("carrier", s.carrier)
    number = data["tracking_number"] if "tracking_number" in data else s.tracking_number
    url = data["tracking_url"] if "tracking_url" in data else s.tracking_url
    errs = rules.input_problems(carrier, number, url)
    if errs:
        raise HTTPException(status_code=422, detail="; ".join(errs))
    if "status" in data and data["status"] is not None:
        problem = rules.next_status_problem(s.status, data["status"])
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    previous = s.status
    s.carrier, s.tracking_number, s.tracking_url = rules.clean(carrier, 60) or s.carrier, rules.clean(number, 60), rules.clean(url, 500)
    if "note" in data:
        s.note = rules.clean(data["note"], 300)
    new = data.get("status")
    if new and new != previous:
        s.status = new
        s.delivered_at = utcnow() if new == "delivered" else s.delivered_at
        db.flush()
        if new == "delivered":
            webhooks.emit(db, ctx.tenant_id, "shipment.delivered", lambda: _event(s, o))
            if rules.order_should_be_delivered(o.status, [x.status for x in for_order(db, ctx.tenant_id, o.id)]):
                try:
                    orders.transition(db, o, "delivered", actor_user_id=ctx.user.id, note="All parcels delivered")
                except orders.InvalidTransition:
                    pass  # the parcel is still recorded as delivered; the order can be moved by hand
    record_audit(db, request, action="shipment.updated", entity_type="order", entity_id=o.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"status": s.status})
    db.commit()
    return {**staff_out(s), "order_status": o.status}


@router.delete("/tenants/{tenant_id}/shipments/{shipment_id}", status_code=204)
def delete_shipment(shipment_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("shipments:write")), db: Session = Depends(get_db)) -> None:
    s = db.scalar(select(Shipment).where(Shipment.tenant_id == ctx.tenant_id, Shipment.id == shipment_id))
    if s is None:
        raise HTTPException(status_code=404, detail="Parcel not found")
    if s.status != "shipped":
        raise HTTPException(status_code=422, detail="Only a parcel that has not been delivered can be removed.")
    db.delete(s)
    record_audit(db, request, action="shipment.deleted", entity_type="order", entity_id=s.order_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
