"""Shopper assistant. The model turns a request into search filters; this module then searches the shop's own published
catalogue. What shoppers see (names, prices, stock) comes only from the database, never from model text."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import rules as ai_rules
from app.ai import service as ai_service
from app.ai import shopper_rules as rules
from app.catalog.models import Product
from app.marketplace.visibility import vendor_allows_sale
from app.catalog.service import load_attribute_dict
from app.inventory import service as inventory
from app.storefront.models import StorefrontSettings
from app.variants import service as variants

CATALOGUE_CAP = 300  # larger shops need a proper search index; noted in docs/status.md
IP_LIMIT = 8  # requests a minute per visitor address
SHOP_LIMIT = 60  # requests a minute for the whole shop


def is_enabled(db: Session, tenant_id: uuid.UUID) -> bool:
    row = db.scalar(select(StorefrontSettings).where(StorefrontSettings.tenant_id == tenant_id))
    return bool(row and row.shopper_assistant)


def set_enabled(db: Session, tenant_id: uuid.UUID, on: bool) -> None:
    row = db.scalar(select(StorefrontSettings).where(StorefrontSettings.tenant_id == tenant_id))
    if row is None:
        db.add(StorefrontSettings(tenant_id=tenant_id, shopper_assistant=on))
    else:
        row.shopper_assistant = on


def load_catalogue(db: Session, tenant_id: uuid.UUID) -> list[dict]:
    out = []
    for p in db.scalars(select(Product).where(Product.tenant_id == tenant_id, Product.status == "published", vendor_allows_sale()).order_by(Product.name).limit(CATALOGUE_CAP)):
        active = variants.list_variants(db, tenant_id, p.id, active_only=True)
        stock = variants.stock_by_variant(db, tenant_id, p.id) if active else {}
        shown = [variants.variant_dict(v, p, stock) for v in active]
        out.append({
            "name": p.name, "slug": p.slug, "description": p.description, "attributes": load_attribute_dict(db, tenant_id, p.id), "price_minor": p.price_minor,
            "available": inventory.available_units(db, tenant_id, p.id) if p.track_inventory else None,
            "variants": [{"options": d["options"], "price_minor": d["price_minor"], "available": d["available"]} for d in shown],
        })
    return out


def find(db: Session, *, tenant_id: uuid.UUID, question: str) -> dict:
    f = ai_service.run_structured(
        db, tenant_id=tenant_id, user_id=None, feature="shopper", system=ai_rules.SYSTEM_RULES,
        user_prompt=(
            "Turn the shopper's request into search filters for an online shop. Reply as JSON: "
            '{"keywords": [up to 5 short product words], "min_price": <KES number or null>, "max_price": <KES number or null>, '
            '"options": {"size": "42"} for variant options such as size or colour, "in_stock_only": true, '
            '"unsupported": [requirements you cannot filter on, such as delivery dates, brands you are unsure of, or reviews]}.\n'
            + ai_rules.fence_untrusted(question, 300, tag="question")
        ),
        validate=rules.validate_filters, rate_key=f"ai:{tenant_id}:shopper", rate_limit=SHOP_LIMIT,
    )
    results = rules.match(load_catalogue(db, tenant_id), f)
    shown = {"keywords": f["keywords"], "max_price_minor": f["max_price_minor"], "min_price_minor": f["min_price_minor"], "options": f["options"]}
    msg = (f"I found {len(results)} product{'s' if len(results) != 1 else ''} in this shop that match." if results
           else "I could not find anything in this shop that matches. Try fewer or different words, or a wider price range.")
    return {"results": results, "message": msg, "understood": shown, "unsupported": f["unsupported"], "currency": "KES",
            "notice": "Products, prices and stock shown are this shop's own. I cannot check delivery dates, discounts or product claims."}
