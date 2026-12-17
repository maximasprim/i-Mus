from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.netinfo import client_ip
from app.ai import service as ai_service
from app.ai import shopper
from app.audit.service import record_audit
from app.core.ratelimit import limiter
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.storefront import layout_rules, pages_rules, templates, theme_rules
from app.storefront.models import ShopImage, ShopLogo, ShopPage, StorefrontLayout, StorefrontTheme
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["storefront"])


def _stored(db: Session, tenant_id) -> dict | None:
    row = db.scalar(select(StorefrontTheme).where(StorefrontTheme.tenant_id == tenant_id))
    return row.theme if row else None


@router.get("/storefront/theme")
def public_theme(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    theme = theme_rules.resolve(_stored(db, tenant.id))
    has_logo = db.scalar(select(ShopLogo.tenant_id).where(ShopLogo.tenant_id == tenant.id)) is not None
    return {**theme, "title": theme["title"] or tenant.name, "has_logo": has_logo}


@router.get("/tenants/{tenant_id}/storefront/theme")
def get_theme(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> dict:
    has_logo = db.scalar(select(ShopLogo.tenant_id).where(ShopLogo.tenant_id == ctx.tenant_id)) is not None
    return {"has_logo": has_logo, "theme": theme_rules.resolve(_stored(db, ctx.tenant_id)), "presets": list(theme_rules.PRESETS), "grid_columns": list(theme_rules.GRID_COLUMNS)}


@router.put("/tenants/{tenant_id}/storefront/theme")
def put_theme(
    request: Request, body: dict = Body(...),
    ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> dict:
    clean, problems = theme_rules.validate(body)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": problems})
    row = db.scalar(select(StorefrontTheme).where(StorefrontTheme.tenant_id == ctx.tenant_id))
    if row is None:
        db.add(StorefrontTheme(tenant_id=ctx.tenant_id, theme=clean))
    else:
        row.theme = clean
    record_audit(db, request, action="storefront.theme_updated", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"theme": clean}


# ---------- shopper assistant (optional, off until the shop turns it on) ----------

class AssistantAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=300)


@router.get("/storefront/assistant")
def assistant_status(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    return {"enabled": shopper.is_enabled(db, tenant.id) and ai_service.get_provider() is not None}


@router.post("/storefront/assistant")
def assistant_ask(
    body: AssistantAsk, request: Request, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db),
) -> dict:
    if not shopper.is_enabled(db, tenant.id):
        raise HTTPException(status_code=404, detail="Not available")
    ip = client_ip(request)
    if not limiter.allow(f"shopper:{tenant.id}:{ip}", shopper.IP_LIMIT, 60):
        raise HTTPException(status_code=429, detail={"code": "ai_rate", "message": "Too many questions. Please wait a minute."})
    return shopper.find(db, tenant_id=tenant.id, question=body.question)


@router.get("/tenants/{tenant_id}/storefront/assistant")
def get_assistant(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> dict:
    return {"enabled": shopper.is_enabled(db, ctx.tenant_id), "ai_available": ai_service.get_provider() is not None}


@router.put("/tenants/{tenant_id}/storefront/assistant")
def put_assistant(
    request: Request, body: dict = Body(...),
    ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> dict:
    if set(body) != {"enabled"} or not isinstance(body["enabled"], bool):
        raise HTTPException(status_code=422, detail="Send {\"enabled\": true or false}.")
    shopper.set_enabled(db, ctx.tenant_id, body["enabled"])
    record_audit(db, request, action="storefront.assistant_toggled", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"enabled": body["enabled"]})
    db.commit()
    return {"enabled": body["enabled"]}


# ---------- shop pages (about, shipping, returns...) ----------

@router.get("/storefront/pages")
def public_pages(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(ShopPage).where(ShopPage.tenant_id == tenant.id)).all()
    return {"pages": [{"key": p.key, "title": p.data.get("title", "")} for p in rows if p.key in pages_rules.KEYS]}


@router.get("/storefront/pages/{key}")
def public_page(key: str, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    row = db.get(ShopPage, (tenant.id, key)) if key in pages_rules.KEYS else None
    if row is None:
        raise HTTPException(status_code=404, detail="Page not found")
    return {"key": key, **row.data}


@router.get("/tenants/{tenant_id}/storefront/pages")
def list_pages(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> dict:
    have = {p.key: p.data for p in db.scalars(select(ShopPage).where(ShopPage.tenant_id == ctx.tenant_id)).all()}
    return {"pages": [{"key": k, "label": pages_rules.LABELS[k], "page": have.get(k)} for k in pages_rules.KEYS]}


@router.put("/tenants/{tenant_id}/storefront/pages/{key}")
def put_page(
    key: str, request: Request, body: dict = Body(...),
    ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> dict:
    clean, problems = pages_rules.validate(key, body)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": problems})
    row = db.get(ShopPage, (ctx.tenant_id, key))
    if row is None:
        db.add(ShopPage(tenant_id=ctx.tenant_id, key=key, data=clean))
    else:
        row.data = clean
    record_audit(db, request, action="storefront.page_updated", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"page": key})
    db.commit()
    return {"key": key, **clean}


@router.delete("/tenants/{tenant_id}/storefront/pages/{key}", status_code=204)
def delete_page(
    key: str, request: Request,
    ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db),
) -> None:
    row = db.get(ShopPage, (ctx.tenant_id, key)) if key in pages_rules.KEYS else None
    if row is None:
        raise HTTPException(status_code=404, detail="Page not found")
    db.delete(row)
    record_audit(db, request, action="storefront.page_removed", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"page": key})
    db.commit()


# ---------- logo ----------

LOGO_MAX_BYTES = 1024 * 1024
_LOGO_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"}


@router.get("/storefront/logo")
def public_logo(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> Response:
    row = db.get(ShopLogo, tenant.id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=row.data, media_type=row.content_type, headers={**_LOGO_HEADERS, "Cache-Control": "public, max-age=300"})


@router.get("/tenants/{tenant_id}/storefront/logo")
def staff_logo(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> Response:
    row = db.get(ShopLogo, ctx.tenant_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=row.data, media_type=row.content_type, headers={**_LOGO_HEADERS, "Cache-Control": "private, no-store"})


@router.put("/tenants/{tenant_id}/storefront/logo")
async def put_logo(request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> dict:
    """The request body is the raw image file. PNG, JPEG, WebP or GIF, at most 1 MB."""
    from app.catalog import images

    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > LOGO_MAX_BYTES:
        raise HTTPException(status_code=413, detail="The logo can be at most 1 MB.")
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > LOGO_MAX_BYTES:  # a client can lie about Content-Length
            raise HTTPException(status_code=413, detail="The logo can be at most 1 MB.")
    problem = images.upload_problem(data, 0)
    if problem:
        raise HTTPException(status_code=422, detail=problem.replace("Photos", "The logo").replace("photos", "logos"))
    ctype = images.sniff_image(data) or ""
    row = db.get(ShopLogo, ctx.tenant_id)
    if row is None:
        db.add(ShopLogo(tenant_id=ctx.tenant_id, content_type=ctype, data=data))
    else:
        row.content_type, row.data = ctype, data
    record_audit(db, request, action="storefront.logo_updated", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"has_logo": True}


@router.delete("/tenants/{tenant_id}/storefront/logo", status_code=204)
def delete_logo(request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> None:
    row = db.get(ShopLogo, ctx.tenant_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No logo")
    db.delete(row)
    record_audit(db, request, action="storefront.logo_removed", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


# ---------- homepage layout, menus, templates and image slots ----------

def _layout(db: Session, tenant_id) -> dict:
    row = db.get(StorefrontLayout, tenant_id)
    return row.data if row else {**layout_rules.DEFAULT_LAYOUT}


def _image_kinds(db: Session, tenant_id) -> list[str]:
    return [k for (k,) in db.execute(select(ShopImage.kind).where(ShopImage.tenant_id == tenant_id))]


@router.get("/storefront/layout")
def public_layout(tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> dict:
    return {**_layout(db, tenant.id), "images": _image_kinds(db, tenant.id)}


@router.get("/tenants/{tenant_id}/storefront/layout")
def get_layout(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> dict:
    return {"layout": _layout(db, ctx.tenant_id), "templates": templates.listing(), "images": _image_kinds(db, ctx.tenant_id),
            "image_slots": {k: {"label": v["label"], "max_kb": v["max_bytes"] // 1024} for k, v in layout_rules.IMAGE_KINDS.items()}}


@router.put("/tenants/{tenant_id}/storefront/layout")
def put_layout(request: Request, body: dict = Body(...), ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> dict:
    clean, problems = layout_rules.validate(body)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": problems})
    row = db.get(StorefrontLayout, ctx.tenant_id)
    if row is None:
        db.add(StorefrontLayout(tenant_id=ctx.tenant_id, data=clean))
    else:
        row.data = clean
    record_audit(db, request, action="storefront.layout_updated", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"layout": clean}


@router.post("/tenants/{tenant_id}/storefront/templates/{key}/apply")
def apply_template(key: str, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> dict:
    """Replaces the look and the homepage layout with a template's. The shop's own name, announcement and footer text are kept."""
    t = templates.TEMPLATES.get(key)
    if t is None:
        raise HTTPException(status_code=404, detail="Template not found")
    current = theme_rules.resolve(_stored(db, ctx.tenant_id))
    theme, tp = theme_rules.validate({**{k: current[k] for k in ("title", "announcement", "footer")}, **t["theme"]})
    layout, lp = layout_rules.validate(t["layout"])
    if theme is None or layout is None:  # templates are tested to be valid, so this means the rules changed under them
        raise HTTPException(status_code=500, detail="This template is not valid right now.")
    trow = db.scalar(select(StorefrontTheme).where(StorefrontTheme.tenant_id == ctx.tenant_id))
    if trow is None:
        db.add(StorefrontTheme(tenant_id=ctx.tenant_id, theme=theme))
    else:
        trow.theme = theme
    lrow = db.get(StorefrontLayout, ctx.tenant_id)
    if lrow is None:
        db.add(StorefrontLayout(tenant_id=ctx.tenant_id, data=layout))
    else:
        lrow.data = layout
    record_audit(db, request, action="storefront.template_applied", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"template": key})
    db.commit()
    return {"theme": theme, "layout": layout}


_IMG_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"}


@router.get("/storefront/images/{kind}")
def public_shop_image(kind: str, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> Response:
    row = db.get(ShopImage, (tenant.id, kind)) if kind in layout_rules.IMAGE_KINDS else None
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=row.data, media_type=row.content_type, headers={**_IMG_HEADERS, "Cache-Control": "public, max-age=300"})


@router.get("/tenants/{tenant_id}/storefront/images/{kind}")
def staff_shop_image(kind: str, ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> Response:
    row = db.get(ShopImage, (ctx.tenant_id, kind)) if kind in layout_rules.IMAGE_KINDS else None
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=row.data, media_type=row.content_type, headers={**_IMG_HEADERS, "Cache-Control": "private, no-store"})


@router.put("/tenants/{tenant_id}/storefront/images/{kind}")
async def put_shop_image(kind: str, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> dict:
    """The request body is the raw image file."""
    from app.catalog import images

    spec = layout_rules.IMAGE_KINDS.get(kind)
    if spec is None:
        raise HTTPException(status_code=404, detail="Unknown image slot")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > spec["max_bytes"]:
        raise HTTPException(status_code=413, detail=f"This image can be at most {spec['max_bytes'] // 1024} KB.")
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > spec["max_bytes"]:
            raise HTTPException(status_code=413, detail=f"This image can be at most {spec['max_bytes'] // 1024} KB.")
    ctype = images.sniff_image(data)
    problem = layout_rules.image_problem(kind, data, ctype)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    row = db.get(ShopImage, (ctx.tenant_id, kind))
    if row is None:
        db.add(ShopImage(tenant_id=ctx.tenant_id, kind=kind, content_type=ctype or "", data=data))
    else:
        row.content_type, row.data = ctype or "", data
    record_audit(db, request, action="storefront.image_updated", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"kind": kind})
    db.commit()
    return {"kind": kind}


@router.delete("/tenants/{tenant_id}/storefront/images/{kind}", status_code=204)
def delete_shop_image(kind: str, request: Request, ctx: TenantContext = Depends(require_permission("settings:write")), db: Session = Depends(get_db)) -> None:
    row = db.get(ShopImage, (ctx.tenant_id, kind)) if kind in layout_rules.IMAGE_KINDS else None
    if row is None:
        raise HTTPException(status_code=404, detail="No image")
    db.delete(row)
    record_audit(db, request, action="storefront.image_removed", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"kind": kind})
    db.commit()
