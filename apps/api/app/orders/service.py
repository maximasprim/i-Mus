import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.marketplace.visibility import vendor_allows_sale
from app.customers import service as customer_service
from app.promotions import service as promo_service
from app.core.db import utcnow
from app.inventory import service as inventory
from app.orders.models import Order, OrderCounter, OrderEvent, OrderItem
from app.orders.state import PAYMENT_OWNED, STATES, TRANSITIONS
from app.shipping import rules as shipping_rules
from app.shipping.routes import active_zones
from app.tenancy.models import Tenant
from app.variants import rules as variant_rules
from app.variants import service as variant_service
from app.webhooks import service as webhooks
from app.loyalty import service as loyalty

MAX_PENDING_PER_PHONE = 3  # stops one person tying up stock with unpaid orders


class InvalidTransition(Exception):
    pass


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_matches(order: Order, token: str) -> bool:
    return hmac.compare_digest(order.tracking_token_hash, hash_token(token))


def next_order_number(db: Session, tenant_id: uuid.UUID) -> int:
    if db.get(OrderCounter, tenant_id) is None:
        try:
            with db.begin_nested():  # savepoint: a concurrent first order may create the row
                db.add(OrderCounter(tenant_id=tenant_id, last_number=0))
                db.flush()
        except IntegrityError:
            pass
    db.execute(
        update(OrderCounter)
        .where(OrderCounter.tenant_id == tenant_id)
        .values(last_number=OrderCounter.last_number + 1)
        .execution_options(synchronize_session=False)
    )
    return int(db.scalar(select(OrderCounter.last_number).where(OrderCounter.tenant_id == tenant_id)))


def tax_for(subtotal_minor: int, rate_bps: int) -> int:
    return (subtotal_minor * rate_bps + 5000) // 10000  # rounded half up, integer maths only


def create_order(
    db: Session, tenant: Tenant, *, items: list[tuple], customer_name: str, customer_phone: str,
    customer_email: str | None, delivery: dict, promo_code: str | None = None,
) -> tuple[Order, str]:
    """Builds an order entirely from server-side data. Returns the order and the plain tracking token.

    Nothing here reads a price, tax or total from the request. The caller commits; any exception leaves
    no partial order or reservation behind because the transaction is simply discarded.
    """
    # items are (slug, quantity) or (slug, quantity, options); the same product/choice is merged into one line.
    merged: dict[tuple[str, str], int] = {}
    chosen: dict[tuple[str, str], dict | None] = {}
    for entry in items:
        slug, qty = entry[0], entry[1]
        opts = entry[2] if len(entry) > 2 else None
        key = (slug, variant_rules.combo_key({variant_rules.clean(k): variant_rules.clean(v) for k, v in opts.items()}) if opts else "")
        merged[key] = merged.get(key, 0) + qty
        chosen[key] = opts
    if any(q > 1000 for q in merged.values()):
        raise HTTPException(status_code=422, detail="Quantity per product is limited to 1000")

    slugs = sorted({k[0] for k in merged})
    products = {
        p.slug: p
        for p in db.scalars(select(Product).where(Product.tenant_id == tenant.id, Product.slug.in_(slugs), Product.status == "published", vendor_allows_sale()))
    }
    missing = sorted(set(slugs) - set(products))
    if missing:
        raise HTTPException(status_code=422, detail=f"Not available: {', '.join(missing)}")

    # Resolve each line to a variant (or none). A product that has variants can only be bought by choosing one.
    lines: list[dict] = []
    for key, qty in merged.items():
        p = products[key[0]]
        active = variant_service.list_variants(db, tenant.id, p.id, active_only=True)
        v = None
        if active:
            v = variant_rules.pick([{"v": x, "options": x.options, "is_active": True} for x in active], chosen[key])
            if v is None:
                raise HTTPException(status_code=422, detail={
                    "code": "choose_option",
                    "message": f"Choose an available option for {p.name}.", "product": p.slug,
                })
            v = v["v"]
        elif chosen[key]:
            raise HTTPException(status_code=422, detail={"code": "no_such_option", "message": f"{p.name} has no options to choose.", "product": p.slug})
        lines.append({
            "product": p, "variant": v, "qty": qty,
            "unit": variant_rules.price_for(p.price_minor, v.price_minor if v else None),
            "label": variant_rules.label(v.options) if v else None,
        })
    currencies = {p.currency for p in products.values()}
    if len(currencies) != 1:
        raise HTTPException(status_code=422, detail="All items in one order must use the same currency")
    currency = currencies.pop()

    pending = db.scalar(
        select(func.count()).select_from(Order).where(
            Order.tenant_id == tenant.id, Order.customer_phone == customer_phone, Order.status == "pending_payment"
        )
    ) or 0
    if pending >= MAX_PENDING_PER_PHONE:
        raise HTTPException(status_code=429, detail="You already have unpaid orders waiting. Please pay for or cancel them first.")

    settings = tenant.settings or {}
    subtotal = sum(ln["unit"] * ln["qty"] for ln in lines)
    promo, discount = (None, 0)
    if promo_code and promo_code.strip():
        promo, discount = promo_service.apply_to_order(db, tenant.id, raw_code=promo_code, subtotal_minor=subtotal, phone=customer_phone)
    after_discount = subtotal - discount  # tax and the free-delivery threshold both use the price the shopper actually pays for goods
    tax = tax_for(after_discount, int(settings.get("tax_rate_bps", 0)))
    fee = 0
    if delivery["method"] == "delivery":
        zones = active_zones(db, tenant.id)
        if zones:  # zone pricing replaces the single flat fee as soon as the shop defines any zone
            zone = shipping_rules.match_zone(zones, delivery.get("county"))
            if zone is None:
                raise HTTPException(status_code=422, detail={"code": "no_delivery", "message": f"We do not deliver to {delivery.get('county')} yet. Choose pickup or another county."})
            fee = shipping_rules.fee_for(zone, after_discount)
            delivery = {**delivery, "county": shipping_rules.normalize_county(delivery.get("county")), "zone": zone["name"], "eta_days": [zone["min_days"], zone["max_days"]]}
        else:
            fee = int(settings.get("delivery_fee_minor", 0))

    customer = customer_service.upsert_for_order(db, tenant.id, phone=customer_phone, name=customer_name, email=customer_email)
    token = secrets.token_urlsafe(24)
    order = Order(
        tenant_id=tenant.id, customer_id=customer.id, number=next_order_number(db, tenant.id), status="pending_payment", currency=currency,
        subtotal_minor=subtotal, discount_minor=discount, promotion_code=promo.code if promo else None,
        tax_minor=tax, delivery_fee_minor=fee, total_minor=after_discount + tax + fee,
        customer_name=customer_name, customer_phone=customer_phone, customer_email=customer_email,
        delivery=delivery, tracking_token_hash=hash_token(token),
    )
    db.add(order)
    db.flush()

    if promo is not None:
        promo_service.redeem(db, promo, order_id=order.id, phone=customer_phone, amount_minor=discount)
    for ln in lines:
        p, v, qty = ln["product"], ln["variant"], ln["qty"]
        slug = p.slug  # reported to the shopper if this line is out of stock
        item = OrderItem(
            tenant_id=tenant.id, order_id=order.id, product_id=p.id, variant_id=v.id if v else None, variant_label=ln["label"],
            product_name=p.name, sku=(v.sku if v and v.sku else p.sku),
            unit_price_minor=ln["unit"], quantity=qty, line_total_minor=ln["unit"] * qty,
        )
        db.add(item)
        db.flush()
        if p.track_inventory:
            try:
                shown = f"{p.name} ({ln['label']})" if ln["label"] else p.name
                inventory.reserve(
                    db, tenant_id=tenant.id, order=order, order_item_id=item.id, product=p, quantity=qty,
                    variant_id=v.id if v else None, display_name=shown,
                )
            except inventory.OutOfStock as exc:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "out_of_stock", "message": f"Only {exc.available} of {exc.product_name} left in stock.", "product": slug, "available": exc.available},
                )
    db.add(OrderEvent(tenant_id=tenant.id, order_id=order.id, from_status=None, to_status="pending_payment", note="Order placed"))
    db.flush()
    webhooks.emit(db, tenant.id, "order.created", lambda: webhooks.order_data(db, order))
    return order, token


