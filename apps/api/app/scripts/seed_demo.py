"""Creates three demo stores that differ only in data: agriculture, footwear and electronics.

    DEMO_PASSWORD='a-long-password' python -m app.scripts.seed_demo

Idempotent: a store that already exists is left untouched. Refuses to run in production.
Demo logins: owner@farm-demo.example, owner@shoes-demo.example, owner@tech-demo.example
"""

import os
import sys
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.db_models  # noqa: F401
from app.billing.seed import ensure_default_plans
from app.billing.service import assign_plan
from app.catalog.models import AttributeDefinition, Category, CategoryAttribute, Product, ProductAttributeValue
from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.security import hash_password
from app.iam.models import Membership, User
from app.tenancy.models import Tenant

# attribute: (code, label, data_type, options, unit, required, filterable)
DEMOS = [
    {
        "slug": "farm-demo", "name": "Demo Farm Fresh", "business_type": "agriculture", "county": "Nakuru",
        "email": "owner@farm-demo.example",
        "category": ("Fresh produce", "fresh-produce"),
        "attributes": [
            ("variety", "Variety", "text", None, None, True, True),
            ("grade", "Grade", "select", ["A", "B", "C"], None, True, True),
            ("harvest_date", "Harvest date", "date", None, None, False, False),
            ("organic", "Certified organic", "boolean", None, None, False, True),
            ("moisture_pct", "Moisture content", "number", None, "%", False, False),
        ],
        "products": [
            ("Roma tomatoes (1 kg)", "roma-tomatoes", 12000, {"variety": "Roma", "grade": "A", "harvest_date": "2026-10-10", "organic": True, "moisture_pct": 94.5}),
            ("Kale / sukuma wiki (bunch)", "kale-bunch", 2500, {"variety": "Collard", "grade": "B", "harvest_date": "2026-10-12", "organic": False}),
        ],
    },
    {
        "slug": "shoes-demo", "name": "Demo Step Footwear", "business_type": "footwear", "county": "Nairobi",
        "email": "owner@shoes-demo.example",
        "category": ("Running shoes", "running-shoes"),
        "attributes": [
            ("size", "EU size", "select", ["39", "40", "41", "42", "43", "44"], None, True, True),
            ("colour", "Colour", "text", None, None, True, True),
            ("material", "Material", "text", None, None, False, False),
            ("fit", "Fit", "select", ["Narrow", "Regular", "Wide"], None, False, True),
            ("gender", "Gender", "select", ["Men", "Women", "Unisex"], None, True, True),
        ],
        "products": [
            ("Pace Runner", "pace-runner", 499900, {"size": "42", "colour": "Black", "material": "Mesh", "fit": "Regular", "gender": "Men"}),
            ("Trail Light", "trail-light", 699900, {"size": "40", "colour": "Orange", "material": "Synthetic", "gender": "Women"}),
        ],
    },
    {
        "slug": "tech-demo", "name": "Demo Circuit Electronics", "business_type": "electronics", "county": "Mombasa",
        "email": "owner@tech-demo.example",
        "category": ("Smartphones", "smartphones"),
        "attributes": [
            ("brand", "Brand", "text", None, None, True, True),
            ("model", "Model", "text", None, None, True, False),
            ("ram_gb", "RAM", "number", None, "GB", True, True),
            ("storage_gb", "Storage", "number", None, "GB", True, True),
            ("warranty_months", "Warranty", "number", None, "months", False, False),
        ],
        "products": [
            ("Nova X1 256GB", "nova-x1-256", 3299900, {"brand": "Nova", "model": "X1", "ram_gb": 8, "storage_gb": 256, "warranty_months": 12}),
            ("Nova Lite 128GB", "nova-lite-128", 1849900, {"brand": "Nova", "model": "Lite", "ram_gb": 4, "storage_gb": 128, "warranty_months": 12}),
        ],
    },
]


def seed_demo(db: Session, password: str) -> list[str]:
    """Returns the slugs it created."""
    ensure_default_plans(db)
    created: list[str] = []
    for d in DEMOS:
        if db.scalar(select(Tenant).where(Tenant.slug == d["slug"])) is not None:
            continue
        user = db.scalar(select(User).where(User.email == d["email"]))
        if user is None:
            user = User(email=d["email"], password_hash=hash_password(password), full_name=d["name"] + " owner")
            db.add(user)
            db.flush()
        tenant = Tenant(
            slug=d["slug"], name=d["name"], business_type=d["business_type"], status="active", published_at=utcnow(),
            settings={"contact_email": d["email"], "contact_phone": "254712345678", "county": d["county"], "tax_rate_bps": 1600},
        )
        db.add(tenant)
        db.flush()
        db.add(Membership(tenant_id=tenant.id, user_id=user.id, role_key="owner"))
        assign_plan(db, tenant.id, "growth")

        cat_name, cat_slug = d["category"]
        category = Category(tenant_id=tenant.id, name=cat_name, slug=cat_slug)
        db.add(category)
        db.flush()

        defs: dict[str, AttributeDefinition] = {}
        for code, label, dtype, options, unit, required, filterable in d["attributes"]:
            a = AttributeDefinition(
                tenant_id=tenant.id, code=code, label=label, data_type=dtype, options=options, unit=unit,
                is_required=required, is_filterable=filterable,
            )
            db.add(a)
            db.flush()
            defs[code] = a
            db.add(CategoryAttribute(tenant_id=tenant.id, category_id=category.id, attribute_id=a.id))

        for name, slug, price, attrs in d["products"]:
            p = Product(tenant_id=tenant.id, category_id=category.id, name=name, slug=slug, price_minor=price, currency="KES", status="published")
            db.add(p)
            db.flush()
            for code, value in attrs.items():
                a = defs[code]
                # Built lazily: only the matching column's value may be converted (a date parser must not see a text value).
                make = {
                    "text": lambda: {"value_text": value}, "select": lambda: {"value_text": value}, "number": lambda: {"value_number": value},
                    "boolean": lambda: {"value_bool": value}, "date": lambda: {"value_date": date.fromisoformat(value) if isinstance(value, str) else None},
                }
                cols = make[a.data_type]()
                db.add(ProductAttributeValue(tenant_id=tenant.id, product_id=p.id, attribute_id=a.id, **cols))
        created.append(d["slug"])
    db.commit()
    return created


def main() -> None:
    if get_settings().environment == "production":
        sys.exit("Refusing to create demo data in production.")
    password = os.environ.get("DEMO_PASSWORD", "")
    if len(password) < 12:
        sys.exit("Set DEMO_PASSWORD (12+ characters). It becomes the password of the demo owner accounts.")
    created = seed_demo(next(get_db()), password)
    print("Created: " + ", ".join(created) if created else "Demo stores already exist; nothing changed.")


if __name__ == "__main__":
    main()
