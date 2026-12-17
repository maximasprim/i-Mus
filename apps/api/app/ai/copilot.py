"""Commerce Copilot. The language model never touches the database: it can only pick one tool from a fixed read-only
catalogue (arguments validated here) and then put the tool's result into words. All data comes from tenant-scoped
functions that already exist for reports."""

import json
import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import copilot_rules as rules
from app.ai import rules as ai_rules
from app.ai import service as ai_service
from app.analytics import rules as report_rules
from app.analytics import service as reports
from app.catalog.models import Product, ProductImage
from app.core.db import utcnow
from app.inventory.models import InventoryBalance
from app.orders.models import Order, OrderItem

from app.customers.rules import COUNTED_STATUSES


def kes(minor: int) -> str:
    return f"KES {minor / 100:,.2f}"


def _today():
    return report_rules.day_of(utcnow())


def run_tool(db: Session, tenant_id: uuid.UUID, tool: str, args: dict) -> dict:
    """Executes one catalogue tool. Every query is scoped by tenant_id; nothing here writes."""
    today = _today()
    if tool in ("sales_summary", "top_products"):
        start, end = rules.resolve_period(args["period"], today)  # validated before this point
        if tool == "sales_summary":
            rep = reports.sales_report(db, tenant_id, start, end)
            t, p = rep["totals"], rep["previous"]
            return {
                "period": args["period"], "from": start.isoformat(), "to": end.isoformat(), "sales": t["sales"],
                "gross": kes(t["sales_minor"]), "refunds": kes(t["refunds_minor"]), "net": kes(t["net_minor"]),
                "average_sale": kes(t["average_sale_minor"]), "previous_period_net": kes(p["net_minor"]),
                "net_change_percent": rep["growth_net_pct"],
            }
        items = reports.top_products(db, tenant_id, start, end, args["limit"])
        return {"period": args["period"], "from": start.isoformat(), "to": end.isoformat(),
                "products": [{"name": i["name"], "units": i["units"], "revenue": kes(i["revenue_minor"])} for i in items]}
    if tool == "low_stock":
        items = reports.stock_alerts(db, tenant_id, args["threshold"])
        return {"threshold": args["threshold"], "count": len(items),
                "items": [{"name": i["name"] + (f" ({i['variant_label']})" if i["variant_label"] else ""), "available": i["available"]} for i in items[:20]]}
    if tool == "demand_forecast":
        rep = reports.forecast_report(db, tenant_id, args["horizon"], today)
        return {"as_of": rep["as_of"], "next_days": args["horizon"], "sales": _fc(rep["revenue"], money=True), "units": _fc(rep["units"]),
                "products": [{"name": p["name"], "forecast": _fc(p["forecast"])} for p in rep["products"][:5]]}
    if tool == "weak_listings":
        images = dict(db.execute(
            select(ProductImage.product_id, func.count()).where(ProductImage.tenant_id == tenant_id).group_by(ProductImage.product_id)).all())
        out = []
        for p in db.scalars(select(Product).where(Product.tenant_id == tenant_id, Product.status == "published").order_by(Product.name)):
            issues = rules.listing_issues(p.description, int(images.get(p.id, 0)))
            if issues:
                out.append({"name": p.name, "problems": issues})
        return {"count": len(out), "products": out[: args["limit"]]}
    if tool == "reorder_suggestions":
        return _reorder(db, tenant_id, args["days"])
    raise HTTPException(status_code=422, detail="Unknown tool")


def _fc(f: dict, *, money: bool = False) -> dict:
    """A forecast reduced to what an answer may quote; figures are the pure rules' own, only formatted here."""
    if not f.get("ok"):
        return {"available": False, "reason": f["reason"]}
    fmt = kes if money else (lambda n: n)
    return {"available": True, "kind": f["kind"], "expected": fmt(f["expected"]), "likely_between": [fmt(f["low"]), fmt(f["high"])],
            "days_of_history": f["coverage_days"], "confidence": f["confidence"], "note": f["caveats"][0]}


