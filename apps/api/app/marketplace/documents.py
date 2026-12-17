"""Seller verification documents: the seller uploads, shop staff review. Documents are private and every staff view is audited."""
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.db import get_db, utcnow
from app.iam.deps import TenantContext, require_permission
from app.marketplace import document_rules as rules
from app.marketplace import service
from app.marketplace.models import VendorDocument
from app.marketplace.seller import _mine

router = APIRouter(tags=["marketplace-documents"])
_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox", "Cache-Control": "private, no-store"}


def _meta(d: VendorDocument) -> dict:
    return {"id": str(d.id), "kind": d.kind, "kind_label": rules.KINDS.get(d.kind, d.kind), "filename": d.filename, "status": d.status,
            "review_note": d.review_note, "created_at": d.created_at.isoformat(), "reviewed_at": d.reviewed_at.isoformat() if d.reviewed_at else None}


def _docs(db: Session, tenant_id: uuid.UUID, vendor_id: uuid.UUID) -> list[VendorDocument]:
    return list(db.scalars(select(VendorDocument).where(VendorDocument.tenant_id == tenant_id, VendorDocument.vendor_id == vendor_id).order_by(VendorDocument.created_at.desc())))


def _summary(docs: list[VendorDocument]) -> dict:
    return {**rules.verification([{"kind": d.kind, "status": d.status} for d in docs]), "documents": [_meta(d) for d in docs], "kinds": rules.KINDS}


# ---------- the seller ----------

@router.get("/tenants/{tenant_id}/seller/documents")
def my_documents(ctx: TenantContext = Depends(require_permission("seller:read")), db: Session = Depends(get_db)) -> dict:
    return _summary(_docs(db, ctx.tenant_id, _mine(ctx, db).id))


@router.post("/tenants/{tenant_id}/seller/documents", status_code=201)
async def upload_document(
    request: Request, kind: str = Query(max_length=30), filename: str = Query(default="", max_length=200),
    ctx: TenantContext = Depends(require_permission("seller:write")), db: Session = Depends(get_db),
) -> dict:
    """The request body is the raw file. PDF, PNG, JPEG, WebP or GIF, at most 3 MB."""
    v = _mine(ctx, db)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > rules.MAX_BYTES:
        raise HTTPException(status_code=413, detail="Documents can be at most 3 MB.")
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > rules.MAX_BYTES:
            raise HTTPException(status_code=413, detail="Documents can be at most 3 MB.")
    count = db.scalar(select(func.count()).select_from(VendorDocument).where(VendorDocument.tenant_id == ctx.tenant_id, VendorDocument.vendor_id == v.id)) or 0
    problem = rules.upload_problem(data, kind, count)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    ctype = rules.sniff(data) or ""
    d = VendorDocument(tenant_id=ctx.tenant_id, vendor_id=v.id, kind=kind, filename=rules.clean_filename(filename, ctype), content_type=ctype, data=data)
    db.add(d)
    db.flush()
    record_audit(db, request, action="seller.document_uploaded", entity_type="vendor_document", entity_id=d.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"kind": kind})
    out = _meta(d)
    db.commit()
    return out


@router.delete("/tenants/{tenant_id}/seller/documents/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("seller:write")), db: Session = Depends(get_db)) -> None:
    v = _mine(ctx, db)
    d = db.scalar(select(VendorDocument).where(VendorDocument.tenant_id == ctx.tenant_id, VendorDocument.vendor_id == v.id, VendorDocument.id == document_id))
    if d is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if not rules.can_delete(d.status):
        raise HTTPException(status_code=409, detail="An accepted document is part of the shop's record and cannot be deleted.")
    db.delete(d)
    record_audit(db, request, action="seller.document_deleted", entity_type="vendor_document", entity_id=document_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


# ---------- shop staff ----------

@router.get("/tenants/{tenant_id}/vendors/{vendor_id}/documents")
def staff_documents(vendor_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("vendors:read")), db: Session = Depends(get_db)) -> dict:
    service.get_vendor(db, ctx.tenant_id, vendor_id)
    return _summary(_docs(db, ctx.tenant_id, vendor_id))


@router.get("/tenants/{tenant_id}/vendors/{vendor_id}/documents/{document_id}/content")
def staff_document_content(document_id: uuid.UUID, vendor_id: uuid.UUID, request: Request, ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> Response:
    d = db.scalar(select(VendorDocument).where(VendorDocument.tenant_id == ctx.tenant_id, VendorDocument.vendor_id == vendor_id, VendorDocument.id == document_id))
    if d is None:
        raise HTTPException(status_code=404, detail="Document not found")
    record_audit(db, request, action="vendor.document_viewed", entity_type="vendor_document", entity_id=d.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return Response(content=d.data, media_type=d.content_type, headers={**_HEADERS, "Content-Disposition": f'attachment; filename="{d.filename}"'})


@router.post("/tenants/{tenant_id}/vendors/{vendor_id}/documents/{document_id}/review")
def review_document(document_id: uuid.UUID, vendor_id: uuid.UUID, request: Request, body: dict = Body(...), ctx: TenantContext = Depends(require_permission("vendors:write")), db: Session = Depends(get_db)) -> dict:
    d = db.scalar(select(VendorDocument).where(VendorDocument.tenant_id == ctx.tenant_id, VendorDocument.vendor_id == vendor_id, VendorDocument.id == document_id))
    if d is None:
        raise HTTPException(status_code=404, detail="Document not found")
    res, problem = rules.review_problem(body.get("decision"), body.get("note"))
    if res is None:
        raise HTTPException(status_code=422, detail=problem)
    if not rules.can_review(d.status):
        raise HTTPException(status_code=409, detail="This document was already reviewed.")
    d.status, d.review_note, d.reviewed_by_user_id, d.reviewed_at = res["status"], res["note"], ctx.user.id, utcnow()
    record_audit(db, request, action="vendor.document_reviewed", entity_type="vendor_document", entity_id=d.id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id, meta={"decision": res["status"], "kind": d.kind})
    out = _meta(d)
    db.commit()
    return out
