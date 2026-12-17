"""The one place AI calls are made. Every feature goes through `run_structured`, so quota, rate limit, timeout,
retry, output validation and usage recording cannot be skipped by a feature."""

import uuid
from collections.abc import Callable

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import rules
from app.ai.models import AIUsage
from app.ai.providers import AIError, Provider, build_provider
from app.analytics import rules as report_rules
from app.billing.service import get_entitlements
from app.core.config import get_settings
from app.core.db import set_rls_tenant, utcnow
from app.core.ratelimit import limiter

RATE_LIMIT = 10  # AI calls per user per minute
ATTEMPTS = 2  # one try plus one retry, and only for transient provider errors


def get_provider() -> Provider | None:
    return build_provider(get_settings())


def _month_bounds() -> tuple:
    today = report_rules.day_of(utcnow())
    return report_rules.utc_bounds(today.replace(day=1), today)


def vision_enabled() -> bool:
    return bool(get_settings().ai_vision)


def monthly_limit(db: Session, tenant_id: uuid.UUID) -> int | None:
    limits = get_entitlements(db, tenant_id).limits
    if "ai_requests_per_month" in limits:
        return limits["ai_requests_per_month"]  # None here is an explicit "unlimited" for that plan
    return get_settings().ai_default_monthly_requests


def used_this_month(db: Session, tenant_id: uuid.UUID) -> int:
    lo, hi = _month_bounds()
    return int(db.scalar(
        select(func.count()).select_from(AIUsage).where(
            AIUsage.tenant_id == tenant_id, AIUsage.status.in_(("ok", "invalid")), AIUsage.created_at >= lo, AIUsage.created_at < hi,
            AIUsage.feature != "copilot_plan",  # choosing a tool is half of one question; only the answer counts against the allowance
        )
    ) or 0)


def usage_summary(db: Session, tenant_id: uuid.UUID) -> dict:
    lo, hi = _month_bounds()
    row = db.execute(
        select(func.count(), func.coalesce(func.sum(AIUsage.input_tokens), 0), func.coalesce(func.sum(AIUsage.output_tokens), 0), func.coalesce(func.sum(AIUsage.cost_micros), 0))
        .where(AIUsage.tenant_id == tenant_id, AIUsage.created_at >= lo, AIUsage.created_at < hi)
    ).one()
    limit = monthly_limit(db, tenant_id)
    used = used_this_month(db, tenant_id)
    return {
        "enabled": get_provider() is not None, "limit": limit, "used": used, "remaining": None if limit is None else max(0, limit - used),
        "calls_including_failures": int(row[0]), "input_tokens": int(row[1]), "output_tokens": int(row[2]), "estimated_cost_micros_usd": int(row[3]),
    }


def _record(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None, feature: str, status: str, *, model: str = "", tin: int = 0, tout: int = 0) -> None:
    s = get_settings()
    db.add(AIUsage(
        tenant_id=tenant_id, user_id=user_id, feature=feature, model=model, input_tokens=tin, output_tokens=tout, status=status,
        cost_micros=rules.cost_micros(tin, tout, s.ai_price_input_micros_per_million, s.ai_price_output_micros_per_million),
    ))
    db.commit()  # usage is recorded even when the feature then fails, so a provider's bill always has a matching row
    set_rls_tenant(db, tenant_id)  # the commit ended the transaction that carried the tenant scope; restore it for what follows


def run_structured(
    db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID | None, feature: str, system: str, user_prompt: str,
    validate: Callable[[object], tuple[dict | None, str | None]], rate_key: str | None = None, rate_limit: int | None = None,
    image: tuple[bytes, str] | None = None,
) -> dict:
    """Runs one guarded AI call and returns the validated result. Raises HTTPException with a code the UI can show:
    ai_unavailable (503), ai_quota (429), ai_rate (429), ai_failed (502)."""
    provider = get_provider()
    if provider is None:
        raise HTTPException(status_code=503, detail={"code": "ai_unavailable", "message": "AI help is not switched on for this platform yet."})
    if image is not None and not vision_enabled():
        raise HTTPException(status_code=503, detail={"code": "ai_unavailable", "message": "Photo analysis is not switched on for this platform yet."})
    if not limiter.allow(rate_key or f"ai:{tenant_id}:{user_id}", rate_limit or RATE_LIMIT, 60):
        raise HTTPException(status_code=429, detail={"code": "ai_rate", "message": "Too many AI requests. Please wait a minute."})
    problem = rules.quota_problem(monthly_limit(db, tenant_id), used_this_month(db, tenant_id))
    if problem:
        raise HTTPException(status_code=429, detail={"code": "ai_quota", "message": problem})

    s = get_settings()
    result = None
    for attempt in range(ATTEMPTS):
        try:
            if image is None:
                result = provider.complete(system, user_prompt, timeout=s.ai_timeout_seconds, max_output_tokens=s.ai_max_output_tokens)
            else:
                result = provider.complete_vision(system, user_prompt, image[0], image[1], timeout=s.ai_timeout_seconds, max_output_tokens=s.ai_max_output_tokens)
            break
        except AIError as exc:
            if not exc.transient or attempt == ATTEMPTS - 1:
                _record(db, tenant_id, user_id, feature, "error")
                raise HTTPException(status_code=502, detail={"code": "ai_failed", "message": "The AI service is not responding right now. Please try again shortly."})
    assert result is not None
    clean, why = validate(rules.parse_json_object(result.text))
    if clean is None:
        _record(db, tenant_id, user_id, feature, "invalid", model=result.model, tin=result.input_tokens, tout=result.output_tokens)
        raise HTTPException(status_code=502, detail={"code": "ai_failed", "message": "The AI gave an answer we could not use. Please try again."})
    _record(db, tenant_id, user_id, feature, "ok", model=result.model, tin=result.input_tokens, tout=result.output_tokens)
    return clean
