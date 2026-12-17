import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.catalog import service as catalog_service
from app.catalog.models import Product
from app.catalog.schemas import ProductOut
from app.core.db import get_db
from app.core.netinfo import client_ip
from app.core.ratelimit import limiter
from app.core.security import hash_password, verify_password
from app.marketplace.visibility import vendor_allows_sale
from app.notifications import links, templates
from app.notifications import service as outbox
from app.orders.models import Order, OrderItem
from app.reviews.models import ProductReview
from app.shipments.routes import for_order as shipments_for_order, public_out as shipment_public
from app.shipping.rules import normalize_county
from app.shoppers import rules, service
from app.shoppers.models import ShopperAccount, ShopperAddress, WishlistItem
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant
from app.loyalty import service as loyalty
from app.privacy import service as privacy

router = APIRouter(prefix="/storefront/account", tags=["shopper-account"])


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    password: str = Field(max_length=200)
    name: str = Field(default="", max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    referral_code: str | None = Field(default=None, max_length=20)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    password: str = Field(max_length=200)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=20)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class ForgotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)


class ResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class DeleteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=200)


class AddressIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(default="", max_length=40)
    name: str = Field(max_length=120)
    phone: str = Field(max_length=20)
    county: str = Field(max_length=60)
    town: str = Field(default="", max_length=60)
    address_line: str = Field(max_length=200)
    instructions: str = Field(default="", max_length=300)


def _me(a: ShopperAccount) -> dict:
    return {"id": str(a.id), "email": a.email, "name": a.name, "phone": a.phone}


def _throttle(request: Request, tenant: Tenant, what: str, limit: int) -> None:
    if not limiter.allow(f"shopper-{what}:{tenant.id}:{client_ip(request)}", limit, 60):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a minute and try again.")


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    _throttle(request, tenant, "register", 5)
    acct = service.register(db, tenant, email=body.email, password=body.password, name=body.name, phone=body.phone)
    loyalty.attach_referral(db, tenant, acct, body.referral_code)
    db.commit()
    return {"token": service.issue_token(acct), "account": _me(acct)}


