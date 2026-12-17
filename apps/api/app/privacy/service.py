import io
import secrets
import uuid
import zipfile
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.analytics.rules import csv_rows
from app.catalog.models import Product
from app.core.db import utcnow
from app.core.security import hash_password
from app.customers.models import Customer
from app.iam.models import Membership, User
from app.loyalty.models import LoyaltyEntry, LoyaltyRedemption, Referral, ReferralCode
from app.orders.models import Order, OrderItem
from app.payments.models import LedgerEntry
from app.privacy import rules
from app.promotions.models import PromotionRedemption
from app.reviews.models import ProductReview
from app.shoppers.models import ShopperAccount, ShopperAddress, WishlistItem
from app.tenancy.models import Tenant

iso = lambda d: d.isoformat() if d else None  # noqa: E731
ROW_CAP = 100_000


# ---------- erasing ----------

def _scrub_order(o: Order, phone: str) -> None:
    o.customer_name, o.customer_phone, o.customer_email, o.delivery = rules.ERASED_NAME, phone, None, rules.scrub_delivery(o.delivery)


def erase_customer(db: Session, tenant_id: uuid.UUID, c: Customer) -> dict:
    """Removes who the customer is from their record and their orders. Order numbers, items, totals and payments stay."""
    orders = list(db.scalars(select(Order).where(Order.tenant_id == tenant_id, (Order.customer_id == c.id) | (Order.customer_phone == c.phone)).with_for_update()))
    problem = rules.erase_problem([o.status for o in orders])
    if problem:
        return {"problem": problem}
    old_phone, stand_in = c.phone, rules.erased_phone(c.id)
    for o in orders:
        _scrub_order(o, stand_in)
    db.execute(update(PromotionRedemption).where(PromotionRedemption.tenant_id == tenant_id, PromotionRedemption.phone == old_phone).values(phone=stand_in))
    c.name, c.phone, c.email, c.notes, c.tags, c.marketing_opt_in = rules.ERASED_NAME, stand_in, None, "", [], False
    return {"orders_scrubbed": len(orders)}


def anonymise_due(db: Session, tenant_id: uuid.UUID, now: datetime | None = None) -> int:
    """The shop's retention rule: scrubs the personal details on finished orders older than the chosen number of months,
    and on customers with no activity since. Returns how many records were changed. Does nothing unless the shop set a period."""
    tenant = db.get(Tenant, tenant_id)
    months = rules.parse_retention(tenant.settings if tenant else None)
    cut = rules.cutoff(now or utcnow(), months)
    if cut is None:
        return 0
    orders = db.scalars(
        select(Order).where(Order.tenant_id == tenant_id, Order.status.in_(sorted(rules.FINAL_STATES)), Order.created_at < cut, ~Order.customer_phone.like(f"{rules.ERASED_PREFIX}%"))
        .order_by(Order.created_at).limit(rules.BATCH).with_for_update(skip_locked=True)
    ).all()
    for o in orders:
        _scrub_order(o, rules.erased_phone(o.id))
    n = len(orders)
    newer = select(Order.customer_id).where(Order.tenant_id == tenant_id, Order.customer_id.is_not(None), Order.created_at >= cut)
    customers = db.scalars(
        select(Customer).where(Customer.tenant_id == tenant_id, Customer.updated_at < cut, ~Customer.phone.like(f"{rules.ERASED_PREFIX}%"), Customer.id.not_in(newer))
        .limit(rules.BATCH).with_for_update(skip_locked=True)
    ).all()
    for c in customers:
        db.execute(update(PromotionRedemption).where(PromotionRedemption.tenant_id == tenant_id, PromotionRedemption.phone == c.phone).values(phone=rules.erased_phone(c.id)))
        c.name, c.phone, c.email, c.notes, c.tags, c.marketing_opt_in = rules.ERASED_NAME, rules.erased_phone(c.id), None, "", [], False
    return n + len(customers)


def erase_shopper_data(db: Session, tenant_id: uuid.UUID, account_id: uuid.UUID) -> None:
    """Everything tied to a shopper account except the shop's order records (which are detached by the caller). Used when the shopper deletes their account."""
    for model, col in ((LoyaltyEntry, LoyaltyEntry.shopper_id), (LoyaltyRedemption, LoyaltyRedemption.shopper_id), (ReferralCode, ReferralCode.shopper_id)):
        db.execute(model.__table__.delete().where(model.tenant_id == tenant_id, col == account_id))
    db.execute(Referral.__table__.delete().where(Referral.tenant_id == tenant_id, (Referral.referrer_id == account_id) | (Referral.referred_id == account_id)))


