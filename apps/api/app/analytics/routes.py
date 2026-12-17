from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.analytics import forecast_rules, more_service, rules, service
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission

router = APIRouter(tags=["analytics"])


def _range(start: str | None, end: str | None) -> tuple[date, date]:
    today = rules.day_of(utcnow())
    s, e, problem = rules.parse_range(start, end, today)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    return s, e


def _csv(name: str, body: str) -> Response:
    return Response(body, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    })


@router.get("/tenants/{tenant_id}/analytics/sales")
def sales(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> dict:
    s, e = _range(start, end)
    return service.sales_report(db, ctx.tenant_id, s, e)


@router.get("/tenants/{tenant_id}/analytics/sales.csv")
def sales_csv(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> Response:
    s, e = _range(start, end)
    rep = service.sales_report(db, ctx.tenant_id, s, e)
    body = rules.csv_rows(
        ["date", "sales", "sales_kes", "refunds_kes", "net_kes"],
        [[d["date"], d["sales"], f'{d["sales_minor"] / 100:.2f}', f'{d["refunds_minor"] / 100:.2f}', f'{d["net_minor"] / 100:.2f}'] for d in rep["daily"]],
    )
    return _csv(f"sales-{s}-to-{e}.csv", body)


@router.get("/tenants/{tenant_id}/analytics/top-products")
def top_products(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    limit: int = Query(default=10, ge=1, le=50),
    ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> dict:
    s, e = _range(start, end)
    return {"from": s.isoformat(), "to": e.isoformat(), "items": service.top_products(db, ctx.tenant_id, s, e, limit)}


@router.get("/tenants/{tenant_id}/analytics/top-products.csv")
def top_products_csv(
    start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> Response:
    s, e = _range(start, end)
    items = service.top_products(db, ctx.tenant_id, s, e, 50)
    body = rules.csv_rows(["product", "units", "revenue_kes"], [[i["name"], i["units"], f'{i["revenue_minor"] / 100:.2f}'] for i in items])
    return _csv(f"top-products-{s}-to-{e}.csv", body)


@router.get("/tenants/{tenant_id}/analytics/stock-alerts")
def stock_alerts(
    threshold: int = Query(default=5, ge=0, le=100000),
    ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> dict:
    return {"threshold": threshold, "items": service.stock_alerts(db, ctx.tenant_id, threshold)}


@router.get("/tenants/{tenant_id}/analytics/forecast")
def forecast(
    days: int = Query(default=14), ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> dict:
    """Statistical forecast of sales and units for the next 7, 14 or 30 days. Not AI; refuses when history is too short."""
    if days not in forecast_rules.HORIZONS:
        raise HTTPException(status_code=422, detail="Choose 7, 14 or 30 days.")
    return service.forecast_report(db, ctx.tenant_id, days, rules.day_of(utcnow()))


# ---- More reports. Each takes ?from=&to= (Kenya dates, default last 30 days); tables also have /analytics/report-csv/{name}. ----
_REPORTS = {
    "by-category": more_service.by_category, "margins": more_service.margins, "customers": more_service.customers, "refunds": more_service.refunds,
    "reconciliation": more_service.reconcile, "tax": more_service.tax, "fulfilment": more_service.fulfilment, "turnover": more_service.turnover,
    "suppliers": more_service.suppliers, "costs": more_service.costs,
}


@router.get("/tenants/{tenant_id}/analytics/report/{name}")
def more_report(
    name: str, start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> dict:
    fn = _REPORTS.get(name)
    if fn is None:
        raise HTTPException(status_code=404, detail="No such report")
    s, e = _range(start, end)
    return fn(db, ctx.tenant_id, s, e)


def _kes(v: int | None) -> str:
    return "" if v is None else f"{v / 100:.2f}"


_CSV = {  # report -> (rows key, [(header, getter)])
    "by-category": ("items", [("category", lambda r: r["category"]), ("units", lambda r: r["units"]), ("revenue_kes", lambda r: _kes(r["revenue_minor"])), ("share_pct", lambda r: "" if r["share_pct"] is None else r["share_pct"])]),
    "margins": ("rows", [("product", lambda r: r["name"]), ("units", lambda r: r["units"]), ("revenue_kes", lambda r: _kes(r["revenue_minor"])), ("cost_kes", lambda r: _kes(r["cost_minor"])), ("profit_kes", lambda r: _kes(r["profit_minor"])), ("margin_pct", lambda r: "" if r["margin_pct"] is None else r["margin_pct"])]),
    "turnover": ("items", [("product", lambda r: r["name"]), ("units_sold", lambda r: r["units_sold"]), ("on_hand", lambda r: r["on_hand"]), ("turnover", lambda r: "" if r["turnover"] is None else r["turnover"]), ("days_of_cover", lambda r: "" if r["days_of_cover"] is None else r["days_of_cover"])]),
    "suppliers": ("items", [("supplier", lambda r: r["supplier"]), ("orders", lambda r: r["orders"]), ("spend_kes", lambda r: _kes(r["spend_minor"])), ("on_time_pct", lambda r: "" if r["on_time_pct"] is None else r["on_time_pct"]), ("fill_rate_pct", lambda r: "" if r["fill_rate_pct"] is None else r["fill_rate_pct"])]),
}


@router.get("/tenants/{tenant_id}/analytics/report-csv/{name}")
def more_report_csv(
    name: str, start: str | None = Query(default=None, alias="from", max_length=10), end: str | None = Query(default=None, alias="to", max_length=10),
    ctx: TenantContext = Depends(require_permission("reports:read")), db: Session = Depends(get_db),
) -> Response:
    spec = _CSV.get(name)
    if spec is None:
        raise HTTPException(status_code=404, detail="No such report")
    s, e = _range(start, end)
    data = _REPORTS[name](db, ctx.tenant_id, s, e)
    key, cols = spec
    body = rules.csv_rows([h for h, _ in cols], [[g(r) for _, g in cols] for r in data[key]])
    return _csv(f"{name}-{s}-to-{e}.csv", body)
