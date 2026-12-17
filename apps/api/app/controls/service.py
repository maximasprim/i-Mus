import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import rules as report_rules
from app.controls import rules
from app.controls.models import FeatureFlag, PlatformSetting
from app.core.db import utcnow


def get_setting(db: Session, key: str) -> dict:
    row = db.get(PlatformSetting, key)
    return {**rules.DEFAULTS[key], **(row.value if row else {})}


def all_settings(db: Session) -> dict:
    return {k: get_setting(db, k) for k in rules.KEYS}


def maintenance_problem(db: Session) -> None:
    """Raises 503 with the platform's message when maintenance mode is on. Used by checkout and sign-up only:
    payment callbacks, sign-in and staff tools must keep working so money already in flight is never lost."""
    m = get_setting(db, "maintenance")
    if m["enabled"]:
        raise HTTPException(status_code=503, detail=m["message"] or "We are doing maintenance. Please try again shortly.")


def signups_problem(db: Session) -> None:
    if not get_setting(db, "signups_open")["open"]:
        raise HTTPException(status_code=403, detail="New sign-ups are paused right now. Please try again later.")


def current_announcement(db: Session) -> dict | None:
    a = get_setting(db, "announcement")
    return {"level": a["level"], "text": a["text"]} if rules.announcement_visible(a, report_rules.day_of(utcnow())) else None


def flag_out(f: FeatureFlag) -> dict:
    return {"key": f.key, "description": f.description, "enabled": f.enabled, "rollout_pct": f.rollout_pct,
            "allow_tenants": list(f.allow_tenants or []), "deny_tenants": list(f.deny_tenants or []), "updated_at": f.updated_at.isoformat() if f.updated_at else None}


def enabled_for(db: Session, key: str, tenant_id: uuid.UUID) -> bool:
    """Whether a flag is on for a shop. An unknown flag is off."""
    f = db.get(FeatureFlag, key)
    return bool(f) and rules.flag_on(f.key, f.enabled, f.rollout_pct, list(f.allow_tenants or []), list(f.deny_tenants or []), str(tenant_id))


def flags_for(db: Session, tenant_id: uuid.UUID) -> dict[str, bool]:
    return {f.key: rules.flag_on(f.key, f.enabled, f.rollout_pct, list(f.allow_tenants or []), list(f.deny_tenants or []), str(tenant_id)) for f in db.scalars(select(FeatureFlag).order_by(FeatureFlag.key))}
