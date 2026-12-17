from typing import Literal

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.config import get_settings
from app.notifications import service as outbox
from app.notifications import templates
from app.core.db import get_db
from app.core.netinfo import client_ip
from app.core.ratelimit import limiter
from app.iam.deps import require_platform_role
from app.iam.models import User
from app.site import rules
from app.site.models import SalesInquiry, SiteContent

router = APIRouter(tags=["site"])

INQUIRY_IP_LIMIT = (3, 3600)
INQUIRY_GLOBAL_LIMIT = (200, 86400)

editor = require_platform_role("superadmin")
inbox = require_platform_role("superadmin", "support_admin")


class InquiryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    email: str = Field(max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=300)
    message: str = Field(max_length=5000)
    website: str = Field(default="", max_length=200)  # honeypot: real visitors never see or fill this


def _key(key: str) -> str:
    if key not in rules.KEYS:
        raise HTTPException(status_code=404, detail="Page not found")
    return key


@router.get("/site/content")
def all_content(response: Response, db: Session = Depends(get_db)) -> dict:
    """Edited pages only. A page that has not been edited is absent, and the website shows its built-in text."""
    response.headers["Cache-Control"] = "public, max-age=60"
    return {"pages": {r.key: r.data for r in db.scalars(select(SiteContent))}}


@router.get("/site/content/{key}")
def one_content(key: str, response: Response, db: Session = Depends(get_db)) -> dict:
    row = db.get(SiteContent, _key(key))
    response.headers["Cache-Control"] = "public, max-age=60"
    return {"key": key, "page": row.data if row else None}


@router.put("/admin/site/content/{key}")
def save_content(key: str, body: dict, request: Request, user: User = Depends(editor), db: Session = Depends(get_db)) -> dict:
    clean, errs = rules.validate_page(body)
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": errs})
    row = db.get(SiteContent, _key(key))
    if row is None:
        db.add(SiteContent(key=key, data=clean, updated_by_user_id=user.id))
    else:
        row.data, row.updated_by_user_id = clean, user.id
    record_audit(db, request, action="site.content_saved", entity_type="site_content", entity_id=None, actor_user_id=user.id, meta={"key": key})
    db.commit()
    return {"key": key, "page": clean}


@router.delete("/admin/site/content/{key}", status_code=204)
def reset_content(key: str, request: Request, user: User = Depends(editor), db: Session = Depends(get_db)) -> None:
    """Back to the built-in text."""
    row = db.get(SiteContent, _key(key))
    if row is not None:
        db.delete(row)
        record_audit(db, request, action="site.content_reset", entity_type="site_content", entity_id=None, actor_user_id=user.id, meta={"key": key})
        db.commit()


@router.post("/site/inquiries", status_code=201)
def new_inquiry(body: InquiryIn, request: Request, db: Session = Depends(get_db)) -> dict:
    ok = {"status": "received", "message": "Thank you. We will reply by email."}
    if body.website.strip():
        return ok  # a bot filled the hidden field; pretend it worked and store nothing
    for key, (limit, window) in ((f"inquiry-ip:{client_ip(request)}", INQUIRY_IP_LIMIT), ("inquiry-all", INQUIRY_GLOBAL_LIMIT)):
        if not limiter.allow(key, limit, window):
            raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")
    clean, errs = rules.validate_inquiry(body.model_dump())
    if clean is None:
        raise HTTPException(status_code=422, detail={"errors": errs})
    row = SalesInquiry(**clean)
    db.add(row)
    db.flush()
    notify = get_settings().sales_notify_email.strip()
    if notify:
        subject, text = templates.sales_inquiry(clean["name"], clean["email"], clean["message"])
        outbox.queue_email(db, notify, subject, text)
    record_audit(db, request, action="site.inquiry_received", entity_type="sales_inquiry", entity_id=row.id)
    db.commit()
    return ok


def _inquiry(i: SalesInquiry) -> dict:
    return {"id": str(i.id), "name": i.name, "email": i.email, "phone": i.phone, "company": i.company, "message": i.message,
            "status": i.status, "created_at": i.created_at.isoformat()}


@router.get("/admin/site/inquiries")
def list_inquiries(status: Literal["new", "handled"] | None = None, _: User = Depends(inbox), db: Session = Depends(get_db)) -> dict:
    stmt = select(SalesInquiry)
    if status:
        stmt = stmt.where(SalesInquiry.status == status)
    return {"inquiries": [_inquiry(i) for i in db.scalars(stmt.order_by(SalesInquiry.created_at.desc()).limit(200))]}


@router.patch("/admin/site/inquiries/{inquiry_id}")
def set_inquiry_status(inquiry_id: uuid.UUID, status: Literal["new", "handled"], request: Request, user: User = Depends(inbox), db: Session = Depends(get_db)) -> dict:
    row = db.get(SalesInquiry, inquiry_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Inquiry not found")
    row.status = status
    row.handled_by_user_id = user.id if status == "handled" else None
    record_audit(db, request, action="site.inquiry_marked", entity_type="sales_inquiry", entity_id=row.id, actor_user_id=user.id, meta={"status": status})
    out = _inquiry(row)
    db.commit()
    return out