def _reorder(db: Session, tenant_id: uuid.UUID, days: int) -> dict:
    now = utcnow()
    counted = sorted(COUNTED_STATUSES)
    first = db.scalar(select(func.min(Order.created_at)).where(Order.tenant_id == tenant_id, Order.status.in_(counted)))
    age = None
    if first is not None:
        f = first.replace(tzinfo=now.tzinfo) if first.tzinfo is None else first
        age = (now - f).days
    if not rules.history_is_enough(age):
        return {"enough_data": False, "message": f"Not enough sales history yet. Suggestions need at least {rules.MIN_HISTORY_DAYS} days of paid orders."}
    window = min(days, age)
    since = now - timedelta(days=window)
    sold = dict(db.execute(
        select(OrderItem.product_id, func.sum(OrderItem.quantity))
        .join(Order, (Order.tenant_id == OrderItem.tenant_id) & (Order.id == OrderItem.order_id))
        .where(OrderItem.tenant_id == tenant_id, Order.status.in_(counted), Order.created_at >= since).group_by(OrderItem.product_id)
    ).all())
    avail = dict(db.execute(
        select(InventoryBalance.product_id, func.sum(InventoryBalance.on_hand - InventoryBalance.reserved))
        .where(InventoryBalance.tenant_id == tenant_id).group_by(InventoryBalance.product_id)
    ).all())
    names = {p.id: p for p in db.scalars(select(Product).where(Product.tenant_id == tenant_id, Product.track_inventory.is_(True), Product.id.in_(list(sold) or [uuid.uuid4()])))}
    rows = []
    for pid, p in names.items():
        advice = rules.reorder_advice(int(sold[pid]), window, int(avail.get(pid, 0)))
        if advice is not None:
            rows.append({"product_id": str(pid), "name": p.name, "available": int(avail.get(pid, 0)), "units_sold_in_window": int(sold[pid]), **advice})
    rows.sort(key=lambda r: (not r["reorder_now"], r["days_of_stock_left"] if r["days_of_stock_left"] is not None else 1e9, r["name"]))
    return {
        "enough_data": True, "kind": "statistical estimate from past sales, not a guarantee",
        "window_days": window, "history_days": age, "assumed_delivery_days": rules.LEAD_DAYS, "covers_days": rules.COVER_DAYS,
        "products": rows[:20],
    }


def tools_listing() -> list[dict]:
    return [{"name": n, "about": s["about"], "args": list(s["args"])} for n, s in rules.TOOLS.items()]


# ---------- asking in plain language ----------

def ask(db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID | None, question: str) -> dict:
    plan = ai_service.run_structured(
        db, tenant_id=tenant_id, user_id=user_id, feature="copilot_plan", system=ai_rules.SYSTEM_RULES,
        user_prompt=(
            "Pick the one lookup that best answers the shop owner's question, or \"none\" if none of them can.\n"
            f"Lookups:\n{rules.tool_catalogue_text()}\n"
            'Reply as JSON: {"tool": "<lookup name or none>", "args": {<arguments you need>}}.\n'
            + ai_rules.fence_untrusted(question, 300, tag="question")
        ),
        validate=rules.validate_plan,
    )
    if plan["tool"] == "none":
        return {"tool": None, "args": {}, "data": None, "answer": None, "answer_status": "no_tool",
                "notice": "I can't look that up yet. I can answer about sales, best sellers, low stock, what to reorder and listings that need work."}
    data = run_tool(db, tenant_id, plan["tool"], plan["args"])
    facts = json.dumps(data, ensure_ascii=False)
    result = {"tool": plan["tool"], "args": plan["args"], "data": data, "answer": None, "answer_status": "unavailable", "notice": ""}
    try:
        out = ai_service.run_structured(
            db, tenant_id=tenant_id, user_id=user_id, feature="copilot", system=ai_rules.SYSTEM_RULES,
            user_prompt=(
                "Answer the shop owner's question in 2 to 5 plain sentences using ONLY the data below. Quote figures exactly as given. "
                "Do not calculate new figures. If the data is empty or says there is not enough history, say so. "
                'Reply as JSON: {"answer": "..."}.\n'
                + ai_rules.fence_untrusted(question, 300, tag="question") + "\n" + ai_rules.fence_untrusted(facts, 6000, tag="shop_data")
            ),
            validate=rules.validate_answer,
        )
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        result["notice"] = detail.get("message", "The AI summary is not available right now. The figures below are exact.")
        return result
    bad = rules.ungrounded_numbers(out["answer"], facts)
    if bad:
        result["answer_status"] = "unverified"
        result["notice"] = "The AI summary used figures that are not in your data, so it was not shown. The figures below are exact."
        return result
    result.update(answer=out["answer"], answer_status="ok", notice="Summary written by AI from the figures below. The figures are exact; the wording can be imperfect.")
    return result
