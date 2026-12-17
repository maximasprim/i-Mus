from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.iam.deps import require_platform_role
from app.iam.models import User
from app.ops import service

router = APIRouter(prefix="/admin/ops", tags=["admin"])

# Minimum necessary: the summary names shops but carries no customer data, so only the operating roles may read it.
ops_viewer = require_platform_role("superadmin", "platform_ops")


@router.get("/summary")
def ops_summary(_: User = Depends(ops_viewer), db: Session = Depends(get_db)) -> dict:
    """Onboarding bottlenecks, churn signals, unusual usage, failing integrations and AI spend. Deterministic: no AI is used to write it."""
    return service.summary(db, utcnow())
