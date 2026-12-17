
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import rules as report_rules
from app.audit.service import record_audit
from app.controls import analytics, rules, service
from app.controls.models import FeatureFlag, PlatformSetting
from app.core.config import get_settings
from app.core.db import get_db, set_rls_platform_read, utcnow
from app.iam.deps import require_platform_role
from app.iam.models import User
from app.iam.permissions import PLATFORM_ROLES
from app.tenancy.models import Tenant, TenantDomain

router = APIRouter(tags=["platform controls"])
any_platform_role = require_platform_role(*sorted(PLATFORM_ROLES))
owner_only = require_platform_role("superadmin")


@router.get("/platform/status")
def public_status(response: Response, db: Session = Depends(get_db)) -> dict:
    """What the website and apps may show everyone: maintenance, a banner, sign-up state and the currencies in use."""
    response.headers["Cache-Control"] = "public, max-age=30"
    m = service.get_setting(db, "maintenance")
    c = service.get_setting(db, "currencies")
    return {"maintenance": {"on": m["enabled"], "message": m["message"]} if m["enabled"] else {"on": False, "message": ""},
            "announcement": service.current_announcement(db), "signups_open": service.get_setting(db, "signups_open")["open"],
            "currencies": c["supported"], "default_currency": c["default"]}


@router.get("/admin/settings")
def list_settings(_: User = Depends(any_platform_role), db: Session = Depends(get_db)) -> dict:
    return {"settings": service.all_settings(db), "keys": list(rules.KEYS)}


@router.put("/admin/settings/{key}")
def put_setting(key: str, body: dict, request: Request, user: User = Depends(owner_only), db: Session = Depends(get_db)) -> dict:
    clean, problem = rules.validate(key, body)
    if key not in rules.DEFAULTS:
        raise HTTPException(status_code=404, detail="No such setting")
    if problem or clean is None:
        raise HTTPException(status_code=422, detail=problem)
    row = db.get(PlatformSetting, key)
    before = row.value if row else None
    if row is None:
        db.add(PlatformSetting(key=key, value=clean, updated_by=user.id))
    else:
        row.value, row.updated_by = clean, user.id
    record_audit(db, request, action="platform.setting_changed", entity_type="platform_setting", entity_id=key, actor_user_id=user.id, meta={"key": key, "before": before, "after": clean})
    db.commit()
    return {"key": key, "value": clean}


class FlagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="", max_length=200)
    enabled: bool = False
    rollout_pct: int = 0
    allow_tenants: list[str] = Field(default_factory=list)
    deny_tenants: list[str] = Field(default_factory=list)


@router.get("/admin/flags")
def list_flags(_: User = Depends(any_platform_role), db: Session = Depends(get_db)) -> dict:
    return {"flags": [service.flag_out(f) for f in db.scalars(select(FeatureFlag).order_by(FeatureFlag.key))]}


@router.put("/admin/flags/{key}")
def put_flag(key: str, body: FlagIn, request: Request, user: User = Depends(owner_only), db: Session = Depends(get_db)) -> dict:
    allow = [x.lower() for x in body.allow_tenants]
    deny = [x.lower() for x in body.deny_tenants]
    problems = rules.flag_problems(key, body.rollout_pct, allow, deny, body.description)
    if problems:
        raise HTTPException(status_code=422, detail=problems[0])
    f = db.get(FeatureFlag, key)
    created = f is None
    if f is None:
        f = FeatureFlag(key=key)
        db.add(f)
    f.description, f.enabled, f.rollout_pct, f.updated_by = body.description.strip(), body.enabled, body.rollout_pct, user.id
    f.allow_tenants, f.deny_tenants = list(dict.fromkeys(allow)), list(dict.fromkeys(deny))
    record_audit(db, request, action="platform.flag_created" if created else "platform.flag_changed", entity_type="feature_flag", entity_id=key, actor_user_id=user.id,
                 meta={"enabled": body.enabled, "rollout_pct": body.rollout_pct, "allow": len(allow), "deny": len(deny)})
    db.commit()
    return service.flag_out(f)


@router.delete("/admin/flags/{key}", status_code=204)
def delete_flag(key: str, request: Request, user: User = Depends(owner_only), db: Session = Depends(get_db)) -> Response:
    f = db.get(FeatureFlag, key)
    if f is None:
        raise HTTPException(status_code=404, detail="No such flag")
    db.delete(f)
    record_audit(db, request, action="platform.flag_deleted", entity_type="feature_flag", entity_id=key, actor_user_id=user.id)
    db.commit()
    return Response(status_code=204)


@router.get("/admin/tenants/{tenant_id}/flags")
def tenant_flags(tenant_id: str, _: User = Depends(any_platform_role), db: Session = Depends(get_db)) -> dict:
    """What each flag evaluates to for one shop: the answer the product itself would get."""
    import uuid

    try:
        tid = uuid.UUID(tenant_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Shop not found")
    set_rls_platform_read(db)
    if db.get(Tenant, tid) is None:
        raise HTTPException(status_code=404, detail="Shop not found")
    return {"flags": service.flags_for(db, tid)}


@router.get("/admin/analytics")
def platform_analytics(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    _: User = Depends(any_platform_role), db: Session = Depends(get_db),
) -> dict:
    s, e, problem = report_rules.parse_range(start, end, report_rules.day_of(utcnow()))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    set_rls_platform_read(db)
    return analytics.report(db, s, e)


@router.get("/internal/tls-ask", include_in_schema=False)
def tls_ask(domain: str = Query(max_length=253), key: str = Query(default="", max_length=200), db: Session = Depends(get_db)) -> Response:
    """For the reverse proxy only (Caddy `on_demand_tls { ask ... }`): 200 if a certificate may be issued for this host, 404 if not.
    Without this check anyone could point any name at the server and make it request certificates until the provider's limits are hit.
    Off (404) unless TLS_ASK_SECRET is set, and the proxy must send it as ?key=."""
    secret = get_settings().tls_ask_secret
    if not secret or not secrets.compare_digest(key, secret):
        raise HTTPException(status_code=404, detail="Not found")
    host = domain.strip().lower().rstrip(".")
    base = get_settings().platform_domain.lower()
    if host == base or host == f"www.{base}":
        return Response(status_code=200)
    if host.endswith(f".{base}"):
        slug = host[: -len(base) - 1]
        ok = bool(slug) and "." not in slug and db.scalar(select(Tenant.id).where(Tenant.slug == slug, Tenant.status == "active")) is not None
    else:
        ok = db.scalar(select(TenantDomain.id).join(Tenant, Tenant.id == TenantDomain.tenant_id).where(TenantDomain.domain == host, TenantDomain.verified_at.is_not(None), Tenant.status == "active")) is not None
    if not ok:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(status_code=200)