# ---------- exporting ----------

def _order_json(db: Session, o: Order) -> dict:
    items = db.scalars(select(OrderItem).where(OrderItem.tenant_id == o.tenant_id, OrderItem.order_id == o.id)).all()
    return {
        "number": o.number, "status": o.status, "placed_at": iso(o.created_at), "currency": o.currency, "subtotal_minor": o.subtotal_minor, "discount_minor": o.discount_minor, "tax_minor": o.tax_minor,
        "delivery_fee_minor": o.delivery_fee_minor, "total_minor": o.total_minor, "customer_name": o.customer_name, "customer_phone": o.customer_phone, "customer_email": o.customer_email, "delivery": o.delivery,
        "items": [{"name": i.product_name, "variant": i.variant_label, "quantity": i.quantity, "unit_price_minor": i.unit_price_minor, "line_total_minor": i.line_total_minor} for i in items],
    }


def shopper_export(db: Session, tenant: Tenant, a: ShopperAccount) -> dict:
    orders = db.scalars(select(Order).where(Order.tenant_id == tenant.id, Order.shopper_id == a.id).order_by(Order.created_at)).all()
    slugs = db.scalars(select(Product.slug).join(WishlistItem, (WishlistItem.tenant_id == Product.tenant_id) & (WishlistItem.product_id == Product.id)).where(WishlistItem.tenant_id == tenant.id, WishlistItem.account_id == a.id)).all()
    reviews = db.execute(select(ProductReview, Product.name).join(Product, (Product.tenant_id == ProductReview.tenant_id) & (Product.id == ProductReview.product_id)).where(ProductReview.tenant_id == tenant.id, ProductReview.shopper_id == a.id)).all()
    entries = db.scalars(select(LoyaltyEntry).where(LoyaltyEntry.tenant_id == tenant.id, LoyaltyEntry.shopper_id == a.id).order_by(LoyaltyEntry.created_at)).all()
    code = db.scalar(select(ReferralCode.code).where(ReferralCode.tenant_id == tenant.id, ReferralCode.shopper_id == a.id))
    return {
        "about": f"Everything {tenant.name} holds about this account, as of {utcnow():%Y-%m-%d %H:%M} UTC. Password and sign-in data are not included.",
        "shop": tenant.name,
        "account": {"email": a.email, "name": a.name, "phone": a.phone, "created_at": iso(a.created_at)},
        "addresses": [{"label": x.label, "name": x.name, "phone": x.phone, "county": x.county, "town": x.town, "address_line": x.address_line, "instructions": x.instructions} for x in db.scalars(select(ShopperAddress).where(ShopperAddress.tenant_id == tenant.id, ShopperAddress.account_id == a.id))],
        "wishlist": list(slugs),
        "orders": [_order_json(db, o) for o in orders],
        "reviews": [{"product": name, "rating": r.rating, "title": r.title, "body": r.body, "status": r.status, "written_at": iso(r.created_at)} for r, name in reviews],
        "rewards": {"referral_code": code, "history": [{"kind": e.kind, "points": e.points, "note": e.note, "at": iso(e.created_at)} for e in entries]},
    }


def customer_export(db: Session, tenant: Tenant, c: Customer) -> dict:
    orders = db.scalars(select(Order).where(Order.tenant_id == tenant.id, (Order.customer_id == c.id) | (Order.customer_phone == c.phone)).order_by(Order.created_at)).all()
    return {
        "about": f"Everything {tenant.name} holds about this customer, as of {utcnow():%Y-%m-%d %H:%M} UTC.",
        "customer": {"name": c.name, "phone": c.phone, "email": c.email, "tags": c.tags, "notes": c.notes, "marketing_opt_in": c.marketing_opt_in, "created_at": iso(c.created_at)},
        "orders": [_order_json(db, o) for o in orders],
    }


