from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import StrictBool, BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.abandoned import rules, service
from app.audit.service import record_audit
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission

router = APIRouter(tags=["abandoned checkouts"])


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    delay_minutes: int = rules.DEFAULT_DELAY


@router.get("/tenants/{tenant_id}/abandoned")
def abandoned(ctx: TenantContext = Depends(require_permission("orders:read")), db: Session = Depends(get_db)) -> dict:
    cfg = rules.parse_settings(ctx.tenant.settings, service.hold_minutes())
    return {"settings": cfg, "hold_minutes": service.hold_minutes(), "orders": service.waiting(db, ctx.tenant_id)}


@router.put("/tenants/{tenant_id}/abandoned/settings")
def save_settings(body: SettingsIn, request: Request, ctx: TenantContext = Depends(require_permission("orders:write")), db: Session = Depends(get_db)) -> dict:
    problem = rules.settings_problem(body.enabled, body.delay_minutes, service.hold_minutes())
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    s = dict(ctx.tenant.settings or {})
    s["abandoned_reminders"], s["abandoned_delay_minutes"] = body.enabled, body.delay_minutes
    ctx.tenant.settings = s  # reassigned so the JSON change is saved
    record_audit(db, request, action="abandoned.settings", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"enabled": body.enabled, "delay_minutes": body.delay_minutes})
    db.commit()
    return rules.parse_settings(ctx.tenant.settings, service.hold_minutes())
