"""Background product import for files too big for the instant import. The API checks and queues the file; the worker
saves the products in the same way as the instant import (existing slugs are skipped, never changed)."""
import logging
from datetime import datetime
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog import csv_rules as rules
from app.catalog.csv_routes import _plan
from app.catalog.models import ImportJob, Product
from app.core.db import utcnow

MAX_ERRORS_KEPT = 200
log = logging.getLogger("worker")


def process(db: Session, job: ImportJob, *, now: datetime | None = None) -> None:
    """Runs one queued job to the end and records the outcome on it. The file is dropped afterwards."""
    now = now or utcnow()
    job.status = "running"
    db.flush()

    def finish(status: str, message: str = "") -> None:
        job.status, job.message, job.csv, job.finished_at = status, message[:300], None, now

    parsed = rules.parse(job.csv or "", max_rows=rules.BIG_MAX_ROWS, max_chars=rules.BIG_MAX_CHARS)
    if parsed["problem"]:
        return finish("failed", parsed["problem"])
    bad_rows = len({e["row"] for e in parsed["errors"]})
    job.invalid_rows, job.errors = bad_rows, parsed["errors"][:MAX_ERRORS_KEPT]
    if parsed["errors"] and not job.skip_invalid:
        return finish("failed", "Some rows have problems and the import was not set to skip them. Nothing was imported.")
    plan = _plan(db, SimpleNamespace(tenant_id=job.tenant_id), parsed["rows"])
    if plan["over_plan"]:
        return finish("failed", f"Your plan has room for {plan['room']} more product(s) and this file would add {len(plan['new'])}. Nothing was imported.")
    created, raced = 0, 0
    for r in plan["new"]:
        try:
            with db.begin_nested():
                db.add(Product(tenant_id=job.tenant_id, name=r["name"], slug=r["slug"], sku=r["sku"], description=r["description"], price_minor=r["price_minor"], currency="KES", status=r["status"]))
                db.flush()
            created += 1
        except IntegrityError:
            raced += 1
    job.created, job.skipped = created, len(plan["skipped"]) + raced
    finish("done")


def run_queued(db: Session, tenant_id, *, now: datetime | None = None, limit: int = 3) -> int:
    """Takes up to `limit` queued jobs for this tenant (rows another worker holds are skipped). Returns how many ended."""
    jobs = list(db.scalars(select(ImportJob).where(ImportJob.tenant_id == tenant_id, ImportJob.status == "queued")
                           .order_by(ImportJob.created_at).limit(limit).with_for_update(skip_locked=True)))
    for j in jobs:
        try:
            with db.begin_nested():
                process(db, j, now=now)
        except Exception:  # one bad file must not stay queued and be retried forever, nor stop the tenant's other jobs
            log.exception("import job %s failed", j.id)
            j.status, j.message, j.csv, j.finished_at = "failed", "The import stopped because of an unexpected problem. Nothing from this file was kept.", None, now
    return len(jobs)
