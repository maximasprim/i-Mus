import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.catalog.models import Product
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.inventory.models import InventoryBalance, StockMovement
from app.orders.models import OrderItem
from app.variants import rules, service
from app.variants.models import ProductVariant

router = APIRouter(tags=["variants"])


class VariantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    options: dict[str, str]
    sku: str | None = Field(default=None, max_length=80)
    price_minor: int | None = None


class VariantPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str | None = Field(default=None, max_length=80)
    price_minor: int | None = None
    is_active: bool | None = None
    clear_price: bool = False  # explicit, because null alone cannot tell "leave it" from "remove it"


def _product(db: Session, ctx: TenantContext, product_id: uuid.UUID) -> Product:
    p = db.scalar(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.id == product_id))
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return p


def _variant(db: Session, ctx: TenantContext, product_id: uuid.UUID, variant_id: uuid.UUID) -> ProductVariant:
    v = db.scalar(select(ProductVariant).where(
        ProductVariant.tenant_id == ctx.tenant_id, ProductVariant.product_id == product_id, ProductVariant.id == variant_id))
    if v is None:
        raise HTTPException(status_code=404, detail="Variant not found")
    return v


@router.get("/tenants/{tenant_id}/products/{product_id}/variants")
def list_variants(product_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> dict:
    p = _product(db, ctx, product_id)
    stock = service.stock_by_variant(db, ctx.tenant_id, p.id)
    items = [service.variant_dict(v, p, stock) for v in service.list_variants(db, ctx.tenant_id, p.id)]
    return {"items": items}


@router.post("/tenants/{tenant_id}/products/{product_id}/variants", status_code=201)
def create_variant(
    product_id: uuid.UUID, body: VariantIn, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> dict:
    p = _product(db, ctx, product_id)
    options, problem = rules.normalize_options(body.options)
    if problem is None:
        problem = rules.price_problem(body.price_minor)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    existing = service.list_variants(db, ctx.tenant_id, p.id)
    if len(existing) >= rules.MAX_VARIANTS:
        raise HTTPException(status_code=422, detail=f"A product can have at most {rules.MAX_VARIANTS} variants.")
    others = [v.options for v in existing]
    problem = rules.consistent_names(others, options)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if rules.duplicate(others, options):
        raise HTTPException(status_code=409, detail="That combination already exists.")
    v = ProductVariant(
        tenant_id=ctx.tenant_id, product_id=p.id, options=options, combo_key=rules.combo_key(options),
        sku=(body.sku or "").strip() or None, price_minor=body.price_minor,
    )
    db.add(v)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That combination already exists.")
    record_audit(db, request, action="variant.created", entity_type="variant", entity_id=v.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return service.variant_dict(v, p, {})


@router.patch("/tenants/{tenant_id}/products/{product_id}/variants/{variant_id}")
def update_variant(
    product_id: uuid.UUID, variant_id: uuid.UUID, body: VariantPatch, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> dict:
    p = _product(db, ctx, product_id)
    v = _variant(db, ctx, product_id, variant_id)
    fields = body.model_fields_set
    if body.price_minor is not None:
        problem = rules.price_problem(body.price_minor)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        v.price_minor = body.price_minor
    if body.clear_price:
        v.price_minor = None
    if "sku" in fields:
        v.sku = (body.sku or "").strip() or None
    if body.is_active is not None:
        v.is_active = body.is_active
    record_audit(db, request, action="variant.updated", entity_type="variant", entity_id=v.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return service.variant_dict(v, p, service.stock_by_variant(db, ctx.tenant_id, p.id))


@router.delete("/tenants/{tenant_id}/products/{product_id}/variants/{variant_id}", status_code=204)
def delete_variant(
    product_id: uuid.UUID, variant_id: uuid.UUID, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> None:
    v = _variant(db, ctx, product_id, variant_id)
    used = db.scalar(select(OrderItem.id).where(OrderItem.tenant_id == ctx.tenant_id, OrderItem.variant_id == v.id).limit(1))
    stocked = db.scalar(select(InventoryBalance.id).where(InventoryBalance.tenant_id == ctx.tenant_id, InventoryBalance.variant_id == v.id).limit(1)) or db.scalar(
        select(StockMovement.id).where(StockMovement.tenant_id == ctx.tenant_id, StockMovement.variant_id == v.id).limit(1))
    if used or stocked:
        raise HTTPException(status_code=409, detail="This variant has orders or stock history. Deactivate it instead.")
    db.delete(v)
    record_audit(db, request, action="variant.deleted", entity_type="variant", entity_id=variant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
