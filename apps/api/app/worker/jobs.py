"""Background jobs. Each runs per tenant, setting the row-level-security scope for that tenant first, so the
worker obeys the same isolation rules as the API (and one tenant's failure cannot block the others)."""
import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import defer, sessionmaker

from app.abandoned import service as abandoned
from app.audit.service import record_audit
from app.privacy import service as privacy
from app.billing import invoicing
from app.marketplace.document_rules import retention_due
from app.marketplace.models import Vendor, VendorDocument
from app.catalog import csv_jobs
from app.core.config import get_settings
from app.core.db import set_rls_tenant, utcnow
from app.iam.models import RefreshToken
from app.orders import service as orders
from app.payments import service as payments
from app.notifications import service as email_service
from app.webhooks import service as webhooks
from app.notifications.providers import EmailProvider, get_email_provider
from app.payments.daraja import DarajaClient
from app.tenancy.models import Tenant

log = logging.getLogger("worker")


def purge_documents(db, tenant_id, days: int, now: datetime) -> int:
    """Deletes seller documents that are past the retention period (see document_rules.retention_due) and audits each."""
    rows = db.execute(select(VendorDocument, Vendor.status).options(defer(VendorDocument.data)).join(Vendor, (Vendor.tenant_id == VendorDocument.tenant_id) & (Vendor.id == VendorDocument.vendor_id))
                      .where(VendorDocument.tenant_id == tenant_id)).all()
    n = 0
    for doc, vendor_status in rows:
        if retention_due(days=days, doc_status=doc.status, vendor_status=vendor_status, reviewed_at=doc.reviewed_at, created_at=doc.created_at, now=now):
            record_audit(db, None, action="vendor_document.retention_deleted", entity_type="vendor_document", entity_id=doc.id, tenant_id=tenant_id,
                         meta={"vendor_id": str(doc.vendor_id), "kind": doc.kind, "status": doc.status, "days": days})
            db.delete(doc)
            n += 1
    return n


def run_once(
    factory: sessionmaker, daraja: DarajaClient, *, now: datetime | None = None, hold: timedelta | None = None,
    email: EmailProvider | None = None, sender=None,
) -> dict[str, int]:
    settings = get_settings()
    hold = hold or timedelta(minutes=settings.unpaid_order_hold_minutes)
    totals = {"orders_expired": 0, "payments_failed": 0, "payments_needs_review": 0, "emails_sent": 0, "invoices_reopened": 0, "invoices_review": 0, "subscriptions_changed": 0, "reminders_queued": 0, "imports_finished": 0, "webhooks_sent": 0, "webhooks_failed": 0, "documents_deleted": 0, "abandoned_reminders": 0, "pii_anonymised": 0, "refresh_tokens_purged": 0, "tenant_errors": 0}
    try:  # account emails first: they are not tied to any tenant
        with factory() as db:
            totals["emails_sent"] = email_service.deliver_due(db, email or get_email_provider(), now=now)["sent"]
            db.commit()
    except Exception:
        totals["tenant_errors"] += 1
        log.exception("email delivery failed")
    try:  # old sign-in renewals: drop rows a week after they could last be used
        with factory() as db:
            cut = (now or utcnow()) - timedelta(days=7)
            totals["refresh_tokens_purged"] = db.execute(delete(RefreshToken).where(RefreshToken.expires_at < cut)).rowcount or 0
            db.commit()
    except Exception:
        totals["tenant_errors"] += 1
        log.exception("refresh token cleanup failed")
    try:  # subscriptions and invoices belong to the platform, not to a tenant, so they run once per pass
        with factory() as db:
            if daraja.configured:
                c = invoicing.reconcile_pending(db, daraja, now=now)
                totals["invoices_reopened"], totals["invoices_review"] = c["reopened"], c["review"]
            life = invoicing.run_lifecycle(db, now=now)
            totals["subscriptions_changed"] = life["past_due"] + life["cancelled"]
            totals["reminders_queued"] = life["reminders"]
            db.commit()
    except Exception:
        totals["tenant_errors"] += 1
        log.exception("billing jobs failed")
    with factory() as db:
        tenant_ids = list(db.scalars(select(Tenant.id).where(Tenant.status != "archived")))
    for tid in tenant_ids:
        try:
            with factory() as db:  # one transaction per tenant and job: a failure rolls back only that
                set_rls_tenant(db, tid)
                if daraja.configured:
                    c = payments.reconcile_pending(db, tid, daraja, now=now)
                    totals["payments_failed"] += c["failed"]
                    totals["payments_needs_review"] += c["needs_review"]
                db.commit()
            with factory() as db:
                set_rls_tenant(db, tid)
                totals["orders_expired"] += orders.expire_unpaid_orders(db, older_than=hold, tenant_id=tid, now=now)
                db.commit()
            with factory() as db:  # before the next expiry pass; each order is reminded once, and only for shops that turned it on
                set_rls_tenant(db, tid)
                totals["abandoned_reminders"] += abandoned.queue_reminders(db, tid, now=now)
                db.commit()
            with factory() as db:  # the shop's retention rule for customer details (does nothing unless the shop set one)
                set_rls_tenant(db, tid)
                totals["pii_anonymised"] += privacy.anonymise_due(db, tid, now=now)
                db.commit()
            with factory() as db:
                set_rls_tenant(db, tid)
                totals["imports_finished"] += csv_jobs.run_queued(db, tid, now=now)
                db.commit()
            with factory() as db:
                set_rls_tenant(db, tid)
                w = webhooks.deliver_due(db, tid, sender or webhooks.http_sender, now=now)
                totals["webhooks_sent"] += w["sent"]
                totals["webhooks_failed"] += w["failed"]
                db.commit()
            if settings.vendor_document_retention_days > 0:
                with factory() as db:
                    set_rls_tenant(db, tid)
                    totals["documents_deleted"] += purge_documents(db, tid, settings.vendor_document_retention_days, now or utcnow())
                    db.commit()
        except Exception:
            totals["tenant_errors"] += 1
            log.exception("worker job failed for tenant %s", tid)
    return totals
