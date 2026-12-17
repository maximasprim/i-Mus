import uuid
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.netinfo import client_ip
from app.ai import service as ai_service
from app.ai import support_rules as rules
from app.audit.service import record_audit
from app.core.db import get_db, set_rls_tenant, utcnow
from app.core.ratelimit import limiter
from app.iam.deps import TenantContext, require_permission
from app.support import service
from app.support.models import SupportArticle, SupportRequest
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["support"])


class ArticleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=300)
    body: str = Field(max_length=20000)
    published: bool = True


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=300)


class RequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    contact: str = Field(max_length=300)
    message: str = Field(max_length=3000)
    reason: str | None = Field(default=None, max_length=60)


def _article(a: SupportArticle) -> dict:
    return {"id": str(a.id), "title": a.title, "body": a.body, "published": a.published, "updated_at": a.updated_at.isoformat()}


def _clean_article(body: ArticleIn) -> dict:
    clean, errs = rules.validate_article(body.title, body.body)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": errs})
    return clean


def _owned(db: Session, tenant_id: uuid.UUID, article_id: uuid.UUID) -> SupportArticle:
    a = db.scalar(select(SupportArticle).where(SupportArticle.tenant_id == tenant_id, SupportArticle.id == article_id))
    if a is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return a


# ---------- staff: approved articles ----------

@router.get("/tenants/{tenant_id}/support/articles")
def list_articles(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(SupportArticle).where(SupportArticle.tenant_id == ctx.tenant_id).order_by(SupportArticle.title)).all()
    return {"items": [_article(a) for a in rows], "max": rules.MAX_ARTICLES_PER_SHOP}


@router.post("/tenants/{tenant_id}/support/articles", status_code=201)
def create_article(
    body: ArticleIn, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> dict:
    clean = _clean_article(body)
    n = db.scalar(select(func.count()).select_from(SupportArticle).where(SupportArticle.tenant_id == ctx.tenant_id)) or 0
    if n >= rules.MAX_ARTICLES_PER_SHOP:
        raise HTTPException(status_code=422, detail={"errors": [f"You can keep up to {rules.MAX_ARTICLES_PER_SHOP} articles."]})
    a = SupportArticle(tenant_id=ctx.tenant_id, title=clean["title"], body=clean["body"], published=body.published)
    db.add(a)
    db.flush()
    record_audit(db, request, action="support.article_created", entity_type="support_article", entity_id=a.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _article(a)


@router.put("/tenants/{tenant_id}/support/articles/{article_id}")
def update_article(
    article_id: uuid.UUID, body: ArticleIn, request: Request,
    ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> dict:
    a = _owned(db, ctx.tenant_id, article_id)
    clean = _clean_article(body)
    a.title, a.body, a.published = clean["title"], clean["body"], body.published
    record_audit(db, request, action="support.article_updated", entity_type="support_article", entity_id=a.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return _article(a)


@router.delete("/tenants/{tenant_id}/support/articles/{article_id}", status_code=204)
def delete_article(
    article_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> None:
    a = _owned(db, ctx.tenant_id, article_id)
    db.delete(a)
    record_audit(db, request, action="support.article_deleted", entity_type="support_article", entity_id=article_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


# ---------- staff: switch and handoffs ----------

@router.get("/tenants/{tenant_id}/support/settings")
def get_settings(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> dict:
    return {"enabled": service.is_enabled(db, ctx.tenant_id), "ai_available": ai_service.get_provider() is not None}


@router.put("/tenants/{tenant_id}/support/settings")
def put_settings(
    request: Request, body: dict = Body(...), ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> dict:
    if set(body) != {"enabled"} or not isinstance(body["enabled"], bool):
        raise HTTPException(status_code=422, detail='Send {"enabled": true or false}.')
    service.set_enabled(db, ctx.tenant_id, body["enabled"])
    record_audit(db, request, action="support.assistant_toggled", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"enabled": body["enabled"]})
    db.commit()
    return {"enabled": body["enabled"]}


@router.get("/tenants/{tenant_id}/support/requests")
def list_requests(
    status: Literal["open", "resolved", "all"] = "open",
    ctx: TenantContext = Depends(require_permission("customers:read")), db: Session = Depends(get_db),
) -> dict:
    stmt = select(SupportRequest).where(SupportRequest.tenant_id == ctx.tenant_id)
    if status != "all":
        stmt = stmt.where(SupportRequest.status == status)
    rows = db.scalars(stmt.order_by(SupportRequest.created_at.desc()).limit(200)).all()
    return {"items": [{"id": str(r.id), "name": r.name, "contact": r.contact, "message": r.message, "reason": r.reason, "status": r.status, "created_at": r.created_at.isoformat()} for r in rows]}


@router.patch("/tenants/{tenant_id}/support/requests/{request_id}")
def update_request(
    request_id: uuid.UUID, request: Request, body: dict = Body(...),
    ctx: TenantContext = Depends(require_permission("customers:write")), db: Session = Depends(get_db),
) -> dict:
    if set(body) != {"status"} or body["status"] not in ("open", "resolved"):
        raise HTTPException(status_code=422, detail='Send {"status": "open" or "resolved"}.')
    r = db.scalar(select(SupportRequest).where(SupportRequest.tenant_id == ctx.tenant_id, SupportRequest.id == request_id))
    if r is None:
        raise HTTPException(status_code=404, detail="Request not found")
    r.status = body["status"]
    r.resolved_at = utcnow() if r.status == "resolved" else None
    record_audit(db, request, action="support.request_updated", entity_type="support_request", entity_id=r.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"status": r.status})
    db.commit()
    return {"id": str(r.id), "status": r.status}


# ---------- public storefront ----------

@router.get("/storefront/support")
def support_status(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    return {"enabled": service.is_enabled(db, tenant.id)}


@router.post("/storefront/support/ask")
def support_ask(body: AskIn, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    if not service.is_enabled(db, tenant.id):
        raise HTTPException(status_code=404, detail="Not available")
    ip = client_ip(request)
    if not limiter.allow(f"support:{tenant.id}:{ip}", service.IP_ASK_LIMIT, 60):
        raise HTTPException(status_code=429, detail={"code": "ai_rate", "message": "Too many questions. Please wait a minute."})
    return service.ask(db, tenant_id=tenant.id, question=body.question)


@router.post("/storefront/support/request", status_code=201)
def support_request(body: RequestIn, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    if not service.is_enabled(db, tenant.id):
        raise HTTPException(status_code=404, detail="Not available")
    ip = client_ip(request)
    if not limiter.allow(f"support-req:{tenant.id}:{ip}", service.IP_REQUEST_LIMIT, 60):
        raise HTTPException(status_code=429, detail="Too many requests. Please wait a minute.")
    clean, errs = rules.validate_request(body.name, body.contact, body.message)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": errs})
    set_rls_tenant(db, tenant.id)
    service.create_request(db, tenant.id, clean, body.reason)
    db.commit()
    return {"received": True, "message": "Thank you. A person from the shop will get back to you."}
