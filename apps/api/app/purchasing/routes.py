import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.catalog.models import Product
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.inventory import service as inventory
from app.inventory.models import Warehouse
from app.purchasing import rules
from app.purchasing.models import PurchaseOrder, PurchaseOrderCounter, PurchaseOrderLine, Supplier
from app.variants import rules as variant_rules
from app.variants import service as variant_service

router = APIRouter(tags=["purchasing"])


# ---------- suppliers ----------

class SupplierIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    notes: str = Field(default="", max_length=2000)


class SupplierPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    clear_email: bool = False
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


def _supplier_out(s: Supplier) -> dict:
    return {"id": str(s.id), "name": s.name, "phone": s.phone, "email": s.email, "notes": s.notes, "is_active": s.is_active}


@router.get("/tenants/{tenant_id}/suppliers")
def list_suppliers(ctx: TenantContext = Depends(require_permission("inventory:read")), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(Supplier).where(Supplier.tenant_id == ctx.tenant_id).order_by(Supplier.name))
    return {"items": [_supplier_out(s) for s in rows]}


@router.post("/tenants/{tenant_id}/suppliers", status_code=201)
def create_supplier(
    body: SupplierIn, request: Request, ctx: TenantContext = Depends(require_permission("inventory:write")), db: Session = Depends(get_db),
) -> dict:
    s = Supplier(tenant_id=ctx.tenant_id, name=body.name.strip(), phone=(body.phone or "").strip() or None, email=body.email.lower() if body.email else None, notes=body.notes.strip())
    db.add(s)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already have a supplier with that name.")
    record_audit(db, request, action="supplier.created", entity_type="supplier", entity_id=s.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _supplier_out(s)


@router.patch("/tenants/{tenant_id}/suppliers/{supplier_id}")
def update_supplier(
    supplier_id: uuid.UUID, body: SupplierPatch, request: Request,
    ctx: TenantContext = Depends(require_permission("inventory:write")), db: Session = Depends(get_db),
) -> dict:
    s = db.scalar(select(Supplier).where(Supplier.tenant_id == ctx.tenant_id, Supplier.id == supplier_id))
    if s is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    fields = body.model_fields_set
    if body.name is not None:
        s.name = body.name.strip()
    if "phone" in fields:
        s.phone = (body.phone or "").strip() or None
    if body.email is not None:
        s.email = body.email.lower()
    if body.clear_email:
        s.email = None
    if body.notes is not None:
        s.notes = body.notes.strip()
    if body.is_active is not None:
        s.is_active = body.is_active
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already have a supplier with that name.")
    record_audit(db, request, action="supplier.updated", entity_type="supplier", entity_id=s.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _supplier_out(s)


# ---------- purchase orders ----------

class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    quantity: int
    unit_cost_minor: int


class PurchaseOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supplier_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    expected_date: date | None = None
    notes: str = Field(default="", max_length=2000)
    lines: list[LineIn]


class PurchaseOrderPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supplier_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    expected_date: date | None = None
    clear_expected_date: bool = False
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[LineIn] | None = None


class TransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: str


class ReceiveLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line_id: uuid.UUID
    quantity: int


class ReceiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: list[ReceiveLine] = Field(min_length=1, max_length=100)


def _next_number(db: Session, tenant_id: uuid.UUID) -> int:
    if db.get(PurchaseOrderCounter, tenant_id) is None:
        try:
            with db.begin_nested():
                db.add(PurchaseOrderCounter(tenant_id=tenant_id, last_number=0))
                db.flush()
        except IntegrityError:
            pass
    db.execute(
        update(PurchaseOrderCounter).where(PurchaseOrderCounter.tenant_id == tenant_id)
        .values(last_number=PurchaseOrderCounter.last_number + 1).execution_options(synchronize_session=False)
    )
    return int(db.scalar(select(PurchaseOrderCounter.last_number).where(PurchaseOrderCounter.tenant_id == tenant_id)))


def _lines(db: Session, po: PurchaseOrder) -> list[PurchaseOrderLine]:
    return list(db.scalars(
        select(PurchaseOrderLine).where(PurchaseOrderLine.tenant_id == po.tenant_id, PurchaseOrderLine.purchase_order_id == po.id)
        .order_by(PurchaseOrderLine.product_name, PurchaseOrderLine.variant_label, PurchaseOrderLine.id)
    ))


def _out(db: Session, po: PurchaseOrder, *, with_lines: bool = True) -> dict:
    supplier = db.scalar(select(Supplier.name).where(Supplier.tenant_id == po.tenant_id, Supplier.id == po.supplier_id))
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    out = {
        "id": str(po.id), "number": po.number, "status": po.status, "supplier_id": str(po.supplier_id), "supplier_name": supplier,
        "warehouse_id": str(po.warehouse_id), "currency": po.currency, "total_cost_minor": po.total_cost_minor,
        "expected_date": iso(po.expected_date), "notes": po.notes, "ordered_at": iso(po.ordered_at), "closed_at": iso(po.closed_at),
        "created_at": po.created_at.isoformat(),
    }
    if with_lines:
        out["lines"] = [
            {"id": str(ln.id), "product_id": str(ln.product_id), "variant_id": str(ln.variant_id) if ln.variant_id else None,
             "name": ln.product_name, "variant_label": ln.variant_label, "quantity": ln.quantity, "received": ln.received,
             "unit_cost_minor": ln.unit_cost_minor}
            for ln in _lines(db, po)
        ]
    return out


def _supplier(db: Session, ctx: TenantContext, supplier_id: uuid.UUID) -> Supplier:
    s = db.scalar(select(Supplier).where(Supplier.tenant_id == ctx.tenant_id, Supplier.id == supplier_id))
    if s is None:
        raise HTTPException(status_code=422, detail="Choose one of your suppliers.")
    if not s.is_active:
        raise HTTPException(status_code=422, detail="That supplier is switched off.")
    return s


def _warehouse(db: Session, ctx: TenantContext, warehouse_id: uuid.UUID | None) -> Warehouse:
    if warehouse_id is None:
        return inventory.get_default_warehouse(db, ctx.tenant_id)
    w = db.scalar(select(Warehouse).where(Warehouse.tenant_id == ctx.tenant_id, Warehouse.id == warehouse_id))
    if w is None:
        raise HTTPException(status_code=422, detail="Choose one of your warehouses.")
    return w


def _build_lines(db: Session, ctx: TenantContext, po: PurchaseOrder, items: list[LineIn]) -> str:
    """Validates and writes the lines (snapshotting names); returns the currency. Raises 422 on any problem."""
    raw = [{"product_id": i.product_id, "variant_id": i.variant_id, "quantity": i.quantity, "unit_cost_minor": i.unit_cost_minor} for i in items]
    problem = rules.lines_problem(raw)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    products = {p.id: p for p in db.scalars(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.id.in_({i.product_id for i in items})))}
    currencies: set[str] = set()
    for i in items:
        p = products.get(i.product_id)
        if p is None:
            raise HTTPException(status_code=422, detail="One of the products was not found.")
        currencies.add(p.currency)
        label = None
        active = variant_service.list_variants(db, ctx.tenant_id, p.id, active_only=True)
        if i.variant_id is not None:
            v = next((x for x in active if x.id == i.variant_id), None)
            if v is None:
                raise HTTPException(status_code=422, detail=f"Choose a valid option for {p.name}.")
            label = variant_rules.label(v.options)
        elif active:
            raise HTTPException(status_code=422, detail=f"{p.name} has sizes/colours. Choose which one you are buying.")
        db.add(PurchaseOrderLine(
            tenant_id=ctx.tenant_id, purchase_order_id=po.id, product_id=p.id, variant_id=i.variant_id, product_name=p.name,
            variant_label=label, quantity=i.quantity, unit_cost_minor=i.unit_cost_minor,
        ))
    if len(currencies) != 1:
        raise HTTPException(status_code=422, detail="All products on one purchase order must use the same currency.")
    po.total_cost_minor = rules.total_cost(raw)
    return currencies.pop()


def _get(db: Session, ctx: TenantContext, po_id: uuid.UUID) -> PurchaseOrder:
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.tenant_id == ctx.tenant_id, PurchaseOrder.id == po_id))
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return po


