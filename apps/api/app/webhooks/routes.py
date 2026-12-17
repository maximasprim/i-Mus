import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.webhooks import rules
from app.webhooks.models import WebhookDelivery, WebhookEndpoint

router = APIRouter(prefix="/tenants/{tenant_id}/webhooks", tags=["webhooks"])
NEED = Depends(require_permission("settings:write"))


class EndpointIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=600)
    events: list[str] = Field(max_length=20)


class EndpointPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str | None = Field(default=None, max_length=600)
    events: list[str] | None = Field(default=None, max_length=20)
    is_active: bool | None = None


def _allow_http() -> bool:
    return get_settings().environment != "production"  # local testing may use http; a live shop may not


def _check(url: str | None, events: list[str] | None) -> None:
    if url is not None:
        problem = rules.url_problem(url, allow_http=_allow_http())
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    if events is not None:
        problem = rules.events_problem(events)
        if problem:
            raise HTTPException(status_code=422, detail=problem)


def _out(e: WebhookEndpoint) -> dict:
    return {"id": str(e.id), "url": e.url, "events": e.events, "is_active": e.is_active, "failed_in_a_row": e.failed_in_a_row, "disabled_reason": e.disabled_reason,
            "secret_hint": "…" + e.secret[-4:], "created_at": e.created_at.isoformat()}


def _get(db: Session, tenant_id: uuid.UUID, endpoint_id: uuid.UUID) -> WebhookEndpoint:
    e = db.scalar(select(WebhookEndpoint).where(WebhookEndpoint.tenant_id == tenant_id, WebhookEndpoint.id == endpoint_id))
    if e is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    return e


@router.get("")
def list_endpoints(ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(WebhookEndpoint).where(WebhookEndpoint.tenant_id == ctx.tenant_id).order_by(WebhookEndpoint.created_at)).all()
    return {"events": list(rules.EVENTS), "max_endpoints": rules.MAX_ENDPOINTS, "endpoints": [_out(e) for e in rows]}


@router.post("", status_code=201)
def create_endpoint(body: EndpointIn, request: Request, ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> dict:
    _check(body.url, body.events)
    have = db.scalar(select(func.count()).select_from(WebhookEndpoint).where(WebhookEndpoint.tenant_id == ctx.tenant_id)) or 0
    if have >= rules.MAX_ENDPOINTS:
        raise HTTPException(status_code=422, detail=f"You can have up to {rules.MAX_ENDPOINTS} webhooks. Remove one first.")
    secret = rules.new_secret(secrets.token_hex(24))
    e = WebhookEndpoint(tenant_id=ctx.tenant_id, url=body.url.strip(), events=rules.normalize_events(body.events), secret=secret)
    db.add(e)
    db.flush()
    record_audit(db, request, action="webhook.created", entity_type="webhook", entity_id=e.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {**_out(e), "secret": secret}  # the only time the whole secret is shown


@router.patch("/{endpoint_id}")
def update_endpoint(endpoint_id: uuid.UUID, body: EndpointPatch, request: Request, ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> dict:
    e = _get(db, ctx.tenant_id, endpoint_id)
    _check(body.url, body.events)
    if body.url is not None:
        e.url = body.url.strip()
    if body.events is not None:
        e.events = rules.normalize_events(body.events)
    if body.is_active is not None:
        e.is_active = body.is_active
        if body.is_active:
            e.failed_in_a_row, e.disabled_reason = 0, None
    record_audit(db, request, action="webhook.updated", entity_type="webhook", entity_id=e.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _out(e)


@router.post("/{endpoint_id}/rotate-secret")
def rotate_secret(endpoint_id: uuid.UUID, request: Request, ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> dict:
    e = _get(db, ctx.tenant_id, endpoint_id)
    e.secret = rules.new_secret(secrets.token_hex(24))
    record_audit(db, request, action="webhook.secret_rotated", entity_type="webhook", entity_id=e.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {**_out(e), "secret": e.secret}


@router.delete("/{endpoint_id}", status_code=204)
def delete_endpoint(endpoint_id: uuid.UUID, request: Request, ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> None:
    e = _get(db, ctx.tenant_id, endpoint_id)
    for d in db.scalars(select(WebhookDelivery).where(WebhookDelivery.tenant_id == ctx.tenant_id, WebhookDelivery.endpoint_id == e.id)).all():
        db.delete(d)
    db.delete(e)
    record_audit(db, request, action="webhook.deleted", entity_type="webhook", entity_id=endpoint_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


@router.post("/{endpoint_id}/test")
def send_test(endpoint_id: uuid.UUID, ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> dict:
    e = _get(db, ctx.tenant_id, endpoint_id)
    now = utcnow()
    d = WebhookDelivery(tenant_id=ctx.tenant_id, endpoint_id=e.id, event="webhook.test", payload={}, next_attempt_at=now)
    d.id = uuid.uuid4()
    d.payload = {"id": str(d.id), "event": "webhook.test", "created_at": now.isoformat(), "tenant_id": str(ctx.tenant_id), "data": {"message": "This is a test from your shop."}}
    db.add(d)
    db.commit()
    return {"delivery_id": str(d.id), "note": "Queued. It is sent within a minute; refresh the delivery list to see the result."}


@router.get("/{endpoint_id}/deliveries")
def deliveries(endpoint_id: uuid.UUID, limit: int = Query(default=30, ge=1, le=100), ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> list[dict]:
    _get(db, ctx.tenant_id, endpoint_id)
    rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.tenant_id == ctx.tenant_id, WebhookDelivery.endpoint_id == endpoint_id).order_by(WebhookDelivery.created_at.desc()).limit(limit)).all()
    return [{"id": str(d.id), "event": d.event, "status": d.status, "attempts": d.attempts, "last_status_code": d.last_status_code, "last_error": d.last_error,
             "created_at": d.created_at.isoformat(), "sent_at": d.sent_at.isoformat() if d.sent_at else None} for d in rows]


@router.post("/deliveries/{delivery_id}/retry")
def retry(delivery_id: uuid.UUID, ctx: TenantContext = NEED, db: Session = Depends(get_db)) -> dict:
    d = db.scalar(select(WebhookDelivery).where(WebhookDelivery.tenant_id == ctx.tenant_id, WebhookDelivery.id == delivery_id))
    if d is None:
        raise HTTPException(status_code=404, detail="Delivery not found")
    if d.status != "failed":
        raise HTTPException(status_code=422, detail="Only failed deliveries can be retried.")
    e = _get(db, ctx.tenant_id, d.endpoint_id)
    if not e.is_active:
        raise HTTPException(status_code=422, detail="Turn the webhook back on first.")
    d.status, d.attempts, d.next_attempt_at, d.last_error = "queued", 0, utcnow(), None
    db.commit()
    return {"id": str(d.id), "status": d.status}