def transition(db: Session, order: Order, to: str, *, actor_user_id: uuid.UUID | None = None, note: str | None = None, by_system: bool = False) -> None:
    """Moves an order along the lifecycle, applying stock effects. Payment-owned states need by_system=True."""
    if to not in STATES:
        raise InvalidTransition(f"Unknown status '{to}'")
    if to not in TRANSITIONS[order.status]:
        hint = " Paid orders are refunded rather than cancelled." if to == "cancelled" and order.status != "pending_payment" else ""
        raise InvalidTransition(f"An order that is {order.status.replace('_', ' ')} cannot become {to.replace('_', ' ')}.{hint}")
    if to in PAYMENT_OWNED and not by_system:
        raise InvalidTransition(f"'{to}' is set automatically by the payment system and cannot be set by hand.")

    if to == "cancelled":
        inventory.release_for_order(db, order)
        promo_service.release_for_order(db, order.tenant_id, order.id)
    elif to == "dispatched":
        try:
            inventory.consume_for_order(db, order)
        except inventory.StockConflict as exc:
            raise InvalidTransition(str(exc))

    previous = order.status
    order.status = to
    order.updated_at = utcnow()
    db.add(OrderEvent(tenant_id=order.tenant_id, order_id=order.id, from_status=previous, to_status=to, actor_user_id=actor_user_id, note=note))
    webhooks.emit(db, order.tenant_id, "order.status_changed", lambda: {**webhooks.order_data(db, order), "previous_status": previous})
    if to == "paid":
        webhooks.emit(db, order.tenant_id, "order.paid", lambda: webhooks.order_data(db, order))
        loyalty.on_paid(db, order)  # points for a signed-in shopper, if the shop has a rewards programme (off by default)


def expire_unpaid_orders(db: Session, *, older_than: timedelta, tenant_id: uuid.UUID | None = None, now: datetime | None = None) -> int:
    """Cancels orders still awaiting payment past the hold time and frees their stock. A worker will call this
    on a schedule once the worker app exists. Returns how many orders were expired."""
    cutoff = (now or utcnow()) - older_than
    stmt = select(Order).where(Order.status == "pending_payment", Order.created_at < cutoff).with_for_update(skip_locked=True)
    if tenant_id:
        stmt = stmt.where(Order.tenant_id == tenant_id)
    orders = list(db.scalars(stmt))
    for o in orders:
        transition(db, o, "cancelled", note="Payment window expired")
    return len(orders)