@router.get("/tenants/{tenant_id}/purchase-orders")
def list_purchase_orders(
    status: str | None = Query(default=None, max_length=30),
    limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission("inventory:read")), db: Session = Depends(get_db),
) -> dict:
    if status is not None and status not in rules.STATES:
        raise HTTPException(status_code=422, detail="Unknown status")
    stmt = select(PurchaseOrder).where(PurchaseOrder.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(PurchaseOrder.number.desc()).limit(limit).offset(offset)).all()
    return {"items": [_out(db, po, with_lines=False) for po in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/tenants/{tenant_id}/purchase-orders/{po_id}")
def get_purchase_order(po_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("inventory:read")), db: Session = Depends(get_db)) -> dict:
    return _out(db, _get(db, ctx, po_id))


@router.post("/tenants/{tenant_id}/purchase-orders", status_code=201)
def create_purchase_order(
    body: PurchaseOrderIn, request: Request, ctx: TenantContext = Depends(require_permission("inventory:write")), db: Session = Depends(get_db),
) -> dict:
    supplier = _supplier(db, ctx, body.supplier_id)
    warehouse = _warehouse(db, ctx, body.warehouse_id)
    po = PurchaseOrder(
        tenant_id=ctx.tenant_id, number=_next_number(db, ctx.tenant_id), supplier_id=supplier.id, warehouse_id=warehouse.id,
        status="draft", currency="KES", expected_date=body.expected_date, notes=body.notes.strip(),
    )
    db.add(po)
    db.flush()
    po.currency = _build_lines(db, ctx, po, body.lines)
    record_audit(db, request, action="purchase_order.created", entity_type="purchase_order", entity_id=po.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"number": po.number})
    db.commit()
    return _out(db, po)


