import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import actions as copilot_actions, copilot, image as image_assist, listing, marketing, marketing_rules, rules, service
from app.ai import action_rules, copilot_rules
from app.audit.service import record_audit
from app.catalog import service as catalog_service
from app.catalog.models import Product, ProductImage
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.tenancy.models import Tenant

router = APIRouter(tags=["ai"])


class ListingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: uuid.UUID | None = None  # when given, the saved product supplies any field left empty
    name: str | None = Field(default=None, max_length=200)
    notes: str = Field(default="", max_length=1000)
    category_id: uuid.UUID | None = None
    attributes: dict[str, str] = Field(default_factory=dict, max_length=20)
    tone: Literal["friendly", "professional", "playful"] = "friendly"
    language: Literal["en", "sw"] = "en"
    improve: bool = False


@router.get("/tenants/{tenant_id}/ai/usage")
def usage(ctx: TenantContext = Depends(require_permission("settings:read")), db: Session = Depends(get_db)) -> dict:
    return service.usage_summary(db, ctx.tenant_id)


@router.post("/tenants/{tenant_id}/ai/listing")
def draft_listing(
    body: ListingIn, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> dict:
    """Returns a suggested title, description, SEO text, tags and keywords. It is never saved here: the shop reviews,
    edits and then saves through the normal product screens."""
    name, current, category_id, attrs = (body.name or "").strip(), None, body.category_id, dict(body.attributes)
    if body.product_id is not None:
        p = db.scalar(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.id == body.product_id))
        if p is None:
            raise HTTPException(status_code=404, detail="Product not found")
        name = name or p.name
        current = p.description
        category_id = category_id or p.category_id
        if not attrs:
            attrs = {k: str(v) for k, v in catalog_service.load_attribute_dict(db, ctx.tenant_id, p.id).items() if v is not None}
    if not name:
        raise HTTPException(status_code=422, detail="Enter the product name first.")
    category = None
    if category_id is not None:
        cat = catalog_service.get_category(db, ctx.tenant_id, category_id)
        category = cat.name if cat else None
    system, prompt = listing.build_prompt(
        name=name, notes=body.notes, category=category, attributes=attrs, current_description=current,
        tone=body.tone, language=body.language, improve=body.improve,
    )
    out = service.run_structured(
        db, tenant_id=ctx.tenant_id, user_id=ctx.user.id, feature="listing", system=system, user_prompt=prompt, validate=rules.validate_listing,
    )
    record_audit(db, request, action="ai.listing_drafted", entity_type="product", entity_id=body.product_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return {"suggestion": out, "notice": "AI-written draft. Check every fact before you publish: it can be wrong."}


# ---------- Commerce Copilot (read-only) ----------

class CopilotAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=300)


class CopilotRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str
    args: dict = Field(default_factory=dict)


@router.get("/tenants/{tenant_id}/ai/copilot/tools")
def copilot_tools(ctx: TenantContext = Depends(require_permission("reports:read"))) -> dict:
    return {"tools": copilot.tools_listing(), "periods": list(copilot_rules.PERIODS), "can_write": False, "actions_need_confirmation": True}


