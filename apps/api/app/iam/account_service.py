from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.security import hash_password
from app.iam import account
from app.iam.models import AuthToken, User
from app.notifications import service as outbox
from app.notifications import templates


def _issue(db: Session, user: User, purpose: str) -> str:
    """New one-time token; any earlier unused token for the same purpose stops working."""
    now = utcnow()
    db.execute(update(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None)).values(used_at=now))
    plain, hashed = account.new_token()
    ttl = account.RESET_TTL if purpose == "password_reset" else account.VERIFY_TTL
    db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=hashed, expires_at=now + ttl))
    return plain


def _consume(db: Session, plain: str, purpose: str, now: datetime | None = None) -> User | None:
    """Marks the token used and returns its user, or None if it is unknown, used or expired.
    The conditional UPDATE means two simultaneous uses of one link cannot both succeed."""
    now = now or utcnow()
    row = db.scalar(select(AuthToken).where(AuthToken.token_hash == account.hash_token(plain), AuthToken.purpose == purpose))
    if row is None or row.used_at is not None or account.is_expired(row.expires_at, now):
        return None
    claimed = db.execute(update(AuthToken).where(AuthToken.id == row.id, AuthToken.used_at.is_(None)).values(used_at=now))
    if claimed.rowcount != 1:
        return None
    user = db.get(User, row.user_id)
    return user if user and user.is_active else None


def _link(path: str, token: str) -> str:
    return f"{get_settings().web_base_url.rstrip('/')}/{path}?token={token}"


def send_verification(db: Session, user: User) -> None:
    if user.email_verified_at is not None:
        return
    subject, body = templates.verify_email(_link("verify-email", _issue(db, user, "email_verify")))
    outbox.queue_email(db, user.email, subject, body)


def request_password_reset(db: Session, email: str) -> None:
    """Always behaves the same whether or not the address is registered, so it cannot be used to find accounts."""
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None or not user.is_active:
        return
    subject, body = templates.password_reset(_link("reset-password", _issue(db, user, "password_reset")))
    outbox.queue_email(db, user.email, subject, body)


def reset_password(db: Session, request, plain_token: str, new_password: str) -> None:
    probe = db.scalar(select(AuthToken).where(AuthToken.token_hash == account.hash_token(plain_token), AuthToken.purpose == "password_reset"))
    if probe is not None:  # check the password before spending the one-time token, so a typo does not burn the link
        owner = db.get(User, probe.user_id)
        problem = account.password_problem(new_password, owner.email if owner else "")
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    user = _consume(db, plain_token, "password_reset")
    if user is None:
        raise HTTPException(status_code=400, detail="This link is invalid or has expired. Ask for a new one.")
    user.password_hash = hash_password(new_password)
    user.token_version += 1  # signs the account out everywhere
    record_audit(db, request, action="user.password_reset", entity_type="user", entity_id=user.id, actor_user_id=user.id)


def verify_email(db: Session, request, plain_token: str) -> None:
    user = _consume(db, plain_token, "email_verify")
    if user is None:
        raise HTTPException(status_code=400, detail="This link is invalid or has expired. Ask for a new one.")
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
    record_audit(db, request, action="user.email_verified", entity_type="user", entity_id=user.id, actor_user_id=user.id)


