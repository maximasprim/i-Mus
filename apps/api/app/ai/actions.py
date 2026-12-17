"""Propose, confirm or cancel a change. Execution goes through the same inventory and catalogue code as the normal
screens, under the confirming person's own permissions, and is audited like any other change."""
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import action_rules as rules
from app.ai.action_models import CopilotAction
from app.audit.service import record_audit
from app.catalog.models import Product
from app.core.db import utcnow
from app.iam.deps import TenantContext
from app.iam.permissions import has_permission
from app.inventory import service as inventory
from app.inventory.models import InventoryBalance
from app.variants.models import ProductVariant
from app.variants.service import has_active_variants


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt  # SQLite returns naive datetimes


def _out(a: CopilotAction) -> dict:
    return {
        "id": str(a.id), "action": a.action, "status": a.status, "preview": a.preview, "result": a.result,
        "expires_at": _aware(a.expires_at).isoformat(), "created_at": _aware(a.created_at).isoformat(),
    }


def _product(db: Session, tenant_id: uuid.UUID, product_id: str) -> Product:
    p = db.scalar(select(Product).where(Product.tenant_id == tenant_id, Product.id == uuid.UUID(product_id)))
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return p


def _on_hand(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, variant_id: uuid.UUID | None) -> tuple[int, int]:
    on_hand, reserved = db.execute(
        select(func.coalesce(func.sum(InventoryBalance.on_hand), 0), func.coalesce(func.sum(InventoryBalance.reserved), 0)).where(
            InventoryBalance.tenant_id == tenant_id, InventoryBalance.product_id == product_id,
            InventoryBalance.variant_id == variant_id if variant_id else InventoryBalance.variant_id.is_(None),
        )
    ).one()
    return int(on_hand), int(reserved)


def _check_variant(db: Session, tenant_id: uuid.UUID, product: Product, clean: dict) -> uuid.UUID | None:
    vid = uuid.UUID(clean["variant_id"]) if clean.get("variant_id") else None
    if vid is not None:
        if db.scalar(select(ProductVariant.id).where(ProductVariant.tenant_id == tenant_id, ProductVariant.product_id == product.id, ProductVariant.id == vid)) is None:
            raise HTTPException(status_code=404, detail="Variant not found")
    elif has_active_variants(db, tenant_id, product.id):
        raise HTTPException(status_code=422, detail="This product has variants. Choose which variant to adjust.")
    return vid


def propose(db: Session, request: Request, ctx: TenantContext, action: str, args: object) -> dict:
    spec = rules.ACTIONS.get(action)
    if spec is None:
        raise HTTPException(status_code=422, detail="That action is not available.")
    if not has_permission(ctx.role_key, spec["permission"]):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    clean, problem = rules.validate_action(action, args)
    if clean is None:
        raise HTTPException(status_code=422, detail=problem)
    product = _product(db, ctx.tenant_id, clean["product_id"])

    if action == "adjust_stock":
        vid = _check_variant(db, ctx.tenant_id, product, clean)
        on_hand, reserved = _on_hand(db, ctx.tenant_id, product.id, vid)
        after = on_hand + clean["delta"]
        if after < reserved:
            raise HTTPException(status_code=422, detail=f"That would leave {after} on the shelf, below the {reserved} already reserved for open orders.")
        verb = "Add" if clean["delta"] > 0 else "Remove"
        preview = {
            "summary": f"{verb} {abs(clean['delta'])} unit(s) of {product.name}", "product": product.name,
            "before": {"on_hand": on_hand, "reserved": reserved}, "after": {"on_hand": after, "reserved": reserved},
        }
    else:
        preview = {
            "summary": f"Change {product.name} from {product.status} to {clean['status']}"
            + (" (it disappears from the shop)" if product.status == "published" else ""),
            "product": product.name, "before": {"status": product.status}, "after": {"status": clean["status"]},
        }
        if product.status == clean["status"]:
            raise HTTPException(status_code=422, detail=f"{product.name} is already {product.status}.")

    now = utcnow()
    row = CopilotAction(tenant_id=ctx.tenant_id, user_id=ctx.user.id, action=action, args=clean, preview=preview, expires_at=rules.expires_at(now))
    db.add(row)
    db.flush()
    record_audit(db, request, action="ai.action_proposed", entity_type="copilot_action", entity_id=row.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"action": action})
    out = _out(row)
    db.commit()
    return out


def _locked(db: Session, ctx: TenantContext, action_id: uuid.UUID) -> CopilotAction:
    row = db.scalar(select(CopilotAction).where(CopilotAction.tenant_id == ctx.tenant_id, CopilotAction.id == action_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return row


def confirm(db: Session, request: Request, ctx: TenantContext, action_id: uuid.UUID) -> dict:
    row = _locked(db, ctx, action_id)
    why = rules.confirm_block_reason(row.status, _aware(row.expires_at), datetime.now(timezone.utc), row.user_id, ctx.user.id)
    if why:
        raise HTTPException(status_code=409, detail=why)
    spec = rules.ACTIONS[row.action]
    if not has_permission(ctx.role_key, spec["permission"]):  # the role may have changed since it was proposed
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    clean, problem = rules.validate_action(row.action, row.args)
    if clean is None:
        raise HTTPException(status_code=422, detail=problem)
    product = _product(db, ctx.tenant_id, clean["product_id"])

    if row.action == "adjust_stock":
        vid = _check_variant(db, ctx.tenant_id, product, clean)
        try:
            bal = inventory.adjust_stock(
                db, tenant_id=ctx.tenant_id, product=product, warehouse=inventory.get_default_warehouse(db, ctx.tenant_id),
                delta=clean["delta"], reason=clean["reason"], actor_user_id=ctx.user.id, variant_id=vid,
            )
        except inventory.StockConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        result = {"on_hand": bal.on_hand, "reserved": bal.reserved}
    else:
        product.status = clean["status"]
        result = {"status": product.status}

    row.status, row.result, row.decided_at = "executed", result, utcnow()
    record_audit(db, request, action="ai.action_confirmed", entity_type="copilot_action", entity_id=row.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"action": row.action, "product_id": clean["product_id"]})
    out = _out(row)
    db.commit()
    return out


def cancel(db: Session, request: Request, ctx: TenantContext, action_id: uuid.UUID) -> dict:
    row = _locked(db, ctx, action_id)
    if row.status != "proposed":
        raise HTTPException(status_code=409, detail="This proposal is already settled.")
    if row.user_id != ctx.user.id:
        raise HTTPException(status_code=409, detail="Only the person who proposed this change can cancel it.")
    row.status, row.decided_at = "cancelled", utcnow()
    record_audit(db, request, action="ai.action_cancelled", entity_type="copilot_action", entity_id=row.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    out = _out(row)
    db.commit()
    return out


def pending(db: Session, ctx: TenantContext) -> list[dict]:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(CopilotAction).where(
        CopilotAction.tenant_id == ctx.tenant_id, CopilotAction.user_id == ctx.user.id, CopilotAction.status == "proposed",
    ).order_by(CopilotAction.created_at.desc()).limit(20))
    return [_out(r) for r in rows if _aware(r.expires_at) > now]