def shop_export_zip(db: Session, tenant: Tenant) -> bytes:
    """The shop's own records as spreadsheets: customers, orders, order lines, payments and products. Not other shops' data, and no passwords or secrets."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", f"Export of {tenant.name} made {utcnow():%Y-%m-%d %H:%M} UTC.\nMoney is in cents (divide by 100). Each file holds at most {ROW_CAP} rows; if a file is full, ask support for the rest.\n")
        t = tenant.id
        rows = db.scalars(select(Customer).where(Customer.tenant_id == t).order_by(Customer.created_at).limit(ROW_CAP))
        z.writestr("customers.csv", csv_rows(["name", "phone", "email", "marketing_opt_in", "tags", "created_at"], [[c.name, c.phone, c.email or "", c.marketing_opt_in, ";".join(c.tags or []), iso(c.created_at)] for c in rows]))
        orders = list(db.scalars(select(Order).where(Order.tenant_id == t).order_by(Order.number).limit(ROW_CAP)))
        z.writestr("orders.csv", csv_rows(["number", "status", "placed_at", "currency", "subtotal", "discount", "tax", "delivery_fee", "total", "customer_name", "customer_phone", "customer_email"],
                                          [[o.number, o.status, iso(o.created_at), o.currency, o.subtotal_minor, o.discount_minor, o.tax_minor, o.delivery_fee_minor, o.total_minor, o.customer_name, o.customer_phone, o.customer_email or ""] for o in orders]))
        number = {o.id: o.number for o in orders}
        lines = db.scalars(select(OrderItem).where(OrderItem.tenant_id == t).order_by(OrderItem.order_id).limit(ROW_CAP))
        z.writestr("order_lines.csv", csv_rows(["order_number", "product", "variant", "sku", "quantity", "unit_price", "line_total"], [[number.get(i.order_id, ""), i.product_name, i.variant_label or "", i.sku or "", i.quantity, i.unit_price_minor, i.line_total_minor] for i in lines]))
        led = db.scalars(select(LedgerEntry).where(LedgerEntry.tenant_id == t).order_by(LedgerEntry.created_at).limit(ROW_CAP))
        z.writestr("payments.csv", csv_rows(["order_number", "kind", "amount", "currency", "reference", "at"], [[number.get(e.order_id, ""), e.kind, e.amount_minor, e.currency, e.reference or "", iso(e.created_at)] for e in led]))
        prods = db.scalars(select(Product).where(Product.tenant_id == t).order_by(Product.name).limit(ROW_CAP))
        z.writestr("products.csv", csv_rows(["name", "slug", "sku", "status", "price", "cost_price", "brand", "barcode"], [[p.name, p.slug, p.sku or "", p.status, p.price_minor, p.cost_price_minor if p.cost_price_minor is not None else "", p.brand or "", p.barcode or ""] for p in prods]))
    return buf.getvalue()


# ---------- staff accounts ----------

def owned_shops(db: Session, user: User) -> list[str]:
    return list(db.scalars(select(Tenant.name).join(Membership, Membership.tenant_id == Tenant.id).where(Membership.user_id == user.id, Membership.role_key == "owner", Tenant.status != "archived")))


def user_export(db: Session, user: User) -> dict:
    shops = db.execute(select(Tenant.name, Membership.role_key).join(Membership, Membership.tenant_id == Tenant.id).where(Membership.user_id == user.id)).all()
    return {
        "about": f"The account details held about you, as of {utcnow():%Y-%m-%d %H:%M} UTC. Passwords and security secrets are not included.",
        "account": {"email": user.email, "full_name": user.full_name, "phone": user.phone, "email_verified": bool(user.email_verified_at), "two_step_on": bool(user.totp_enabled_at), "created_at": iso(user.created_at), "platform_role": user.platform_role},
        "shops": [{"shop": n, "role": r} for n, r in shops],
    }


def delete_user(db: Session, user: User) -> None:
    """Turns the account into an empty, disabled shell. The row stays because audit records point at it, but no personal detail remains."""
    from app.iam.models import AuthToken, RefreshToken

    db.execute(RefreshToken.__table__.delete().where(RefreshToken.user_id == user.id))
    db.execute(AuthToken.__table__.delete().where(AuthToken.user_id == user.id))
    db.execute(Membership.__table__.delete().where(Membership.user_id == user.id))
    user.email, user.full_name, user.phone, user.phone_pending, user.phone_code_hash = rules.deleted_email(user.id), "Deleted user", None, None, None
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    user.totp_secret, user.totp_enabled_at, user.recovery_hashes, user.email_verified_at, user.phone_verified_at = None, None, None, None, None
    user.is_active = False
    user.token_version += 1
