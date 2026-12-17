"""Catalog domain logic. Every query here is scoped by tenant_id."""

import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.catalog import product_rules
from app.catalog.models import (
    ProductImage,
    AttributeDefinition,
    Category,
    CategoryAttribute,
    Product,
    ProductAttributeValue,
)
from app.catalog.schemas import ImageOut, ProductOut, VariantOut
from app.marketplace.models import Vendor
from app.variants import rules as variant_rules
from app.variants import service as variant_service


def unprocessable(errors: list[str]) -> HTTPException:
    return HTTPException(status_code=422, detail={"errors": errors})


def get_category(db: Session, tenant_id: uuid.UUID, category_id: uuid.UUID) -> Category | None:
    return db.scalar(select(Category).where(Category.tenant_id == tenant_id, Category.id == category_id))


def attributes_for_category(
    db: Session, tenant_id: uuid.UUID, category_id: uuid.UUID | None
) -> dict[str, AttributeDefinition]:
    if category_id is None:
        return {}
    rows = db.scalars(
        select(AttributeDefinition)
        .join(
            CategoryAttribute,
            (CategoryAttribute.tenant_id == AttributeDefinition.tenant_id)
            & (CategoryAttribute.attribute_id == AttributeDefinition.id),
        )
        .where(CategoryAttribute.tenant_id == tenant_id, CategoryAttribute.category_id == category_id)
    ).all()
    return {a.code: a for a in rows}


def _coerce(defn: AttributeDefinition, raw: Any) -> dict[str, Any]:
    """Validates one value against its definition; returns the value column(s) to store."""
    t = defn.data_type
    if t == "text":
        if not isinstance(raw, str) or len(raw) > 2000:
            raise ValueError("must be text up to 2000 characters")
        return {"value_text": raw}
    if t == "select":
        if not isinstance(raw, str) or raw not in (defn.options or []):
            raise ValueError(f"must be one of {defn.options}")
        return {"value_text": raw}
    if t == "number":
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str, Decimal)):
            raise ValueError("must be a number")
        try:
            d = Decimal(str(raw))
        except InvalidOperation:
            raise ValueError("must be a number")
        if not d.is_finite():
            raise ValueError("must be a finite number")
        return {"value_number": d}
    if t == "boolean":
        if not isinstance(raw, bool):
            raise ValueError("must be true or false")
        return {"value_bool": raw}
    if t == "date":
        try:
            return {"value_date": date.fromisoformat(str(raw))}
        except ValueError:
            raise ValueError("must be an ISO date (YYYY-MM-DD)")
    raise ValueError("unsupported attribute type")


def build_attribute_values(
    db: Session,
    tenant_id: uuid.UUID,
    category_id: uuid.UUID | None,
    attrs: dict[str, Any],
    *,
    require_complete: bool,
) -> list[tuple[AttributeDefinition, dict[str, Any]]]:
    defs = attributes_for_category(db, tenant_id, category_id)
    errors: list[str] = []
    built: list[tuple[AttributeDefinition, dict[str, Any]]] = []

    for code, raw in attrs.items():
        defn = defs.get(code)
        if defn is None:
            errors.append(f"{code}: not an attribute of this product's category")
            continue
        try:
            built.append((defn, _coerce(defn, raw)))
        except ValueError as exc:
            errors.append(f"{code}: {exc}")

    if require_complete:
        for code, defn in defs.items():
            if defn.is_required and code not in attrs:
                errors.append(f"{code}: required before publishing")

    if errors:
        raise unprocessable(errors)
    return built


def replace_attribute_values(
    db: Session,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    built: list[tuple[AttributeDefinition, dict[str, Any]]],
) -> None:
    db.execute(
        delete(ProductAttributeValue).where(
            ProductAttributeValue.tenant_id == tenant_id, ProductAttributeValue.product_id == product_id
        )
    )
    for defn, cols in built:
        db.add(
            ProductAttributeValue(tenant_id=tenant_id, product_id=product_id, attribute_id=defn.id, **cols)
        )


def load_attribute_dict(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> dict[str, Any]:
    rows = db.execute(
        select(AttributeDefinition, ProductAttributeValue)
        .join(
            ProductAttributeValue,
            (ProductAttributeValue.tenant_id == AttributeDefinition.tenant_id)
            & (ProductAttributeValue.attribute_id == AttributeDefinition.id),
        )
        .where(ProductAttributeValue.tenant_id == tenant_id, ProductAttributeValue.product_id == product_id)
    ).all()
    out: dict[str, Any] = {}
    for defn, val in rows:
        if defn.data_type in ("text", "select"):
            out[defn.code] = val.value_text
        elif defn.data_type == "number":
            out[defn.code] = float(val.value_number) if val.value_number is not None else None
        elif defn.data_type == "boolean":
            out[defn.code] = val.value_bool
        elif defn.data_type == "date":
            out[defn.code] = val.value_date.isoformat() if val.value_date else None
    return out


def product_out(db: Session, p: Product) -> ProductOut:
    active = variant_service.list_variants(db, p.tenant_id, p.id, active_only=True)
    stock = variant_service.stock_by_variant(db, p.tenant_id, p.id) if active else {}
    shown = [variant_service.variant_dict(v, p, stock) for v in active]
    return ProductOut(
        variants=[VariantOut(id=d["id"], options=d["options"], label=d["label"], sku=d["sku"], price_minor=d["price_minor"], available=d["available"]) for d in shown],
        option_matrix=variant_rules.option_matrix([{"options": d["options"]} for d in shown]),
        id=p.id,
        name=p.name,
        slug=p.slug,
        sku=p.sku,
        description=p.description,
        price_minor=p.price_minor,
        currency=p.currency,
        compare_at_price_minor=p.compare_at_price_minor if product_rules.discount_percent(p.price_minor, p.compare_at_price_minor) else None,
        discount_percent=product_rules.discount_percent(p.price_minor, p.compare_at_price_minor),
        barcode=p.barcode, brand=p.brand, manufacturer=p.manufacturer,
        weight_grams=p.weight_grams, length_mm=p.length_mm, width_mm=p.width_mm, height_mm=p.height_mm,
        category_id=p.category_id,
        seo_title=p.seo_title, seo_description=p.seo_description, tags=list(p.tags or []), keywords=list(p.keywords or []),
        vendor_id=p.vendor_id,
        vendor_name=(db.scalar(select(Vendor.name).where(Vendor.tenant_id == p.tenant_id, Vendor.id == p.vendor_id)) if p.vendor_id else None),
        status=p.status,
        attributes=load_attribute_dict(db, p.tenant_id, p.id),
        images=[
            ImageOut(id=r.id, alt_text=r.alt_text, position=r.position)  # columns only: never load the photo bytes for a list
            for r in db.execute(
                select(ProductImage.id, ProductImage.alt_text, ProductImage.position)
                .where(ProductImage.tenant_id == p.tenant_id, ProductImage.product_id == p.id)
                .order_by(ProductImage.position, ProductImage.created_at)
            )
        ],
    )
