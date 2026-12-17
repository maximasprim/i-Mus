"""Marketing Assistant: builds the prompt from the shop's own facts and returns drafts. Nothing is sent, scheduled or
published from here; a person copies a draft into their own channel after reading it."""

import uuid
from collections import Counter
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import marketing_rules as rules
from app.ai import rules as ai_rules
from app.ai import service as ai_service
from app.catalog.models import Product
from app.catalog.service import load_attribute_dict
from app.core.db import utcnow
from app.analytics import rules as report_rules
from app.customers import service as customer_service
from app.customers.models import Customer
from app.tenancy.models import Tenant

LANGUAGES = {"en": "English", "sw": "Swahili"}
CUSTOMER_CAP = 5000

INSTRUCTIONS = {
    "campaign_ideas": 'Suggest distinct marketing campaign ideas. Each draft: "title" (the idea) and "body" (what to do, in 2-4 sentences).',
    "product_promo": 'Write promotion copy for the products listed. Each draft: "title" and "body" (ready to post).',
    "social_captions": 'Write short social media captions. Each draft: "title" (a label) and "body" (the caption, up to 280 characters, hashtags allowed).',
    "email": 'Write promotional emails. Each draft: "title" (a label), "subject" and "body" (plain text, short paragraphs, a clear call to action). You may address the reader as {name}.',
    "sms": 'Write promotional SMS messages of at most 160 characters. Each draft: "title" (a label) and "body". You may address the reader as {name}.',
    "whatsapp": 'Write WhatsApp promotional messages. Each draft: "title" (a label) and "body". You may address the reader as {name}.',
    "cart_recovery": 'Write short messages to a shopper who left items in their cart without paying. Be helpful and never pushy or guilt-tripping, and do not invent urgency. Each draft: "title" and "body". You may address the reader as {name}.',
    "promo_calendar": 'Write one promotional calendar for the next 8 weeks as week-by-week suggestions (Week 1, Week 2, ...). Do not state dates for holidays or events you are not sure of; say "check the date" instead. One draft: "title" and "body".',
    "bundles": 'Suggest product bundles that make sense together, using ONLY the products listed. Each draft: "title", "body" (why it works) and "products" (exact product names from the list, at least 2).',
    "segmentation": 'For each customer segment, suggest how to approach it. Each draft: "title", "segment" (one of prospect, new, repeat, lapsed) and "body". You only know the segment sizes below, nothing about individuals.',
}


def _segment_counts(db: Session, tenant_id: uuid.UUID) -> tuple[Counter, int]:
    ids, opted = [], 0
    for c in db.scalars(select(Customer).where(Customer.tenant_id == tenant_id).limit(CUSTOMER_CAP)):
        ids.append(c.id)
        opted += 1 if c.marketing_opt_in else 0
    summ = customer_service.summaries(db, tenant_id, ids)
    return Counter(s["segment"] for s in summ.values()), opted


def build_facts(db: Session, tenant: Tenant, *, kind: str, products: list[Product], goal: str, offer: str) -> str:
    lines = [f"Shop: {tenant.name}", f"Today: {report_rules.day_of(utcnow()).isoformat()} (Kenya)"]
    if goal:
        lines.append(f"Goal: {goal}")
    lines.append(f"Offer: {offer}" if offer else "Offer: none provided")
    for p in products:
        attrs = ", ".join(f"{k}: {v}" for k, v in list(load_attribute_dict(db, tenant.id, p.id).items())[:8] if v is not None)
        lines.append(f"Product: {p.name} | price KES {p.price_minor / 100:,.2f}" + (f" | {attrs}" if attrs else "") + (f" | {p.description[:200]}" if p.description else ""))
    if kind == "segmentation":
        counts, opted = _segment_counts(db, tenant.id)
        lines.append("Segment sizes: " + ", ".join(f"{s} {counts.get(s, 0)}" for s in rules.SEGMENTS) + f". Opted in to marketing: {opted}.")
    return "\n".join(lines)


def draft(
    db: Session, *, tenant: Tenant, user_id: uuid.UUID | None, kind: str, product_ids: list[uuid.UUID], goal: str, offer: str, tone: str, language: str,
) -> dict:
    spec = rules.KINDS[kind]
    products: list[Product] = []
    if product_ids:
        found = {p.id: p for p in db.scalars(select(Product).where(Product.tenant_id == tenant.id, Product.id.in_(product_ids), Product.status != "archived"))}
        missing = [i for i in product_ids if i not in found]
        if missing:
            return {"error": "product_not_found"}
        products = [found[i] for i in product_ids]
    if len(products) < spec.get("products", 0):
        return {"error": "need_products", "needed": spec["products"]}
    facts = build_facts(db, tenant, kind=kind, products=products, goal=goal, offer=offer)
    fenced = ai_rules.fence_untrusted(facts, 4000, tag="shop_data")
    prompt = (
        f"{INSTRUCTIONS[kind]} Write up to {spec['drafts']} drafts in {LANGUAGES[language]} in a {rules.TONES[tone]} tone, using only the facts below. "
        "Never state a price, percentage, discount, delivery promise, certification or guarantee that is not in the facts. "
        'Reply as JSON: {"drafts": [...]}.\n' + fenced
    )
    out = ai_service.run_structured(
        db, tenant_id=tenant.id, user_id=user_id, feature="marketing", system=ai_rules.SYSTEM_RULES, user_prompt=prompt,
        validate=partial(rules.validate_drafts, kind=kind, facts=fenced, product_names=[p.name for p in products]),
    )
    notes = ["AI-written drafts. Nothing has been sent or published: read each one and send it yourself."]
    if kind in rules.MESSAGE_KINDS:
        notes.append("Send promotional messages only to customers who agreed to receive them, and give them a way to opt out.")
    if out["removed"]:
        notes.append(f"{out['removed']} draft(s) were removed because they made claims that are not in your facts (such as an invented price or discount).")
    return {"kind": kind, "label": spec["label"], "drafts": out["drafts"], "notes": notes}
