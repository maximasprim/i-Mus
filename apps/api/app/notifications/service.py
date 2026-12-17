import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.notifications.models import EmailOutbox
from app.notifications.providers import EmailError, EmailProvider

log = logging.getLogger("email")
MAX_ATTEMPTS = 8


def backoff(attempts: int) -> timedelta:
    """1, 2, 4, ... minutes, capped at 6 hours."""
    return timedelta(minutes=min(2 ** max(attempts - 1, 0), 360))


def queue_email(db: Session, to: str, subject: str, body: str) -> EmailOutbox:
    row = EmailOutbox(to_email=to, subject=subject, body=body)
    db.add(row)
    return row


def deliver_due(db: Session, provider: EmailProvider, *, now: datetime | None = None, limit: int = 50) -> dict[str, int]:
    now = now or utcnow()
    rows = db.scalars(
        select(EmailOutbox).where(EmailOutbox.status == "queued", EmailOutbox.next_attempt_at <= now)
        .order_by(EmailOutbox.next_attempt_at).limit(limit).with_for_update(skip_locked=True)
    ).all()
    out = {"sent": 0, "retry": 0, "failed": 0}
    for row in rows:
        row.attempts += 1
        try:
            provider.send(row.to_email, row.subject, row.body)
        except EmailError as exc:
            row.last_error = str(exc)[:300]
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                out["failed"] += 1
            else:
                row.next_attempt_at = now + backoff(row.attempts)
                out["retry"] += 1
            continue
        row.status, row.sent_at, row.last_error = "sent", now, None
        row.body = ""  # may have held a one-time link
        out["sent"] += 1
    return out