@router.post("/tenants/{tenant_id}/ai/copilot/run")
def copilot_run(
    body: CopilotRun, ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> dict:
    """Runs one of the fixed lookups directly. No AI is involved, so it works when AI is off and uses no allowance."""
    plan, problem = copilot_rules.validate_plan({"tool": body.tool, "args": body.args})
    if plan is None or plan["tool"] == "none":
        raise HTTPException(status_code=422, detail=problem or "Choose one of the available lookups.")
    return {"tool": plan["tool"], "args": plan["args"], "data": copilot.run_tool(db, ctx.tenant_id, plan["tool"], plan["args"])}


@router.post("/tenants/{tenant_id}/ai/copilot/ask")
def copilot_ask(
    body: CopilotAsk, request: Request, ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> dict:
    out = copilot.ask(db, tenant_id=ctx.tenant_id, user_id=ctx.user.id, question=body.question)
    record_audit(db, request, action="ai.copilot_asked", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"tool": out["tool"]})
    db.commit()
    return out


# ---------- Copilot actions: proposed by a person, previewed, and changed only on confirmation ----------

class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["adjust_stock", "set_product_status"]
    args: dict = Field(default_factory=dict)


# Any member may see the list of proposals they made. The permission for the change itself is checked when proposing and again when confirming.
@router.get("/tenants/{tenant_id}/ai/copilot/actions")
def copilot_actions_list(ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> dict:
    return {"pending": copilot_actions.pending(db, ctx), "actions": [{"action": k, "about": v["about"], "permission": v["permission"]} for k, v in action_rules.ACTIONS.items()]}


@router.post("/tenants/{tenant_id}/ai/copilot/actions", status_code=201)
def copilot_action_propose(body: ActionIn, request: Request, ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> dict:
    """Proposes a change and returns a preview. Nothing changes until the same person confirms."""
    return copilot_actions.propose(db, request, ctx, body.action, body.args)


class SuggestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: str = Field(min_length=3, max_length=300)


@router.post("/tenants/{tenant_id}/ai/copilot/suggest-action")
def copilot_suggest_action(body: SuggestIn, request: Request, ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> dict:
    """The AI drafts a proposal from a sentence. It is previewed and must still be confirmed by the same person."""
    from app.ai import suggest

    return suggest.suggest(db, request, ctx, body.request)


@router.post("/tenants/{tenant_id}/ai/copilot/actions/{action_id}/confirm")
def copilot_action_confirm(action_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> dict:
    return copilot_actions.confirm(db, request, ctx, action_id)


@router.post("/tenants/{tenant_id}/ai/copilot/actions/{action_id}/cancel")
def copilot_action_cancel(action_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> dict:
    return copilot_actions.cancel(db, request, ctx, action_id)


# ---------- Marketing Assistant (drafts only; nothing is sent) ----------

class MarketingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["campaign_ideas", "product_promo", "social_captions", "email", "sms", "whatsapp", "cart_recovery", "promo_calendar", "bundles", "segmentation"]
    product_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    goal: str = Field(default="", max_length=300)
    offer: str = Field(default="", max_length=200)  # the only discount or special the drafts may mention
    tone: Literal["friendly", "professional", "playful"] = "friendly"
    language: Literal["en", "sw"] = "en"


@router.get("/tenants/{tenant_id}/ai/marketing/kinds")
def marketing_kinds(ctx: TenantContext = Depends(require_permission("promotions:read"))) -> dict:
    return {"kinds": [{"kind": k, "label": v["label"], "needs_products": v.get("products", 0)} for k, v in marketing_rules.KINDS.items()], "sends_anything": False}


@router.post("/tenants/{tenant_id}/ai/marketing")
def marketing_draft(
    body: MarketingIn, request: Request,
    ctx: TenantContext = Depends(require_permission("promotions:write")), db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, ctx.tenant_id)
    out = marketing.draft(
        db, tenant=tenant, user_id=ctx.user.id, kind=body.kind, product_ids=list(dict.fromkeys(body.product_ids)), goal=body.goal.strip(),
        offer=body.offer.strip(), tone=body.tone, language=body.language,
    )
    if out.get("error") == "product_not_found":
        raise HTTPException(status_code=404, detail="Product not found")
    if out.get("error") == "need_products":
        raise HTTPException(status_code=422, detail=f"Choose at least {out['needed']} product(s) for this kind of draft.")
    record_audit(db, request, action="ai.marketing_drafted", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"kind": body.kind})
    db.commit()
    return out


# ---------- Image assistance (suggestions only; nothing is saved) ----------

class ImageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ai: bool = True  # false runs only the free quality and duplicate checks
    language: Literal["en", "sw"] = "en"


@router.post("/tenants/{tenant_id}/products/{product_id}/images/{image_id}/analyse")
def analyse_image(
    product_id: uuid.UUID, image_id: uuid.UUID, body: ImageIn, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> dict:
    product = db.scalar(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.id == product_id))
    image = db.scalar(select(ProductImage).where(ProductImage.tenant_id == ctx.tenant_id, ProductImage.product_id == product_id, ProductImage.id == image_id))
    if product is None or image is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    out = image_assist.analyse(db, tenant_id=ctx.tenant_id, user_id=ctx.user.id, product=product, image=image, use_ai=body.ai, language=body.language)
    record_audit(db, request, action="ai.image_analysed", entity_type="product", entity_id=product_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"ai": out["ai_status"]})
    db.commit()
    return out