@router.post("/login")
def login(body: LoginIn, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    _throttle(request, tenant, "login", 10)
    acct = service.authenticate(db, tenant, body.email, body.password)
    return {"token": service.issue_token(acct), "account": _me(acct)}


@router.get("/me")
def me(acct: ShopperAccount = Depends(service.current_shopper)) -> dict:
    return _me(acct)


@router.patch("/me")
def update_me(body: ProfilePatch, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> dict:
    if body.name is not None:
        acct.name = rules.clean(body.name, 120)
    if body.phone is not None:
        if body.phone.strip() == "":
            acct.phone = None
        else:
            p = rules.normalize_phone(body.phone)
            if p is None:
                raise HTTPException(status_code=422, detail="Enter a Kenyan mobile number such as 0712345678.")
            acct.phone = p
    db.commit()
    return _me(acct)


@router.post("/password")
def change_password(body: PasswordIn, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> dict:
    if not verify_password(body.current_password, acct.password_hash):
        raise HTTPException(status_code=403, detail="Your current password is not right.")
    problem = rules.password_problem(body.new_password, acct.email)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    acct.password_hash = hash_password(body.new_password)
    acct.session_version += 1  # signs out every other device
    db.commit()
    return {"token": service.issue_token(acct)}


@router.post("/sign-out-everywhere")
def sign_out_everywhere(acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> dict:
    acct.session_version += 1
    db.commit()
    return {"ok": True}


@router.post("/forgot")
def forgot(body: ForgotIn, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    _throttle(request, tenant, "forgot", 5)
    started = service.start_reset(db, tenant, body.email)
    if started is not None:
        acct, plain = started
        subject, text = templates.shopper_password_reset(tenant.name, links.shop_url(tenant.slug, f"/account/reset?token={plain}"))
        outbox.queue_email(db, acct.email, subject, text)
    db.commit()
    return {"message": "If there is an account with that email, we have sent a link to choose a new password."}  # same answer either way


@router.post("/reset")
def reset(body: ResetIn, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    _throttle(request, tenant, "reset", 10)
    acct = service.finish_reset(db, tenant, body.token, body.new_password)
    db.commit()
    return {"token": service.issue_token(acct), "account": _me(acct)}


@router.delete("")
def delete_account(body: DeleteIn, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> dict:
    """The shopper erases their login, addresses and wishlist. Orders stay with the shop (it needs them for its books) but no longer point at the account."""
    if not verify_password(body.password, acct.password_hash):
        raise HTTPException(status_code=403, detail="Your password is not right.")
    db.execute(update(Order).where(Order.tenant_id == acct.tenant_id, Order.shopper_id == acct.id).values(shopper_id=None))
    db.execute(delete(ProductReview).where(ProductReview.tenant_id == acct.tenant_id, ProductReview.shopper_id == acct.id))
    db.execute(delete(WishlistItem).where(WishlistItem.tenant_id == acct.tenant_id, WishlistItem.account_id == acct.id))
    db.execute(delete(ShopperAddress).where(ShopperAddress.tenant_id == acct.tenant_id, ShopperAddress.account_id == acct.id))
    privacy.erase_shopper_data(db, acct.tenant_id, acct.id)  # points, codes and referrals
    db.delete(acct)
    db.commit()
    return {"ok": True}


# ---------- saved addresses ----------

def _addr(a: ShopperAddress) -> dict:
    return {"id": str(a.id), "label": a.label, "name": a.name, "phone": a.phone, "county": a.county, "town": a.town, "address_line": a.address_line, "instructions": a.instructions}


@router.get("/addresses")
def list_addresses(acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(ShopperAddress).where(ShopperAddress.tenant_id == acct.tenant_id, ShopperAddress.account_id == acct.id).order_by(ShopperAddress.created_at)).all()
    return [_addr(a) for a in rows]


@router.post("/addresses", status_code=201)
def add_address(body: AddressIn, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> dict:
    data = body.model_dump()
    problem = rules.address_problem(data)
    county = normalize_county(data["county"])
    if problem is None and county is None:
        problem = "Choose one of the Kenyan counties."
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    have = db.scalar(select(func.count()).select_from(ShopperAddress).where(ShopperAddress.tenant_id == acct.tenant_id, ShopperAddress.account_id == acct.id)) or 0
    if not rules.can_add(have, rules.MAX_ADDRESSES):
        raise HTTPException(status_code=422, detail=f"You can save up to {rules.MAX_ADDRESSES} addresses. Remove one first.")
    a = ShopperAddress(tenant_id=acct.tenant_id, account_id=acct.id, label=rules.clean(data["label"], 40), name=rules.clean(data["name"], 120),
                       phone=rules.normalize_phone(data["phone"]) or "", county=county or "", town=rules.clean(data["town"], 60),
                       address_line=rules.clean(data["address_line"], 200), instructions=rules.clean(data["instructions"], 300))
    db.add(a)
    db.commit()
    return _addr(a)


@router.delete("/addresses/{address_id}", status_code=204)
def delete_address(address_id: uuid.UUID, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> None:
    a = db.scalar(select(ShopperAddress).where(ShopperAddress.tenant_id == acct.tenant_id, ShopperAddress.account_id == acct.id, ShopperAddress.id == address_id))
    if a is None:
        raise HTTPException(status_code=404, detail="Address not found")
    db.delete(a)
    db.commit()


# ---------- wishlist ----------

def _sellable(db: Session, tenant_id: uuid.UUID, slug: str) -> Product | None:
    return db.scalar(select(Product).where(Product.tenant_id == tenant_id, Product.slug == slug, Product.status == "published", vendor_allows_sale()))


@router.get("/wishlist", response_model=list[ProductOut])
def wishlist(acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> list[ProductOut]:
    """Saved products that can still be bought; ones the shop has since unpublished are simply not listed."""
    rows = db.scalars(
        select(Product).join(WishlistItem, (WishlistItem.tenant_id == Product.tenant_id) & (WishlistItem.product_id == Product.id))
        .where(WishlistItem.tenant_id == acct.tenant_id, WishlistItem.account_id == acct.id, Product.status == "published", vendor_allows_sale())
        .order_by(WishlistItem.created_at.desc())
    ).all()
    return [catalog_service.product_out(db, p) for p in rows]


@router.get("/wishlist/slugs")
def wishlist_slugs(acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> list[str]:
    return list(db.scalars(select(Product.slug).join(WishlistItem, (WishlistItem.tenant_id == Product.tenant_id) & (WishlistItem.product_id == Product.id))
                           .where(WishlistItem.tenant_id == acct.tenant_id, WishlistItem.account_id == acct.id)).all())


@router.put("/wishlist/{slug}", status_code=204)
def wishlist_add(slug: str, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> None:
    p = _sellable(db, acct.tenant_id, slug)
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    exists = db.get(WishlistItem, (acct.tenant_id, acct.id, p.id))
    if exists is None:
        have = db.scalar(select(func.count()).select_from(WishlistItem).where(WishlistItem.tenant_id == acct.tenant_id, WishlistItem.account_id == acct.id)) or 0
        if not rules.can_add(have, rules.MAX_WISHLIST):
            raise HTTPException(status_code=422, detail=f"Your wishlist is full ({rules.MAX_WISHLIST} products). Remove some first.")
        db.add(WishlistItem(tenant_id=acct.tenant_id, account_id=acct.id, product_id=p.id))
        db.commit()


@router.delete("/wishlist/{slug}", status_code=204)
def wishlist_remove(slug: str, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> None:
    pid = db.scalar(select(Product.id).where(Product.tenant_id == acct.tenant_id, Product.slug == slug))
    if pid is not None:
        db.execute(delete(WishlistItem).where(WishlistItem.tenant_id == acct.tenant_id, WishlistItem.account_id == acct.id, WishlistItem.product_id == pid))
        db.commit()


# ---------- orders placed while signed in ----------

@router.get("/orders")
def my_orders(acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Order).where(Order.tenant_id == acct.tenant_id, Order.shopper_id == acct.id).order_by(Order.created_at.desc()).limit(100)).all()
    return [{"number": o.number, "status": o.status, "currency": o.currency, "total_minor": o.total_minor, "placed_at": o.created_at.isoformat()} for o in rows]


@router.get("/orders/{number}")
def my_order(number: int, acct: ShopperAccount = Depends(service.current_shopper), db: Session = Depends(get_db)) -> dict:
    o = db.scalar(select(Order).where(Order.tenant_id == acct.tenant_id, Order.shopper_id == acct.id, Order.number == number))
    if o is None:
        raise HTTPException(status_code=404, detail="Order not found")
    items = db.scalars(select(OrderItem).where(OrderItem.tenant_id == o.tenant_id, OrderItem.order_id == o.id)).all()
    return {
        "number": o.number, "status": o.status, "currency": o.currency, "subtotal_minor": o.subtotal_minor, "discount_minor": o.discount_minor, "tax_minor": o.tax_minor,
        "delivery_fee_minor": o.delivery_fee_minor, "total_minor": o.total_minor, "placed_at": o.created_at.isoformat(), "delivery": o.delivery,
        "shipments": [shipment_public(x) for x in shipments_for_order(db, o.tenant_id, o.id)],
        "items": [{"name": i.product_name, "quantity": i.quantity, "unit_price_minor": i.unit_price_minor, "line_total_minor": i.line_total_minor} for i in items],
    }
