import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.inventory.models import InventoryBalance
from app.variants import rules
from app.variants.models import ProductVariant


def list_variants(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, *, active_only: bool = False) -> list[ProductVariant]:
    stmt = select(ProductVariant).where(ProductVariant.tenant_id == tenant_id, ProductVariant.product_id == product_id)
    if active_only:
        stmt = stmt.where(ProductVariant.is_active.is_(True))
    return list(db.scalars(stmt.order_by(ProductVariant.created_at, ProductVariant.id)))


def has_active_variants(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> bool:
    return db.scalar(
        select(ProductVariant.id).where(
            ProductVariant.tenant_id == tenant_id, ProductVariant.product_id == product_id, ProductVariant.is_active.is_(True)
        ).limit(1)
    ) is not None


def stock_by_variant(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = db.execute(
        select(InventoryBalance.variant_id, func.coalesce(func.sum(InventoryBalance.on_hand - InventoryBalance.reserved), 0))
        .where(InventoryBalance.tenant_id == tenant_id, InventoryBalance.product_id == product_id, InventoryBalance.variant_id.is_not(None))
        .group_by(InventoryBalance.variant_id)
    )
    return {vid: int(n) for vid, n in rows}


def variant_dict(v: ProductVariant, product: Product, stock: dict[uuid.UUID, int]) -> dict:
    return {
        "id": str(v.id), "options": v.options, "label": rules.label(v.options), "sku": v.sku,
        "price_minor": rules.price_for(product.price_minor, v.price_minor), "own_price_minor": v.price_minor,
        "is_active": v.is_active,
        # None means stock is not tracked for this product, so any quantity can be ordered.
        "available": stock.get(v.id, 0) if product.track_inventory else None,
    }
