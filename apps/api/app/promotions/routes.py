import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.promotions import rules
from app.promotions.models import Promotion

router = APIRouter(tags=["promotions"])


class PromotionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    kind: str
    value: int
    min_subtotal_minor: int = Field(default=0, ge=0, le=100_000_000)
    max_uses: int | None = Field(default=None, ge=1, le=1_000_000)
    per_customer_limit: int | None = Field(default=None, ge=1, le=1000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class PromotionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool | None = None
    max_uses: int | None = Field(default=None, ge=1, le=1_000_000)
    ends_at: datetime | None = None
    clear_ends_at: bool = False


def _out(p: Promotion) -> dict:
    return {
        "id": str(p.id), "code": p.code, "kind": p.kind, "value": p.value, "min_subtotal_minor": p.min_subtotal_minor,
        "max_uses": p.max_uses, "per_customer_limit": p.per_customer_limit, "times_used": p.times_used, "is_active": p.is_active,
        "starts_at": p.starts_at.isoformat() if p.starts_at else None, "ends_at": p.ends_at.isoformat() if p.ends_at else None,
    }


@router.get("/tenants/{tenant_id}/promotions")
def list_promotions(ctx: TenantContext = Depends(require_permission("promotions:read")), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(Promotion).where(Promotion.tenant_id == ctx.tenant_id).order_by(Promotion.created_at.desc(), Promotion.id))
    return {"items": [_out(p) for p in rows]}


@router.post("/tenants/{tenant_id}/promotions", status_code=201)
def create_promotion(
    body: PromotionIn, request: Request,
    ctx: TenantContext = Depends(require_permission("promotions:write")), db: Session = Depends(get_db),
) -> dict:
    code = rules.normalize_code(body.code)
    if code is None:
        raise HTTPException(status_code=422, detail="Codes are 3 to 30 letters, numbers, dashes or underscores.")
    problem = rules.value_problem(body.kind, body.value) or rules.window_problem(body.starts_at, body.ends_at)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    p = Promotion(
        tenant_id=ctx.tenant_id, code=code, kind=body.kind, value=body.value, min_subtotal_minor=body.min_subtotal_minor,
        max_uses=body.max_uses, per_customer_limit=body.per_customer_limit, starts_at=body.starts_at, ends_at=body.ends_at,
    )
    db.add(p)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already have a code with that name.")
    record_audit(db, request, action="promotion.created", entity_type="promotion", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _out(p)


@router.patch("/tenants/{tenant_id}/promotions/{promotion_id}")
def update_promotion(
    promotion_id: uuid.UUID, body: PromotionPatch, request: Request,
    ctx: TenantContext = Depends(require_permission("promotions:write")), db: Session = Depends(get_db),
) -> dict:
    p = db.scalar(select(Promotion).where(Promotion.tenant_id == ctx.tenant_id, Promotion.id == promotion_id))
    if p is None:
        raise HTTPException(status_code=404, detail="Promotion not found")
    if body.max_uses is not None:
        if body.max_uses < p.times_used:
            raise HTTPException(status_code=422, detail=f"{p.times_used} uses are already taken; the limit cannot be lower.")
        p.max_uses = body.max_uses
    if body.ends_at is not None:
        problem = rules.window_problem(p.starts_at, body.ends_at)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        p.ends_at = body.ends_at
    if body.clear_ends_at:
        p.ends_at = None
    if body.is_active is not None:
        p.is_active = body.is_active
    record_audit(db, request, action="promotion.updated", entity_type="promotion", entity_id=p.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _out(p)
