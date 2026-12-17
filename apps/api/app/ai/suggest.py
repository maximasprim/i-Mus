"""Turns a sentence into a proposed copilot action. The proposal is the same row, preview and confirmation as a hand-made one."""

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import action_rules as rules
from app.ai import actions
from app.ai import rules as ai_rules
from app.ai import service as ai_service
from app.catalog.models import Product
from app.iam.deps import TenantContext


def suggest(db: Session, request: Request, ctx: TenantContext, text: str) -> dict:
    plan = ai_service.run_structured(
        db, tenant_id=ctx.tenant_id, user_id=ctx.user.id, feature="copilot_action", system=ai_rules.SYSTEM_RULES,
        user_prompt=(
            "Turn the shop owner's request into ONE change if it is exactly one of these, otherwise answer none.\n"
            '- adjust_stock: add or remove whole units of one product: {"action":"adjust_stock","product_name":"...","delta":<positive to add, negative to remove>,"reason":"..."}\n'
            '- set_product_status: hide one product: {"action":"set_product_status","product_name":"...","status":"draft" or "archived"}\n'
            '- anything else (prices, orders, discounts, customers, publishing, several products): {"action":"none"}\n'
            "Use the product name as the owner wrote it. Do not invent products or numbers. Reply as JSON only.\n"
            + ai_rules.fence_untrusted(text, 300, tag="request")
        ),
        validate=rules.validate_suggestion,
    )
    if plan["action"] == "none":
        return {"suggested": False, "notice": "I can only propose two changes: adding or removing units of one product's stock, or hiding one product. Use the lookups for questions."}
    products = [(str(i), n) for i, n in db.execute(select(Product.id, Product.name).where(Product.tenant_id == ctx.tenant_id, Product.status != "archived").limit(2000))]
    pid, candidates = rules.match_product(plan["product_name"], products)
    if pid is None:
        return {"suggested": False, "needs_product": True, "draft": {k: v for k, v in plan.items() if k != "product_name"},
                "candidates": [{"id": i, "name": n} for i, n in candidates],
                "notice": "I could not tell which product you mean. Pick one below, or type the exact name."}
    args = {k: v for k, v in plan.items() if k not in ("action", "product_name")}
    args["product_id"] = pid
    if plan["action"] == "adjust_stock" and not args.get("reason"):
        args["reason"] = "Copilot-suggested adjustment"
    row = actions.propose(db, request, ctx, plan["action"], args)  # permission, validation, preview and expiry exactly as for a person's own proposal
    return {"suggested": True, "action": row, "notice": "This is only a proposal. Nothing changes until you confirm it."}
