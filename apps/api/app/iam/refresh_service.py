"""Issuing, renewing and ending refresh tokens."""
import uuid
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.core.security import create_access_token
from app.iam import account, refresh_rules as rules
from app.iam.models import RefreshToken, User


def issue(db: Session, user: User, *, family_id: uuid.UUID | None = None, family_started: datetime | None = None, now: datetime | None = None,
          user_agent: str | None = None, ip: str | None = None) -> str:
    now = now or utcnow()
    plain, hashed = account.new_token()
    started = family_started or now
    db.add(RefreshToken(user_id=user.id, family_id=family_id or uuid.uuid4(), family_started_at=started, token_hash=hashed,
                        token_version=user.token_version, expires_at=rules.next_expiry(now, started),
                        user_agent=(user_agent or None) and user_agent[:300], ip=(ip or None) and ip[:45]))
    return plain


def _end_family(db: Session, family_id: uuid.UUID, now: datetime) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=now))


def renew(db: Session, plain: str, *, now: datetime | None = None) -> tuple[str, str]:
    """Returns (access_token, new_refresh_token) or raises 401. The old refresh token cannot be used again."""
    now = now or utcnow()
    fail = HTTPException(status_code=401, detail="Please sign in again.")
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == account.hash_token(plain)))
    if row is None:
        raise fail
    user = db.get(User, row.user_id)
    verdict = rules.judge(now=now, expires_at=row.expires_at, used_at=row.used_at, revoked_at=row.revoked_at,
                          row_version=row.token_version, user_version=user.token_version if user else -1, user_active=bool(user and user.is_active))
    if verdict == "reuse":
        _end_family(db, row.family_id, now)  # a used token came back: assume it was copied
        db.commit()
        raise fail
    if verdict == "grace":  # the same token was just used by another request; the caller should look for the new cookies and retry
        raise HTTPException(status_code=409, detail="Already renewed. Try again.")
    if verdict != "ok":
        raise fail
    claimed = db.execute(update(RefreshToken).where(RefreshToken.id == row.id, RefreshToken.used_at.is_(None)).values(used_at=now))
    if claimed.rowcount != 1:  # lost a race with another request using the same token
        raise fail
    new_plain = issue(db, user, family_id=row.family_id, family_started=row.family_started_at, now=now, user_agent=row.user_agent, ip=row.ip)
    return create_access_token(user.id, user.token_version), new_plain


def end(db: Session, plain: str, *, now: datetime | None = None) -> None:
    """Sign out: ends the whole family. Unknown tokens are ignored (signing out never fails)."""
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == account.hash_token(plain)))
    if row is not None:
        _end_family(db, row.family_id, now or utcnow())


def alive_sessions(db: Session, user_id: uuid.UUID, *, now: datetime | None = None, current_plain: str | None = None) -> list[dict]:
    """The person's signed-in devices: the newest refresh token of each family that is neither revoked nor expired."""
    now = now or utcnow()
    rows = db.scalars(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)).order_by(RefreshToken.created_at.desc()).limit(200)).all()
    newest: dict = {}
    for r in rows:
        newest.setdefault(r.family_id, r)
    current = None
    if current_plain:
        cur = db.scalar(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.token_hash == account.hash_token(current_plain)))
        current = cur.family_id if cur else None
    data = [{"family_id": r.family_id, "user_agent": r.user_agent, "ip": r.ip, "family_started_at": r.family_started_at, "created_at": r.created_at,
             "expires_at": r.expires_at, "revoked_at": r.revoked_at} for r in newest.values()]
    return rules.sessions_view(data, now=now, current_family=current)


def end_for_user(db: Session, user_id: uuid.UUID, family_id: uuid.UUID, *, now: datetime | None = None) -> bool:
    """Ends one of this person's sign-ins. False when it is not theirs or already over."""
    now = now or utcnow()
    owned = db.scalar(select(RefreshToken.id).where(RefreshToken.user_id == user_id, RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None)).limit(1))
    if owned is None:
        return False
    _end_family(db, family_id, now)
    return True


def end_others(db: Session, user_id: uuid.UUID, keep_plain: str, *, now: datetime | None = None) -> int:
    """Ends every sign-in except the one holding `keep_plain`. Returns how many ended."""
    now = now or utcnow()
    keep = db.scalar(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.token_hash == account.hash_token(keep_plain)))
    if keep is None:
        raise HTTPException(status_code=401, detail="Please sign in again.")
    families = set(db.scalars(select(RefreshToken.family_id).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > now))) - {keep.family_id}
    for f in families:
        _end_family(db, f, now)
    return len(families)
