from sqlalchemy import select
from sqlalchemy.orm import Session

from app.billing.models import Plan

DEFAULT_PLAN_CODE = "starter"

# Starting point only. Platform staff can change or add plans through the admin API.
DEFAULT_PLANS = [
    {
        "code": "starter", "name": "Starter", "price_monthly_minor": 0, "price_annual_minor": 0, "trial_days": 0,
        "limits": {"max_products": 25, "max_staff": 1, "ai_requests_per_month": 20}, "features": {},
    },
    {
        "code": "growth", "name": "Growth", "price_monthly_minor": 250000, "price_annual_minor": 2500000, "trial_days": 14,
        "limits": {"max_products": 1000, "max_staff": 5, "ai_requests_per_month": 300}, "features": {"custom_domain": True},
    },
    {
        "code": "scale", "name": "Scale", "price_monthly_minor": 900000, "price_annual_minor": 9000000, "trial_days": 14,
        "limits": {"max_products": None, "max_staff": 25, "ai_requests_per_month": 3000}, "features": {"custom_domain": True, "marketplace": True},
    },
]


def ensure_default_plans(db: Session) -> None:
    for spec in DEFAULT_PLANS:
        if db.scalar(select(Plan).where(Plan.code == spec["code"])) is None:
            db.add(Plan(currency="KES", **spec))
    db.commit()
