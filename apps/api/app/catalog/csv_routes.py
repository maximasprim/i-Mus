"""Product CSV import (preview, then save) and export."""
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analytics.rules import csv_rows
from app.audit.service import record_audit
from app.billing.service import get_entitlements
from app.catalog import csv_rules as rules
from app.catalog.models import ImportJob, Product
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission

router = APIRouter(tags=["catalog"])


class BigImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str = Field(max_length=rules.BIG_MAX_CHARS)
    skip_invalid: bool = False


def _job_out(j: ImportJob) -> dict:
    return {"id": str(j.id), "status": j.status, "total_rows": j.total_rows, "created": j.created, "skipped": j.skipped,
            "invalid_rows": j.invalid_rows, "errors": j.errors, "message": j.message,
            "created_at": j.created_at.isoformat(), "finished_at": j.finished_at.isoformat() if j.finished_at else None}


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str = Field(max_length=rules.MAX_CHARS)
    skip_invalid: bool = False  # save the good rows even when some rows have problems


def _plan(db: Session, ctx, rows: list[dict]) -> dict:
    """Checks the parsed rows against what is already in the shop and the plan. Nothing is saved."""
    existing = set(db.scalars(select(Product.slug).where(Product.tenant_id == ctx.tenant_id, Product.slug.in_([r["slug"] for r in rows] or [""]))))
    new = [r for r in rows if r["slug"] not in existing]
    skipped = [{"row": r["row"], "message": f'A product with slug "{r["slug"]}" already exists; this row would be skipped.'} for r in rows if r["slug"] in existing]
    limit = get_entitlements(db, ctx.tenant_id).limit("max_products")
    used = db.scalar(select(func.count()).select_from(Product).where(Product.tenant_id == ctx.tenant_id, Product.status != "archived")) or 0
    room = None if limit is None else max(0, limit - used)
    return {"new": new, "skipped": skipped, "room": room, "over_plan": room is not None and len(new) > room}


@router.post("/tenants/{tenant_id}/products/import/preview")
def preview(body: ImportIn, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    """Checks the file and says exactly what would happen. Saves nothing."""
    parsed = rules.parse(body.csv)
    if parsed["problem"]:
        raise HTTPException(status_code=422, detail=parsed["problem"])
    plan = _plan(db, ctx, parsed["rows"])
    return {
        "will_create": len(plan["new"]), "will_skip": len(plan["skipped"]), "invalid_rows": len({e["row"] for e in parsed["errors"]}),
        "errors": parsed["errors"], "skipped": plan["skipped"], "ignored_columns": parsed.get("ignored_columns", []),
        "plan_room": plan["room"], "over_plan": plan["over_plan"],
        "sample": [{"row": r["row"], "name": r["name"], "slug": r["slug"], "price_minor": r["price_minor"], "status": r["status"]} for r in plan["new"][:10]],
    }


@router.post("/tenants/{tenant_id}/products/import")
def run_import(body: ImportIn, request: Request, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    """Checks the file again on the server (the preview is never trusted) and creates the products. Rows with problems
    block the import unless skip_invalid is set. Products already in the shop (same slug) are skipped, never changed."""
    parsed = rules.parse(body.csv)
    if parsed["problem"]:
        raise HTTPException(status_code=422, detail=parsed["problem"])
    if parsed["errors"] and not body.skip_invalid:
        raise HTTPException(status_code=422, detail={"errors": parsed["errors"], "message": "Some rows have problems. Fix them, or import only the good rows."})
    plan = _plan(db, ctx, parsed["rows"])
    if plan["over_plan"]:
        raise HTTPException(status_code=403, detail=f"Your plan has room for {plan['room']} more product(s) and this file would add {len(plan['new'])}. Nothing was imported.")
    created, raced = 0, []
    for r in plan["new"]:
        try:
            with db.begin_nested():
                db.add(Product(tenant_id=ctx.tenant_id, name=r["name"], slug=r["slug"], sku=r["sku"], description=r["description"], price_minor=r["price_minor"], currency="KES", status=r["status"]))
                db.flush()
            created += 1
        except IntegrityError:  # someone created the same slug while we were working
            raced.append(r["row"])
    record_audit(db, request, action="product.imported", entity_type="tenant", entity_id=ctx.tenant_id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"created": created, "skipped": len(plan["skipped"]) + len(raced), "invalid": len({e["row"] for e in parsed["errors"]})})
    out = {"created": created, "skipped": len(plan["skipped"]) + len(raced), "invalid_rows": len({e["row"] for e in parsed["errors"]}), "errors": parsed["errors"]}
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/products/import/background", status_code=202)
def queue_import(body: BigImportIn, request: Request, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    """For files of up to 5,000 products. The file is checked now (so an unreadable file is refused at once), then the
    worker saves it. The plan limit and existing slugs are checked again when the worker runs."""
    parsed = rules.parse(body.csv, max_rows=rules.BIG_MAX_ROWS, max_chars=rules.BIG_MAX_CHARS)
    if parsed["problem"]:
        raise HTTPException(status_code=422, detail=parsed["problem"])
    if parsed["errors"] and not body.skip_invalid:
        raise HTTPException(status_code=422, detail={"errors": parsed["errors"][:200], "message": "Some rows have problems. Fix them, or import only the good rows."})
    waiting = db.scalar(select(func.count()).select_from(ImportJob).where(ImportJob.tenant_id == ctx.tenant_id, ImportJob.status.in_(("queued", "running")))) or 0
    if waiting >= 3:
        raise HTTPException(status_code=429, detail="Three imports are already waiting. Wait for one to finish.")
    job = ImportJob(tenant_id=ctx.tenant_id, user_id=ctx.user.id, csv=body.csv, skip_invalid=body.skip_invalid, total_rows=len(parsed["rows"]) + len({e["row"] for e in parsed["errors"]}))
    db.add(job)
    db.flush()
    record_audit(db, request, action="product.import_queued", entity_type="import_job", entity_id=job.id, tenant_id=ctx.tenant_id,
                 actor_user_id=ctx.user.id, meta={"rows": job.total_rows, "skip_invalid": body.skip_invalid})
    out = _job_out(job)
    db.commit()
    return out


@router.get("/tenants/{tenant_id}/products/import/jobs")
def list_jobs(ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(ImportJob).where(ImportJob.tenant_id == ctx.tenant_id).order_by(ImportJob.created_at.desc()).limit(20))
    return {"items": [_job_out(j) for j in rows]}


@router.get("/tenants/{tenant_id}/products/import/jobs/{job_id}")
def get_job(job_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db)) -> dict:
    j = db.scalar(select(ImportJob).where(ImportJob.tenant_id == ctx.tenant_id, ImportJob.id == job_id))
    if j is None:
        raise HTTPException(status_code=404, detail="Import not found")
    return _job_out(j)


@router.get("/tenants/{tenant_id}/products/export.csv")
def export(ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> Response:
    rows = db.scalars(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.status != "archived").order_by(Product.name).limit(5000))
    body = csv_rows(list(rules.COLUMNS), [[p.name, p.slug, p.sku or "", f"{Decimal(p.price_minor) / 100:.2f}", p.description, p.status] for p in rows])
    return Response(body, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="products.csv"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    })
