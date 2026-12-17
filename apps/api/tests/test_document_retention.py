"""Seller document retention in the worker. Written, not run."""
import uuid
from datetime import timedelta

from app.core.db import utcnow
from app.marketplace.models import VendorDocument
from app.worker.jobs import purge_documents
from tests.test_marketplace import approved_vendor, market


def add_doc(factory, tid, vid, status, reviewed_days_ago):
    with factory() as db:
        d = VendorDocument(tenant_id=uuid.UUID(tid), vendor_id=uuid.UUID(vid), kind="other", filename="a.pdf", content_type="application/pdf", data=b"%PDF-1", status=status,
                           reviewed_at=utcnow() - timedelta(days=reviewed_days_ago))
        db.add(d)
        db.commit()
        return d.id


def test_only_old_rejected_documents_are_deleted_and_each_is_audited(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    vid = approved_vendor(client, owner, tid)
    old_rejected = add_doc(db_session_factory, tid, vid, "rejected", 40)
    new_rejected = add_doc(db_session_factory, tid, vid, "rejected", 5)
    old_accepted = add_doc(db_session_factory, tid, vid, "accepted", 400)
    with db_session_factory() as db:
        assert purge_documents(db, uuid.UUID(tid), 30, utcnow()) == 1
        db.commit()
    with db_session_factory() as db:
        left = {d.id for d in db.query(VendorDocument).all()}
        assert left == {new_rejected, old_accepted} and old_rejected not in left
        from app.audit.models import AuditEvent
        assert db.query(AuditEvent).filter(AuditEvent.action == "vendor_document.retention_deleted").count() == 1
