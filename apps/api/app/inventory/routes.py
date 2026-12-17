import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.catalog.models import Product
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.inventory import service
from app.inventory.models import InventoryBalance, StockMovement, Warehouse
from app.variants import rules as variant_rules
from app.variants.models import ProductVariant
from app.variants.service import has_active_variants as has_variants

router = APIRouter(tags=["inventory"])


class WarehouseIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class AdjustIn(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None  # required when the product has variants
    warehouse_id: uuid.UUID | None = None  # default warehouse if omitted
    delta: int = Field(ge=-1_000_000, le=1_000_000)
    reason: str | None = Field(default=None, max_length=200)


def _warehouse_out(w: Warehouse) -> dict:
    return {"id": str(w.id), "name": w.name, "is_default": w.is_default}


@router.post("/tenants/{tenant_id}/warehouses", status_code=201)
def create_warehouse(
    body: WarehouseIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("inventory:write")),
    db: Session = Depends(get_db),
) -> dict:
    has_any = db.scalar(select(Warehouse.id).where(Warehouse.tenant_id == ctx.tenant_id).limit(1)) is not None
    wh = Warehouse(tenant_id=ctx.tenant_id, name=body.name.strip(), is_default=not has_any)
    db.add(wh)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A warehouse with that name already exists")
    record_audit(db, request, action="warehouse.created", entity_type="warehouse", entity_id=wh.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _warehouse_out(wh)


@router.get("/tenants/{tenant_id}/warehouses")
def list_warehouses(ctx: TenantContext = Depends(require_permission("inventory:read")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Warehouse).where(Warehouse.tenant_id == ctx.tenant_id).order_by(Warehouse.name))
    return [_warehouse_out(w) for w in rows]


@router.post("/tenants/{tenant_id}/inventory/adjust")
def adjust(
    body: AdjustIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("inventory:write")),
    db: Session = Depends(get_db),
) -> dict:
    if body.delta == 0:
        raise HTTPException(status_code=422, detail="delta must not be zero")
    product = db.scalar(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.id == body.product_id))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if body.variant_id is not None:
        if db.scalar(select(ProductVariant.id).where(
            ProductVariant.tenant_id == ctx.tenant_id, ProductVariant.product_id == product.id, ProductVariant.id == body.variant_id
        )) is None:
            raise HTTPException(status_code=404, detail="Variant not found")
    elif has_variants(db, ctx.tenant_id, product.id):
        raise HTTPException(status_code=422, detail="This product has variants. Choose which variant to adjust.")
    if body.warehouse_id:
        warehouse = db.scalar(select(Warehouse).where(Warehouse.tenant_id == ctx.tenant_id, Warehouse.id == body.warehouse_id))
        if warehouse is None:
            raise HTTPException(status_code=404, detail="Warehouse not found")
    else:
        warehouse = service.get_default_warehouse(db, ctx.tenant_id)
    try:
        bal = service.adjust_stock(
            db, tenant_id=ctx.tenant_id, product=product, warehouse=warehouse, delta=body.delta, reason=body.reason, actor_user_id=ctx.user.id,
            variant_id=body.variant_id,
        )
    except service.StockConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    record_audit(
        db, request, action="inventory.adjusted", entity_type="product", entity_id=product.id, tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id, meta={"delta": body.delta, "warehouse_id": str(warehouse.id)},
    )
    db.commit()
    return {"product_id": str(product.id), "variant_id": str(body.variant_id) if body.variant_id else None, "warehouse_id": str(warehouse.id), "on_hand": bal.on_hand, "reserved": bal.reserved, "available": bal.on_hand - bal.reserved}


@router.get("/tenants/{tenant_id}/inventory")
def list_inventory(
    product_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(InventoryBalance, Product.name, Warehouse.name).join(
        Product, (Product.tenant_id == InventoryBalance.tenant_id) & (Product.id == InventoryBalance.product_id)
    ).join(Warehouse, (Warehouse.tenant_id == InventoryBalance.tenant_id) & (Warehouse.id == InventoryBalance.warehouse_id)).where(
        InventoryBalance.tenant_id == ctx.tenant_id
    )
    if product_id:
        stmt = stmt.where(InventoryBalance.product_id == product_id)
    rows = db.execute(stmt.order_by(Product.name, Warehouse.name).limit(limit).offset(offset)).all()
    vids = [b.variant_id for b, _, _ in rows if b.variant_id]
    labels = {
        v.id: variant_rules.label(v.options)
        for v in db.scalars(select(ProductVariant).where(ProductVariant.tenant_id == ctx.tenant_id, ProductVariant.id.in_(vids)))
    } if vids else {}
    return {
        "items": [
            {
                "product_id": str(b.product_id), "variant_id": str(b.variant_id) if b.variant_id else None, "variant_label": labels.get(b.variant_id), "product_name": pname, "warehouse_id": str(b.warehouse_id), "warehouse_name": wname,
                "on_hand": b.on_hand, "reserved": b.reserved, "available": b.on_hand - b.reserved,
            }
            for b, pname, wname in rows
        ],
        "limit": limit, "offset": offset,
    }


@router.get("/tenants/{tenant_id}/inventory/movements")
def list_movements(
    product_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(StockMovement).where(StockMovement.tenant_id == ctx.tenant_id)
    if product_id:
        stmt = stmt.where(StockMovement.product_id == product_id)
    rows = db.scalars(stmt.order_by(StockMovement.created_at.desc(), StockMovement.id).limit(limit).offset(offset)).all()
    return {
        "items": [
            {"id": str(m.id), "product_id": str(m.product_id), "variant_id": str(m.variant_id) if m.variant_id else None, "warehouse_id": str(m.warehouse_id), "delta": m.delta, "kind": m.kind,
             "reason": m.reason, "order_id": str(m.order_id) if m.order_id else None, "created_at": m.created_at.isoformat()}
            for m in rows
        ],
        "limit": limit, "offset": offset,
    }