@router.patch("/tenants/{tenant_id}/purchase-orders/{po_id}")
def update_purchase_order(
    po_id: uuid.UUID, body: PurchaseOrderPatch, request: Request,
    ctx: TenantContext = Depends(require_permission("inventory:write")), db: Session = Depends(get_db),
) -> dict:
    po = _get(db, ctx, po_id)
    if not rules.can_edit(po.status):
        raise HTTPException(status_code=409, detail="Only a draft purchase order can be edited.")
    if body.supplier_id is not None:
        po.supplier_id = _supplier(db, ctx, body.supplier_id).id
    if body.warehouse_id is not None:
        po.warehouse_id = _warehouse(db, ctx, body.warehouse_id).id
    if body.expected_date is not None:
        po.expected_date = body.expected_date
    if body.clear_expected_date:
        po.expected_date = None
    if body.notes is not None:
        po.notes = body.notes.strip()
    if body.lines is not None:
        db.execute(delete(PurchaseOrderLine).where(PurchaseOrderLine.tenant_id == ctx.tenant_id, PurchaseOrderLine.purchase_order_id == po.id))
        db.flush()
        po.currency = _build_lines(db, ctx, po, body.lines)
    record_audit(db, request, action="purchase_order.updated", entity_type="purchase_order", entity_id=po.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _out(db, po)


@router.post("/tenants/{tenant_id}/purchase-orders/{po_id}/transition")
def transition_purchase_order(
    po_id: uuid.UUID, body: TransitionIn, request: Request,
    ctx: TenantContext = Depends(require_permission("inventory:write")), db: Session = Depends(get_db),
) -> dict:
    po = _get(db, ctx, po_id)
    problem = rules.can_transition(po.status, body.to)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    previous = po.status
    po.status = body.to
    now = utcnow()
    if body.to == "ordered":
        po.ordered_at = now
    else:
        po.closed_at = now
    record_audit(
        db, request, action="purchase_order.status", entity_type="purchase_order", entity_id=po.id, tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id, meta={"from": previous, "to": body.to},
    )
    db.commit()
    return _out(db, po)


@router.post("/tenants/{tenant_id}/purchase-orders/{po_id}/receive")
def receive(
    po_id: uuid.UUID, body: ReceiveIn, request: Request,
    ctx: TenantContext = Depends(require_permission("inventory:write")), db: Session = Depends(get_db),
) -> dict:
    """Books arrived units into the PO's warehouse. All lines are applied or none are."""
    po = _get(db, ctx, po_id)
    problem = rules.can_receive(po.status)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    ids = [r.line_id for r in body.lines]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Each line can appear only once per delivery.")
    warehouse = db.scalar(select(Warehouse).where(Warehouse.tenant_id == ctx.tenant_id, Warehouse.id == po.warehouse_id))
    lines = {ln.id: ln for ln in _lines(db, po)}
    for r in body.lines:
        ln = lines.get(r.line_id)
        if ln is None:
            raise HTTPException(status_code=422, detail="That line is not on this purchase order.")
        problem = rules.receive_problem(ln.quantity, ln.received, r.quantity)
        if problem:
            raise HTTPException(status_code=422, detail=f"{ln.product_name}: {problem}")
        res = db.execute(  # guards against two deliveries being booked at once
            update(PurchaseOrderLine)
            .where(PurchaseOrderLine.id == ln.id, PurchaseOrderLine.received + r.quantity <= PurchaseOrderLine.quantity)
            .values(received=PurchaseOrderLine.received + r.quantity).execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise HTTPException(status_code=409, detail="This purchase order changed while you were receiving. Reload and try again.")
        product = db.scalar(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.id == ln.product_id))
        inventory.adjust_stock(
            db, tenant_id=ctx.tenant_id, product=product, warehouse=warehouse, delta=r.quantity,
            reason=f"Purchase order {po.number}", actor_user_id=ctx.user.id, variant_id=ln.variant_id,
        )
    db.flush()
    db.expire_all()
    po = _get(db, ctx, po_id)
    fresh = [{"quantity": ln.quantity, "received": ln.received} for ln in _lines(db, po)]
    po.status = rules.status_after_receipt(fresh)
    if po.status == "received":
        po.closed_at = utcnow()
    record_audit(
        db, request, action="purchase_order.received", entity_type="purchase_order", entity_id=po.id, tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id, meta={"units": sum(r.quantity for r in body.lines)},
    )
    db.commit()
    return _out(db, po)
