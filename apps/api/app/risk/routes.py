from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.risk import service

router = APIRouter(tags=["risk"])


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_key: str = Field(min_length=3, max_length=60)
    status: Literal["watching", "dismissed", "confirmed"]
    note: str = Field(default="", max_length=300)


@router.get("/tenants/{tenant_id}/risk/flags")
def flags(ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db)) -> dict:
    """Things worth a person's attention, recomputed from live data. Nothing here blocks anyone or moves money."""
    items = service.scan(db, ctx.tenant_id, utcnow())
    return {
        "items": items, "automatic_actions": False, "uses_ai": False,
        "about": "Fixed thresholds on recent payments, orders, refunds and stock, plus one simple statistic for unusually large orders. A flag is a prompt to look, not a finding.",
        "rules": sorted({"payment_failures", "order_velocity", "unusual_value", "refund_pattern", "stock_drop", "stock_repeat", "negative_stock"}),
    }


@router.post("/tenants/{tenant_id}/risk/reviews")
def review_flag(
    body: ReviewIn, request: Request, ctx: TenantContext = Depends(require_permission("orders:write")), db: Session = Depends(get_db),
) -> dict:
    try:
        out = service.review(db, ctx.tenant_id, ctx.user.id, subject_key=body.subject_key, status=body.status, note=body.note.strip(), now=utcnow())
    except LookupError:
        raise HTTPException(status_code=404, detail="That flag is no longer raised.")
    record_audit(db, request, action="risk.flag_reviewed", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"status": body.status, "rule": body.subject_key.split(":")[0]})
    db.commit()
    return out
