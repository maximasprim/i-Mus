import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.shipping import rules
from app.shipping.models import ShippingZone
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["shipping"])


class ZoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    counties: list[str] = Field(min_length=1, max_length=47)
    fee_minor: int = Field(ge=0, le=100_000_000)
    free_over_minor: int | None = Field(default=None, gt=0, le=1_000_000_000)
    min_days: int = Field(default=1, ge=0, le=60)
    max_days: int = Field(default=3, ge=0, le=60)
    position: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True


class ZonePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    counties: list[str] | None = Field(default=None, min_length=1, max_length=47)
    fee_minor: int | None = Field(default=None, ge=0, le=100_000_000)
    free_over_minor: int | None = Field(default=None, gt=0, le=1_000_000_000)
    min_days: int | None = Field(default=None, ge=0, le=60)
    max_days: int | None = Field(default=None, ge=0, le=60)
    position: int | None = Field(default=None, ge=0, le=1000)
    is_active: bool | None = None


def as_dict(z: ShippingZone) -> dict:
    return {
        "id": str(z.id), "name": z.name, "counties": list(z.counties), "fee_minor": z.fee_minor, "free_over_minor": z.free_over_minor,
        "min_days": z.min_days, "max_days": z.max_days, "position": z.position, "is_active": z.is_active,
    }


def active_zones(db: Session, tenant_id: uuid.UUID) -> list[dict]:
    return [as_dict(z) for z in db.scalars(select(ShippingZone).where(ShippingZone.tenant_id == tenant_id, ShippingZone.is_active.is_(True)))]


def _check(db: Session, tenant_id: uuid.UUID, counties: list[str], is_active: bool, min_days: int, max_days: int, zone_id: str | None) -> list[str]:
    problem = rules.counties_problem(counties)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if max_days < min_days:
        raise HTTPException(status_code=422, detail="The longest delivery time cannot be shorter than the shortest.")
    canon = [rules.normalize_county(c) or c for c in counties]
    if is_active:
        clash = rules.overlap(active_zones(db, tenant_id), canon, ignore_id=zone_id)
        if clash:
            raise HTTPException(status_code=409, detail=f"Already served by another zone: {', '.join(clash)}.")
    return canon


def _zone(db: Session, tenant_id: uuid.UUID, zone_id: uuid.UUID) -> ShippingZone:
    z = db.scalar(select(ShippingZone).where(ShippingZone.tenant_id == tenant_id, ShippingZone.id == zone_id))
    if z is None:
        raise HTTPException(status_code=404, detail="Shipping zone not found")
    return z


@router.get("/tenants/{tenant_id}/shipping-zones")
def list_zones(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(ShippingZone).where(ShippingZone.tenant_id == ctx.tenant_id).order_by(ShippingZone.position, ShippingZone.name))
    return [as_dict(z) for z in rows]


@router.post("/tenants/{tenant_id}/shipping-zones", status_code=201)
def create_zone(body: ZoneIn, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> dict:
    canon = _check(db, ctx.tenant_id, body.counties, body.is_active, body.min_days, body.max_days, None)
    z = ShippingZone(tenant_id=ctx.tenant_id, **{**body.model_dump(), "counties": canon})
    db.add(z)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A zone with that name already exists.")
    record_audit(db, request, action="shipping_zone.created", entity_type="shipping_zone", entity_id=z.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return as_dict(z)


@router.patch("/tenants/{tenant_id}/shipping-zones/{zone_id}")
def update_zone(zone_id: uuid.UUID, body: ZonePatch, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> dict:
    z = _zone(db, ctx.tenant_id, zone_id)
    data = body.model_dump(exclude_unset=True)
    counties = data.get("counties", z.counties)
    canon = _check(db, ctx.tenant_id, counties, data.get("is_active", z.is_active), data.get("min_days", z.min_days), data.get("max_days", z.max_days), str(z.id))
    for k, v in data.items():
        if v is not None or k == "free_over_minor":
            setattr(z, k, v)
    z.counties = canon
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A zone with that name already exists.")
    record_audit(db, request, action="shipping_zone.updated", entity_type="shipping_zone", entity_id=z.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"fields": sorted(data)})
    db.commit()
    return as_dict(z)


@router.delete("/tenants/{tenant_id}/shipping-zones/{zone_id}", status_code=204)
def delete_zone(zone_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> None:
    z = _zone(db, ctx.tenant_id, zone_id)  # past orders keep the zone name and fee in their own record, so deleting is safe
    db.delete(z)
    record_audit(db, request, action="shipping_zone.deleted", entity_type="shipping_zone", entity_id=z.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


@router.get("/storefront/shipping")
def storefront_shipping(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    zones = active_zones(db, tenant.id)
    flat = int((tenant.settings or {}).get("delivery_fee_minor", 0))
    return {
        "uses_zones": bool(zones), "flat_fee_minor": flat,
        "zones": [{k: z[k] for k in ("name", "counties", "fee_minor", "free_over_minor", "min_days", "max_days")} for z in sorted(zones, key=lambda z: (z["position"], z["name"]))],
    }
