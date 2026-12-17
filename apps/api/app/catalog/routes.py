import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.billing.service import enforce_product_limit
from app.catalog import product_rules, search, search_rules, seo_rules, service, tree
from app.catalog.models import AttributeDefinition, Category, CategoryAttribute, Product, ProductAttributeValue
from app.catalog.schemas import (
    AttachAttributeIn,
    AttributeIn,
    AttributeOut,
    AttributePatch,
    CategoryIn,
    CategoryPatch,
    CategoryOut,
    ProductIn,
    ProductOut,
    ProductPage,
    SearchPage,
    ProductPatch,
)
from app.core.db import get_db
from app.core.netinfo import client_ip
from app.core.ratelimit import limiter
from app.iam.deps import TenantContext, require_permission
from app.marketplace import service as marketplace
from app.marketplace.visibility import vendor_allows_sale
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["catalog"])


def _conflict(db: Session, message: str) -> HTTPException:
    db.rollback()
    return HTTPException(status_code=409, detail=message)


# ---------- categories ----------

@router.post("/tenants/{tenant_id}/categories", response_model=CategoryOut, status_code=201)
def create_category(
    body: CategoryIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> Category:
    if body.parent_id and service.get_category(db, ctx.tenant_id, body.parent_id) is None:
        raise service.unprocessable(["parent_id: category not found"])
    cat = Category(tenant_id=ctx.tenant_id, name=body.name, slug=body.slug, parent_id=body.parent_id, position=body.position)
    db.add(cat)
    try:
        db.flush()
    except IntegrityError:
        raise _conflict(db, "Category slug already exists")
    record_audit(db, request, action="category.created", entity_type="category", entity_id=cat.id,
                 tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return cat


@router.get("/tenants/{tenant_id}/categories", response_model=list[CategoryOut])
def list_categories(
    ctx: TenantContext = Depends(require_permission("catalog:read")),
    db: Session = Depends(get_db),
) -> list[Category]:
    return list(
        db.scalars(
            select(Category).where(Category.tenant_id == ctx.tenant_id).order_by(Category.position, Category.name)
        )
    )


# ---------- attribute definitions ----------

@router.post("/tenants/{tenant_id}/attributes", response_model=AttributeOut, status_code=201)
def create_attribute(
    body: AttributeIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> AttributeDefinition:
    if body.data_type == "select" and not body.options:
        raise service.unprocessable(["options: required for select attributes"])
    attr = AttributeDefinition(
        tenant_id=ctx.tenant_id, code=body.code, label=body.label, data_type=body.data_type,
        options=body.options, unit=body.unit, is_required=body.is_required, is_filterable=body.is_filterable,
    )
    db.add(attr)
    try:
        db.flush()
    except IntegrityError:
        raise _conflict(db, "Attribute code already exists")
    record_audit(db, request, action="attribute.created", entity_type="attribute", entity_id=attr.id,
                 tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return attr


@router.get("/tenants/{tenant_id}/attributes", response_model=list[AttributeOut])
def list_attributes(
    ctx: TenantContext = Depends(require_permission("catalog:read")),
    db: Session = Depends(get_db),
) -> list[AttributeDefinition]:
    return list(
        db.scalars(
            select(AttributeDefinition).where(AttributeDefinition.tenant_id == ctx.tenant_id).order_by(AttributeDefinition.code)
        )
    )


@router.post("/tenants/{tenant_id}/categories/{category_id}/attributes", status_code=201)
def attach_attribute(
    category_id: uuid.UUID,
    body: AttachAttributeIn,
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> dict:
    if service.get_category(db, ctx.tenant_id, category_id) is None:
        raise HTTPException(status_code=404, detail="Category not found")
    attr = db.scalar(
        select(AttributeDefinition).where(
            AttributeDefinition.tenant_id == ctx.tenant_id, AttributeDefinition.id == body.attribute_id
        )
    )
    if attr is None:
        raise HTTPException(status_code=404, detail="Attribute not found")
    db.add(CategoryAttribute(tenant_id=ctx.tenant_id, category_id=category_id, attribute_id=attr.id))
    try:
        db.flush()
    except IntegrityError:
        raise _conflict(db, "Attribute already attached")
    db.commit()
    return {"category_id": str(category_id), "attribute_id": str(attr.id)}


# ---------- products ----------

def _owned_product(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    product = db.scalar(select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.post("/tenants/{tenant_id}/products", response_model=ProductOut, status_code=201)
def create_product(
    body: ProductIn,
    request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> ProductOut:
    enforce_product_limit(db, ctx.tenant_id)
    if body.vendor_id is not None:
        marketplace.check_listable_vendor(db, ctx.tenant_id, body.vendor_id)
        if body.status == "published":
            marketplace.require_verified_if_policy(db, ctx.tenant, body.vendor_id, "their products can be published")
    if body.category_id and service.get_category(db, ctx.tenant_id, body.category_id) is None:
        raise service.unprocessable(["category_id: category not found"])
    built = service.build_attribute_values(
        db, ctx.tenant_id, body.category_id, body.attributes, require_complete=body.status == "published"
    )
    product = Product(
        tenant_id=ctx.tenant_id, category_id=body.category_id, vendor_id=body.vendor_id, name=body.name, slug=body.slug, sku=body.sku,
        seo_title=seo_rules.clean_title(body.seo_title), seo_description=seo_rules.clean_description(body.seo_description),
        tags=seo_rules.clean_tags(body.tags), keywords=seo_rules.clean_keywords(body.keywords),
        description=body.description, price_minor=body.price_minor, currency=body.currency.upper(), status=body.status,
    )
    _apply_details(db, ctx.tenant_id, product, body.model_dump(exclude_unset=True), price=body.price_minor)
    db.add(product)
    try:
        db.flush()
    except IntegrityError:
        raise _conflict(db, "Product slug already exists")
    service.replace_attribute_values(db, ctx.tenant_id, product.id, built)
    record_audit(db, request, action="product.created", entity_type="product", entity_id=product.id,
                 tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return service.product_out(db, product)


@router.get("/tenants/{tenant_id}/products", response_model=ProductPage)
def list_products(
    status: str | None = Query(default=None, pattern="^(draft|published|archived)$"),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission("catalog:read")),
    db: Session = Depends(get_db),
) -> ProductPage:
    stmt = select(Product).where(Product.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(Product.status == status)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Product.name).like(like) | func.lower(func.coalesce(Product.sku, "")).like(like))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Product.created_at.desc(), Product.id).limit(limit).offset(offset)).all()
    return ProductPage(items=[service.product_out(db, p) for p in rows], total=total, limit=limit, offset=offset)


@router.get("/tenants/{tenant_id}/products/{product_id}", response_model=ProductOut)
def get_product(
    product_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission("catalog:read")),
    db: Session = Depends(get_db),
) -> ProductOut:
    return service.product_out(db, _owned_product(db, ctx.tenant_id, product_id))


@router.patch("/tenants/{tenant_id}/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: uuid.UUID,
    body: ProductPatch,
    request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> ProductOut:
    product = _owned_product(db, ctx.tenant_id, product_id)
    data = body.model_dump(exclude_unset=True)

    new_category = data["category_id"] if "category_id" in data else product.category_id
    if "category_id" in data and new_category and service.get_category(db, ctx.tenant_id, new_category) is None:
        raise service.unprocessable(["category_id: category not found"])

    if data.get("vendor_id") is not None and data["vendor_id"] != product.vendor_id:
        marketplace.check_listable_vendor(db, ctx.tenant_id, data["vendor_id"])

    new_status = data.get("status", product.status)
    new_vendor = data["vendor_id"] if "vendor_id" in data else product.vendor_id
    if new_vendor is not None and new_status == "published" and (product.status != "published" or new_vendor != product.vendor_id):
        marketplace.require_verified_if_policy(db, ctx.tenant, new_vendor, "their products can be published")
    attrs = data["attributes"] if data.get("attributes") is not None else service.load_attribute_dict(db, ctx.tenant_id, product.id)
    built = service.build_attribute_values(
        db, ctx.tenant_id, new_category, attrs, require_complete=new_status == "published"
    )

    for field in ("name", "sku", "description", "price_minor", "status"):
        if field in data and data[field] is not None:
            setattr(product, field, data[field])
    _apply_details(db, ctx.tenant_id, product, data, price=product.price_minor)
    if "category_id" in data:
        product.category_id = new_category
    if "vendor_id" in data:
        product.vendor_id = data["vendor_id"]
    if "seo_title" in data:
        product.seo_title = seo_rules.clean_title(data["seo_title"])
    if "seo_description" in data:
        product.seo_description = seo_rules.clean_description(data["seo_description"])
    if data.get("tags") is not None:
        product.tags = seo_rules.clean_tags(data["tags"])
    if data.get("keywords") is not None:
        product.keywords = seo_rules.clean_keywords(data["keywords"])
    service.replace_attribute_values(db, ctx.tenant_id, product.id, built)
    record_audit(db, request, action="product.updated", entity_type="product", entity_id=product.id,
                 tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"fields": sorted(data.keys())})
    db.commit()
    return service.product_out(db, product)


@router.get("/tenants/{tenant_id}/products/{product_id}/pricing")
def product_pricing(product_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    """What the product costs the shop and what it keeps. Staff with edit rights only: the cost price is never in a shop-facing response."""
    p = _owned_product(db, ctx.tenant_id, product_id)
    return {"price_minor": p.price_minor, "currency": p.currency, "cost_price_minor": p.cost_price_minor, "compare_at_price_minor": p.compare_at_price_minor,
            **(product_rules.margin(p.price_minor, p.cost_price_minor) or {"margin_minor": None, "margin_percent": None, "markup_percent": None})}


@router.get("/tenants/{tenant_id}/margins")
def margins(
    limit: int = Query(default=100, ge=1, le=500),
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> dict:
    """Published products with a cost price, thinnest margin first, plus how many have no cost recorded yet."""
    rows = db.scalars(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.status == "published", Product.cost_price_minor.is_not(None))).all()
    out = []
    for p in rows:
        m = product_rules.margin(p.price_minor, p.cost_price_minor)
        if m is not None:
            out.append({"id": str(p.id), "name": p.name, "slug": p.slug, "price_minor": p.price_minor, "cost_price_minor": p.cost_price_minor, "currency": p.currency, **m})
    out.sort(key=lambda r: (r["margin_percent"], r["name"].lower()))
    missing = db.scalar(select(func.count()).select_from(Product).where(Product.tenant_id == ctx.tenant_id, Product.status == "published", Product.cost_price_minor.is_(None))) or 0
    return {"products": out[:limit], "without_cost": int(missing)}


@router.delete("/tenants/{tenant_id}/products/{product_id}", status_code=204)
def archive_product(
    product_id: uuid.UUID,
    request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> None:
    product = _owned_product(db, ctx.tenant_id, product_id)
    product.status = "archived"  # soft delete: orders and history keep referencing it
    record_audit(db, request, action="product.archived", entity_type="product", entity_id=product.id,
                 tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


# ---------- public storefront (tenant from hostname) ----------

def _apply_details(db: Session, tenant_id: uuid.UUID, product: Product, data: dict, *, price: int) -> None:
    """Validates and copies barcode, brand, prices and size from a request onto a product. `data` holds only the fields that were sent."""
    sizes = {k: (data[k] if k in data else getattr(product, k)) for k in ("weight_grams", "length_mm", "width_mm", "height_mm")}
    compare = data["compare_at_price_minor"] if "compare_at_price_minor" in data else product.compare_at_price_minor
    cost = data["cost_price_minor"] if "cost_price_minor" in data else product.cost_price_minor
    errs = product_rules.pricing_problems(price, compare, cost) + product_rules.size_problems(sizes["weight_grams"], sizes["length_mm"], sizes["width_mm"], sizes["height_mm"])
    if "barcode" in data:
        problem = product_rules.barcode_problem(data["barcode"])
        if problem:
            errs.append(f"barcode: {problem}")
    if errs:
        raise service.unprocessable(errs)
    if "barcode" in data:
        code = product_rules.clean_barcode(data["barcode"])
        if code is not None and db.scalar(select(Product.id).where(Product.tenant_id == tenant_id, Product.barcode == code, Product.id != product.id)) is not None:
            raise _conflict(db, "Another product already uses this barcode")
        product.barcode = code
    if "brand" in data:
        product.brand = product_rules.clean_text(data["brand"], 80)
    if "manufacturer" in data:
        product.manufacturer = product_rules.clean_text(data["manufacturer"], 120)
    for k in ("compare_at_price_minor", "cost_price_minor", "weight_grams", "length_mm", "width_mm", "height_mm"):
        if k in data:
            setattr(product, k, data[k])


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


@router.get("/storefront/products", response_model=SearchPage)
def storefront_products(
    q: str | None = Query(default=None, max_length=100),
    slugs: str | None = Query(default=None, max_length=1500, description="Comma-separated product slugs (at most 12), for the homepage's featured sections"),
    category: str | None = Query(default=None, max_length=120, description="Category address; includes its sub-categories"),
    min_price: int | None = Query(default=None, description="Lowest price in cents"),
    max_price: int | None = Query(default=None, description="Highest price in cents"),
    in_stock: bool = Query(default=False),
    min_rating: int | None = Query(default=None, ge=1, le=5, description="Only products whose average star rating is at least this"),
    sort: str | None = Query(default=None, max_length=20),
    attr: list[str] | None = Query(default=None, description="Repeat as code:value, for attributes the shop marked filterable"),
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    tenant: Tenant = Depends(storefront_tenant),
    db: Session = Depends(get_db),
) -> SearchPage:
    problem = search_rules.price_problem(min_price, max_price)
    if problem:
        raise _bad(problem)
    attrs, attr_problem = search_rules.parse_attr_filters(attr)
    if attr_problem:
        raise _bad(attr_problem)
    if sort is not None and sort not in search_rules.SORTS:
        raise _bad("Sort must be one of: " + ", ".join(search_rules.SORTS) + ".")
    category_ids = None
    if category:
        category_ids = search.category_ids_under(db, tenant.id, category)
        if category_ids is None:
            return SearchPage(items=[], total=0, limit=limit, offset=offset)
    chosen = search_rules.pick_sort(sort, bool(search_rules.tokens(q)))
    stmt = search.build(db, tenant.id, q=q, category_ids=category_ids, min_minor=min_price, max_minor=max_price, in_stock=in_stock, attrs=attrs, sort=chosen, min_rating=min_rating)
    if slugs:
        stmt = stmt.where(Product.slug.in_([x for x in slugs.split(",") if x][:12]))
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(stmt.limit(limit).offset(offset)).all()
    maybe = None
    if total == 0 and search_rules.tokens(q):
        maybe = search_rules.did_you_mean(q or "", search.vocabulary_for(db, tenant.id))
    return SearchPage(items=[service.product_out(db, p) for p in rows], total=total, limit=limit, offset=offset, did_you_mean=maybe, sort=chosen)


@router.get("/storefront/categories")
def storefront_categories(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> list[dict]:
    """Active categories with how many sellable products sit directly in each, as a flat list the page turns into a tree."""
    counts = dict(db.execute(select(Product.category_id, func.count()).where(Product.tenant_id == tenant.id, Product.status == "published", vendor_allows_sale())
                             .group_by(Product.category_id)).all())
    cats = db.scalars(select(Category).where(Category.tenant_id == tenant.id, Category.is_active.is_(True)).order_by(Category.position, Category.name)).all()
    return [{"id": str(c.id), "name": c.name, "slug": c.slug, "parent_id": str(c.parent_id) if c.parent_id else None, "count": int(counts.get(c.id, 0))} for c in cats]


@router.get("/storefront/filters")
def storefront_filters(
    category: str | None = Query(default=None, max_length=120),
    tenant: Tenant = Depends(storefront_tenant),
    db: Session = Depends(get_db),
) -> dict:
    """What a shopper can filter by here: the price range and the values of attributes the shop marked filterable."""
    ids = None
    if category:
        ids = search.category_ids_under(db, tenant.id, category)
        if ids is None:
            return {"price": None, "attributes": []}
    base = select(Product.id).where(Product.tenant_id == tenant.id, Product.status == "published", vendor_allows_sale())
    if ids is not None:
        base = base.where(Product.category_id.in_(ids))
    lo, hi = db.execute(select(func.min(Product.price_minor), func.max(Product.price_minor)).where(Product.id.in_(base))).one()
    rows = db.execute(
        select(AttributeDefinition.code, AttributeDefinition.label, ProductAttributeValue.value_text, func.count())
        .select_from(ProductAttributeValue)
        .join(AttributeDefinition, (AttributeDefinition.tenant_id == ProductAttributeValue.tenant_id) & (AttributeDefinition.id == ProductAttributeValue.attribute_id))
        .where(ProductAttributeValue.tenant_id == tenant.id, AttributeDefinition.is_filterable.is_(True), ProductAttributeValue.value_text.is_not(None),
               ProductAttributeValue.product_id.in_(base))
        .group_by(AttributeDefinition.code, AttributeDefinition.label, ProductAttributeValue.value_text)
        .order_by(AttributeDefinition.code, ProductAttributeValue.value_text).limit(300)
    ).all()
    grouped: dict[str, dict] = {}
    for code, label, value, n in rows:
        g = grouped.setdefault(code, {"code": code, "label": label, "values": []})
        g["values"].append({"value": value, "count": int(n)})
    return {"price": None if lo is None else {"min": int(lo), "max": int(hi)}, "attributes": list(grouped.values())}


@router.get("/storefront/search/suggest")
def storefront_suggest(
    request: Request,
    q: str = Query(default="", max_length=60),
    tenant: Tenant = Depends(storefront_tenant),
    db: Session = Depends(get_db),
) -> dict:
    if not limiter.allow(f"suggest:{tenant.id}:{client_ip(request)}", 60, 60):
        raise HTTPException(status_code=429, detail="Too many searches. Please wait a minute.")
    return search.suggestions(db, tenant.id, q)


@router.get("/storefront/products/{slug}", response_model=ProductOut)
def storefront_product(
    slug: str,
    tenant: Tenant = Depends(storefront_tenant),
    db: Session = Depends(get_db),
) -> ProductOut:
    product = db.scalar(
        select(Product).where(Product.tenant_id == tenant.id, Product.slug == slug, Product.status == "published", vendor_allows_sale())
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return service.product_out(db, product)


@router.get("/tenants/{tenant_id}/categories/{category_id}/attributes", response_model=list[AttributeOut])
def list_category_attributes(
    category_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission("catalog:read")),
    db: Session = Depends(get_db),
) -> list[AttributeDefinition]:
    """The attributes a product in this category can (and, if required, must) carry."""
    if service.get_category(db, ctx.tenant_id, category_id) is None:
        raise HTTPException(status_code=404, detail="Category not found")
    return sorted(service.attributes_for_category(db, ctx.tenant_id, category_id).values(), key=lambda a: a.code)


# ---------- editing and deleting categories and attributes ----------

def _category(db: Session, tenant_id: uuid.UUID, category_id: uuid.UUID) -> Category:
    cat = service.get_category(db, tenant_id, category_id)
    if cat is None:
        raise HTTPException(status_code=404, detail="Category not found")
    return cat


def _attribute(db: Session, tenant_id: uuid.UUID, attribute_id: uuid.UUID) -> AttributeDefinition:
    a = db.scalar(select(AttributeDefinition).where(AttributeDefinition.tenant_id == tenant_id, AttributeDefinition.id == attribute_id))
    if a is None:
        raise HTTPException(status_code=404, detail="Attribute not found")
    return a


@router.patch("/tenants/{tenant_id}/categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: uuid.UUID, body: CategoryPatch, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> Category:
    cat = _category(db, ctx.tenant_id, category_id)
    data = body.model_dump(exclude_unset=True)
    if "parent_id" in data:
        parents = {str(c.id): (str(c.parent_id) if c.parent_id else None) for c in db.scalars(select(Category).where(Category.tenant_id == ctx.tenant_id))}
        problem = tree.move_problem(parents, str(cat.id), str(data["parent_id"]) if data["parent_id"] else None)
        if problem:
            raise service.unprocessable([f"parent_id: {problem}"])
        cat.parent_id = data["parent_id"]
    for field in ("name", "slug", "position", "is_active"):
        if data.get(field) is not None:
            setattr(cat, field, data[field])
    try:
        db.flush()
    except IntegrityError:
        raise _conflict(db, "Category slug already exists")
    record_audit(db, request, action="category.updated", entity_type="category", entity_id=cat.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"fields": sorted(data)})
    db.commit()
    return cat


@router.delete("/tenants/{tenant_id}/categories/{category_id}", status_code=204)
def delete_category(
    category_id: uuid.UUID, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> None:
    cat = _category(db, ctx.tenant_id, category_id)
    if db.scalar(select(Category.id).where(Category.tenant_id == ctx.tenant_id, Category.parent_id == cat.id)):
        raise HTTPException(status_code=409, detail="Move or delete its sub-categories first.")
    if db.scalar(select(Product.id).where(Product.tenant_id == ctx.tenant_id, Product.category_id == cat.id)):
        raise HTTPException(status_code=409, detail="Move its products to another category first.")
    db.execute(delete(CategoryAttribute).where(CategoryAttribute.tenant_id == ctx.tenant_id, CategoryAttribute.category_id == cat.id))
    db.delete(cat)
    record_audit(db, request, action="category.deleted", entity_type="category", entity_id=cat.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


@router.delete("/tenants/{tenant_id}/categories/{category_id}/attributes/{attribute_id}", status_code=204)
def detach_attribute(
    category_id: uuid.UUID, attribute_id: uuid.UUID, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> None:
    _category(db, ctx.tenant_id, category_id)
    link = db.scalar(select(CategoryAttribute).where(
        CategoryAttribute.tenant_id == ctx.tenant_id, CategoryAttribute.category_id == category_id, CategoryAttribute.attribute_id == attribute_id))
    if link is None:
        raise HTTPException(status_code=404, detail="That attribute is not attached to this category.")
    in_use = db.scalar(
        select(ProductAttributeValue.product_id)
        .join(Product, (Product.tenant_id == ProductAttributeValue.tenant_id) & (Product.id == ProductAttributeValue.product_id))
        .where(ProductAttributeValue.tenant_id == ctx.tenant_id, ProductAttributeValue.attribute_id == attribute_id, Product.category_id == category_id)
    )
    if in_use:
        raise HTTPException(status_code=409, detail="Products in this category already have a value for it. Clear those first.")
    db.delete(link)
    record_audit(db, request, action="category.attribute_detached", entity_type="category", entity_id=category_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


@router.patch("/tenants/{tenant_id}/attributes/{attribute_id}", response_model=AttributeOut)
def update_attribute(
    attribute_id: uuid.UUID, body: AttributePatch, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> AttributeDefinition:
    """Code and data type never change (products already hold values of that type)."""
    a = _attribute(db, ctx.tenant_id, attribute_id)
    data = body.model_dump(exclude_unset=True)
    if "options" in data:
        if a.data_type != "select":
            raise service.unprocessable(["options: only select attributes have options"])
        new = [o.strip() for o in (data["options"] or []) if o.strip()]
        if not new or len(set(new)) != len(new):
            raise service.unprocessable(["options: give at least one option, without repeats"])
        used = set(db.scalars(select(ProductAttributeValue.value_text).where(ProductAttributeValue.tenant_id == ctx.tenant_id, ProductAttributeValue.attribute_id == a.id)))
        removed = sorted(u for u in used if u is not None and u not in new)
        if removed:
            raise service.unprocessable([f"options: still used by products: {', '.join(removed)}"])
        a.options = new
    for field in ("label", "unit", "is_required", "is_filterable"):
        if field in data and (data[field] is not None or field == "unit"):
            setattr(a, field, data[field])
    record_audit(db, request, action="attribute.updated", entity_type="attribute", entity_id=a.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"fields": sorted(data)})
    db.commit()
    return a


@router.delete("/tenants/{tenant_id}/attributes/{attribute_id}", status_code=204)
def delete_attribute(
    attribute_id: uuid.UUID, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> None:
    a = _attribute(db, ctx.tenant_id, attribute_id)
    if db.scalar(select(CategoryAttribute.category_id).where(CategoryAttribute.tenant_id == ctx.tenant_id, CategoryAttribute.attribute_id == a.id)):
        raise HTTPException(status_code=409, detail="Remove it from its categories first.")
    db.execute(delete(ProductAttributeValue).where(ProductAttributeValue.tenant_id == ctx.tenant_id, ProductAttributeValue.attribute_id == a.id))
    db.delete(a)
    record_audit(db, request, action="attribute.deleted", entity_type="attribute", entity_id=a.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
