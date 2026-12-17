import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.loyalty import rules, service
from app.shoppers import service as shopper_service
from app.shoppers.models import ShopperAccount
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["loyalty"])


class RedeemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    points: int | str | None = None


@router.get("/storefront/loyalty")
def my_rewards(tenant: Tenant = Depends(storefront_tenant), acct: ShopperAccount = Depends(shopper_service.current_shopper), db: Session = Depends(get_db)) -> dict:
    cfg = service.config(tenant)
    if not cfg["enabled"]:
        return {"enabled": False}
    out = {
        "enabled": True, "balance": max(0, service.balance(db, tenant.id, acct.id)), "point_value_minor": rules.POINT_VALUE_MINOR, "earn_pct": cfg["earn_pct"], "min_redeem_points": cfg["min_redeem_points"],
        "history": service.history(db, tenant.id, acct.id), "codes": service.my_codes(db, tenant.id, acct.id), "referrals_enabled": cfg["referrals_enabled"],
    }
    if cfg["referrals_enabled"]:
        code = service.referral_code(db, tenant.id, acct.id)
        db.commit()
        out["referral"] = {"code": code, "link": service.share_link(tenant, code), "referrer_points": cfg["referrer_points"], "referred_points": cfg["referred_points"], **service.referral_stats(db, tenant.id, acct.id)}
    return out


@router.post("/storefront/loyalty/redeem", status_code=201)
def redeem(body: RedeemIn, tenant: Tenant = Depends(storefront_tenant), acct: ShopperAccount = Depends(shopper_service.current_shopper), db: Session = Depends(get_db)) -> dict:
    points = body.points
    if isinstance(points, str):
        points = int(points) if points.strip().isdigit() else None
    out = service.redeem(db, tenant, acct, points)
    db.commit()
    return out


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    earn_pct: int
    min_redeem_points: int
    referrals_enabled: bool
    referrer_points: int
    referred_points: int
    referrer_monthly_cap: int


@router.get("/tenants/{tenant_id}/loyalty")
def staff_view(ctx: TenantContext = Depends(require_permission("customers:read")), db: Session = Depends(get_db)) -> dict:
    return {"settings": rules.parse(ctx.tenant.settings), "point_value_minor": rules.POINT_VALUE_MINOR, "summary": service.summary(db, ctx.tenant_id)}


@router.put("/tenants/{tenant_id}/loyalty/settings")
def save_settings(body: SettingsIn, request: Request, ctx: TenantContext = Depends(require_permission("customers:write")), db: Session = Depends(get_db)) -> dict:
    values = body.model_dump()
    problem = rules.problems(values)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    s = dict(ctx.tenant.settings or {})
    s["loyalty"] = values
    ctx.tenant.settings = s  # reassigned so the JSON change is saved
    record_audit(db, request, action="loyalty.settings", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta=values)
    db.commit()
    return rules.parse(ctx.tenant.settings)


class AdjustIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    points: int = Field(ge=-100_000, le=100_000)
    note: str = Field(min_length=3, max_length=200)


@router.post("/tenants/{tenant_id}/loyalty/adjust", status_code=201)
def adjust(body: AdjustIn, request: Request, ctx: TenantContext = Depends(require_permission("customers:write")), db: Session = Depends(get_db)) -> dict:
    """A person adds or removes points by hand (a goodwill gift, or fixing a mistake). The reason is kept and the change is audited."""
    if body.points == 0:
        raise HTTPException(status_code=422, detail="Enter a number of points other than 0.")
    acct = db.scalar(select(ShopperAccount).where(ShopperAccount.tenant_id == ctx.tenant_id, ShopperAccount.email == body.email.strip().lower()))
    if acct is None:
        raise HTTPException(status_code=404, detail="No shopper account with that email in this shop.")
    service.post(db, ctx.tenant_id, acct.id, "adjust", body.points, f"adjust:{uuid.uuid4()}", None, body.note.strip())
    record_audit(db, request, action="loyalty.adjusted", entity_type="shopper", entity_id=acct.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"points": body.points})
    db.commit()
    return {"balance": service.balance(db, ctx.tenant_id, acct.id)}
