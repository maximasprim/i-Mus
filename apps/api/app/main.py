from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.admin.routes import router as admin_read_router
from app.ai.routes import router as ai_router
from app.analytics.routes import router as analytics_router
from app.billing.routes import admin_router as billing_admin_router, router as billing_router
from app.catalog.media_routes import router as media_router
from app.catalog.routes import router as catalog_router
from app.core.config import get_settings
from app.core.logs import setup_logging
from app.core.db import get_db
from app.core.middleware import RequestContextMiddleware
from app.customers.routes import router as customers_router
from app.iam.routes import router as auth_router
from app.inventory.routes import router as inventory_router
from app.orders.routes import router as orders_router
from app.shoppers.routes import router as shoppers_router
from app.reviews.routes import router as reviews_router
from app.webhooks.routes import router as webhooks_router
from app.shipments.routes import router as shipments_router
from app.payments.routes import router as payments_router
from app.shipping.routes import router as shipping_router
from app.promotions.routes import router as promotions_router
from app.purchasing.routes import router as purchasing_router
from app.catalog.csv_routes import router as csv_router
from app.marketplace.routes import router as marketplace_router
from app.abandoned.routes import router as abandoned_router
from app.loyalty.routes import router as loyalty_router
from app.privacy.routes import router as privacy_router
from app.controls.routes import router as controls_router
from app.ops.routes import router as ops_router
from app.risk.routes import router as risk_router
from app.support.routes import router as support_router
from app.site.routes import router as site_router
from app.marketplace.disputes import router as disputes_router
from app.marketplace.documents import router as documents_router
from app.marketplace.seller import router as seller_router
from app.marketplace.b2c import router as b2c_router
from app.storefront.routes import router as storefront_router
from app.tenancy.onboarding import router as onboarding_router
from app.tenancy.routes import admin_router, router as tenants_router
from app.variants.routes import router as variants_router


def _error(request: Request, status: int, detail) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"status": status, "detail": detail, "request_id": getattr(request.state, "request_id", None)}},
    )


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging()
    app = FastAPI(title="Commerce SaaS API", version="0.1.0", openapi_url="/api/v1/openapi.json", docs_url="/api/v1/docs")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Storefront-Host", "X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return _error(request, exc.status_code, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Report field + message only; never echo submitted values (may contain passwords).
        issues = [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        return _error(request, 422, issues)

    @app.get("/health", tags=["ops"])
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["ops"])
    def ready(db: Session = Depends(get_db)) -> dict:
        try:
            db.execute(text("SELECT 1"))
        except Exception:
            raise HTTPException(status_code=503, detail="Database unavailable")
        return {"status": "ready"}

    # csv_router must come before catalog_router: /products/export.csv would otherwise be read as /products/{product_id}.
    for router in (
        auth_router, tenants_router, onboarding_router, admin_router, admin_read_router, csv_router, catalog_router, media_router, billing_router,
        billing_admin_router, inventory_router, orders_router, payments_router, shipping_router, variants_router, customers_router, storefront_router, promotions_router, analytics_router, purchasing_router, ai_router, support_router, risk_router, ops_router, marketplace_router, seller_router, b2c_router, disputes_router, documents_router, site_router, shoppers_router, reviews_router, webhooks_router, shipments_router, controls_router, abandoned_router, loyalty_router, privacy_router,
    ):
        app.include_router(router, prefix="/api/v1")
    return app


app = create_app()
