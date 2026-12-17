import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import StrictInt, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db, utcnow
from app.core.security import verify_password
from app.customers.models import Customer
from app.iam.deps import TenantContext, get_current_user, require_permission
from app.iam.models import User
from app.privacy import rules, service
from app.shoppers import service as shopper_service
from app.shoppers.models import ShopperAccount
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["privacy"])

# Only the owner role holds "*", so these two are owner-only without being listed on any other role.
EXPORT = "data:export"
MANAGE = "privacy:manage"


def _download(data: dict, name: str) -> Response:
    body = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    return Response(content=body, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"', "Cache-Control": "no-store"})


@router.get("/storefront/account/export")
def my_data(tenant: Tenant = Depends(storefront_tenant), acct: ShopperAccount = Depends(shopper_service.current_shopper), db: Session = Depends(get_db)) -> Response:
    return _download(service.shopper_export(db, tenant, acct), rules.export_filename("my-data", utcnow()))


def _customer(db: Session, ctx: TenantContext, customer_id: uuid.UUID) -> Customer:
    c = db.scalar(select(Customer).where(Customer.tenant_id == ctx.tenant_id, Customer.id == customer_id))
    if c is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return c


@router.get("/tenants/{tenant_id}/customers/{customer_id}/export")
def customer_data(customer_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("customers:read")), db: Session = Depends(get_db)) -> Response:
    """For answering a customer who asks what the shop holds about them."""
    c = _customer(db, ctx, customer_id)
    record_audit(db, request, action="privacy.customer_exported", entity_type="customer", entity_id=c.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _download(service.customer_export(db, ctx.tenant, c), rules.export_filename("customer", utcnow()))


class EraseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = False
    reason: str = Field(min_length=3, max_length=200)


@router.post("/tenants/{tenant_id}/customers/{customer_id}/erase")
def erase_customer(customer_id: uuid.UUID, body: EraseIn, request: Request, ctx: TenantContext = Depends(require_permission("customers:write")), db: Session = Depends(get_db)) -> dict:
    """Removes a customer's name, phone, email, notes and delivery details from the customer record and their orders. Order totals and payments stay. This cannot be undone."""
    if not body.confirm:
        raise HTTPException(status_code=422, detail="Confirm that you want to erase this customer. It cannot be undone.")
    c = _customer(db, ctx, customer_id)
    if rules.is_erased(c.phone):
        raise HTTPException(status_code=409, detail="This customer has already been erased.")
    out = service.erase_customer(db, ctx.tenant_id, c)
    if "problem" in out:
        raise HTTPException(status_code=422, detail=out["problem"])
    record_audit(db, request, action="privacy.customer_erased", entity_type="customer", entity_id=c.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"reason": body.reason.strip(), "orders": out["orders_scrubbed"]})
    db.commit()
    return {"erased": True, **out}


class RetentionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pii_retention_months: StrictInt


@router.get("/tenants/{tenant_id}/privacy")
def privacy_settings(ctx: TenantContext = Depends(require_permission(MANAGE))) -> dict:
    return {"pii_retention_months": rules.parse_retention(ctx.tenant.settings), "min_months": rules.MIN_RETENTION_MONTHS, "max_months": rules.MAX_RETENTION_MONTHS}


@router.put("/tenants/{tenant_id}/privacy")
def save_privacy(body: RetentionIn, request: Request, ctx: TenantContext = Depends(require_permission(MANAGE)), db: Session = Depends(get_db)) -> dict:
    problem = rules.retention_problem(body.pii_retention_months)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    s = dict(ctx.tenant.settings or {})
    s["pii_retention_months"] = body.pii_retention_months
    ctx.tenant.settings = s  # reassigned so the JSON change is saved
    record_audit(db, request, action="privacy.retention_changed", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"months": body.pii_retention_months})
    db.commit()
    return {"pii_retention_months": body.pii_retention_months}


@router.get("/tenants/{tenant_id}/export.zip")
def shop_data(request: Request, ctx: TenantContext = Depends(require_permission(EXPORT)), db: Session = Depends(get_db)) -> Response:
    data = service.shop_export_zip(db, ctx.tenant)
    record_audit(db, request, action="privacy.shop_exported", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return Response(content=data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{rules.export_filename(ctx.tenant.slug + "-export", utcnow())}.zip"', "Cache-Control": "no-store"})


@router.get("/auth/me/export")
def my_account_data(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    return _download(service.user_export(db, user), rules.export_filename("my-account", utcnow()))


class DeleteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=200)
    confirm: bool = False


@router.post("/auth/me/delete")
def delete_my_account(body: DeleteIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not body.confirm:
        raise HTTPException(status_code=422, detail="Confirm that you want to delete your account. It cannot be undone.")
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=403, detail="Your password is not right.")
    blocked = rules.deletion_blocked_reasons(service.owned_shops(db, user), user.platform_role)
    if blocked:
        raise HTTPException(status_code=409, detail=" ".join(blocked))
    record_audit(db, request, action="user.deleted", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    service.delete_user(db, user)
    db.commit()
    return {"deleted": True}
