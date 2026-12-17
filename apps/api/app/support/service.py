"""Support assistant flow: sensitive check -> keyword retrieval of approved articles -> one guarded AI call that may
only use those articles -> grounding check -> otherwise hand over to a person. Shoppers always get a way to reach a human."""

import uuid

from fastapi import HTTPException
from functools import partial
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import rules as ai_rules
from app.ai import service as ai_service
from app.ai import support_rules as rules
from app.storefront.models import StorefrontSettings
from app.support.models import SupportArticle, SupportRequest

MAX_OPEN_REQUESTS = 500  # a flood of handoffs is refused rather than allowed to bury a real one
IP_ASK_LIMIT = 8
IP_REQUEST_LIMIT = 3
SHOP_LIMIT = 60


def is_enabled(db: Session, tenant_id: uuid.UUID) -> bool:
    row = db.scalar(select(StorefrontSettings).where(StorefrontSettings.tenant_id == tenant_id))
    return bool(row and row.support_assistant)


def set_enabled(db: Session, tenant_id: uuid.UUID, on: bool) -> None:
    row = db.scalar(select(StorefrontSettings).where(StorefrontSettings.tenant_id == tenant_id))
    if row is None:
        db.add(StorefrontSettings(tenant_id=tenant_id, support_assistant=on))
    else:
        row.support_assistant = on


def published_articles(db: Session, tenant_id: uuid.UUID) -> list[dict]:
    rows = db.scalars(select(SupportArticle).where(SupportArticle.tenant_id == tenant_id, SupportArticle.published.is_(True)).order_by(SupportArticle.title))
    return [{"id": str(a.id), "title": a.title, "body": a.body} for a in rows]


def _handover(reason: str) -> dict:
    return {"answer": None, "sources": [], "escalate": True, "reason": reason, "message": rules.ESCALATE_MESSAGE, "notice": ""}


def ask(db: Session, *, tenant_id: uuid.UUID, question: str) -> dict:
    why = rules.sensitive_reason(question)
    if why:
        return _handover(f"sensitive:{why}")  # decided by fixed rules; the AI never sees it
    found = rules.retrieve(question, published_articles(db, tenant_id))
    if not found:
        return _handover("no_approved_answer")
    sources = "\n\n".join(f"[{a['title']}]\n{a['body']}" for a in found)
    fenced = ai_rules.fence_untrusted(sources, 8000, tag="shop_data")
    try:
        out = ai_service.run_structured(
            db, tenant_id=tenant_id, user_id=None, feature="support", system=ai_rules.SYSTEM_RULES,
            user_prompt=(
                "Answer the shopper's question using ONLY the approved shop information below. If it does not contain the answer, reply "
                '{"can_answer": false}. Do not discuss orders, payments or the shopper\'s personal situation, and do not promise anything the text does not say. '
                'Keep it to 1-4 short sentences. Reply as JSON: {"answer": "...", "can_answer": true}.\n'
                + ai_rules.fence_untrusted(question, 300, tag="question") + "\n" + fenced
            ),
            validate=partial(rules.validate_answer, sources_text=fenced), rate_key=f"ai:{tenant_id}:support", rate_limit=SHOP_LIMIT,
        )
    except HTTPException:
        return _handover("ai_unavailable")  # off, over quota or failing: the shopper can still reach a person
    if out["answer"] is None:
        return _handover(out["reason"])
    return {
        "answer": out["answer"], "sources": [a["title"] for a in found], "escalate": False, "reason": None, "message": "",
        "notice": "Automated answer based on the shop's own information. For anything about your order or payment, contact the shop.",
    }


def create_request(db: Session, tenant_id: uuid.UUID, clean: dict, reason: str | None) -> SupportRequest:
    open_n = db.scalar(select(func.count()).select_from(SupportRequest).where(SupportRequest.tenant_id == tenant_id, SupportRequest.status == "open")) or 0
    if open_n >= MAX_OPEN_REQUESTS:
        raise HTTPException(status_code=429, detail="The shop has too many open requests right now. Please try again later.")
    r = SupportRequest(tenant_id=tenant_id, name=clean["name"], contact=clean["contact"], message=clean["message"], reason=(reason or None) and reason[:40])
    db.add(r)
    return r
