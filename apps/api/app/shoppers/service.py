import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.security import hash_password, verify_password
from app.iam import account as tokens
from app.shoppers import rules
from app.shoppers.models import ShopperAccount
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

_DUMMY_HASH = hash_password("not-a-real-password-just-for-timing")


def issue_token(acct: ShopperAccount) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(acct.id), "tid": str(acct.tenant_id), "typ": "shopper", "ver": acct.session_version, "iat": now, "exp": now + timedelta(days=rules.SESSION_DAYS)}
    return jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")


def account_from_token(db: Session, tenant: Tenant, token: str) -> ShopperAccount | None:
    """The account a token belongs to, only when it is for THIS shop and has not been signed out."""
    try:
        p = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "iat"]})
        if p.get("typ") != "shopper" or p.get("tid") != str(tenant.id):
            return None
        acct = db.scalar(select(ShopperAccount).where(ShopperAccount.tenant_id == tenant.id, ShopperAccount.id == uuid.UUID(p["sub"])))
    except (jwt.PyJWTError, ValueError, KeyError):
        return None
    if acct is None or int(p.get("ver", -1)) != acct.session_version:
        return None
    return acct


def _bearer(authorization: str) -> str:
    scheme, _, tok = authorization.partition(" ")
    return tok.strip() if scheme.lower() == "bearer" else ""


def optional_shopper(authorization: str = Header(default="", max_length=1000), tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> ShopperAccount | None:
    tok = _bearer(authorization)
    return account_from_token(db, tenant, tok) if tok else None


def current_shopper(acct: ShopperAccount | None = Depends(optional_shopper)) -> ShopperAccount:
    if acct is None:
        raise HTTPException(status_code=401, detail="Please sign in.")
    return acct


def register(db: Session, tenant: Tenant, *, email: str, password: str, name: str, phone: str | None) -> ShopperAccount:
    e = rules.normalize_email(email)
    if e is None:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    problem = rules.password_problem(password, e)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    p = None
    if phone:
        p = rules.normalize_phone(phone)
        if p is None:
            raise HTTPException(status_code=422, detail="Enter a Kenyan mobile number such as 0712345678.")
    if db.scalar(select(ShopperAccount.id).where(ShopperAccount.tenant_id == tenant.id, ShopperAccount.email == e)) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists. Sign in instead.")
    acct = ShopperAccount(tenant_id=tenant.id, email=e, password_hash=hash_password(password), name=rules.clean(name, 120), phone=p)
    db.add(acct)
    db.flush()
    return acct


def authenticate(db: Session, tenant: Tenant, email: str, password: str) -> ShopperAccount:
    e = rules.normalize_email(email) or ""
    acct = db.scalar(select(ShopperAccount).where(ShopperAccount.tenant_id == tenant.id, ShopperAccount.email == e)) if e else None
    ok = verify_password(password, acct.password_hash if acct else _DUMMY_HASH)  # same work whether or not the email exists
    if acct is None or not ok:
        raise HTTPException(status_code=401, detail="Wrong email or password.")
    return acct


def start_reset(db: Session, tenant: Tenant, email: str) -> tuple[ShopperAccount, str] | None:
    e = rules.normalize_email(email)
    acct = db.scalar(select(ShopperAccount).where(ShopperAccount.tenant_id == tenant.id, ShopperAccount.email == e)) if e else None
    if acct is None:
        return None
    plain, digest = tokens.new_token()
    acct.reset_hash, acct.reset_expires_at = digest, utcnow() + timedelta(minutes=rules.RESET_MINUTES)
    return acct, plain


def finish_reset(db: Session, tenant: Tenant, plain: str, new_password: str) -> ShopperAccount:
    acct = db.scalar(select(ShopperAccount).where(ShopperAccount.tenant_id == tenant.id, ShopperAccount.reset_hash == tokens.hash_token(plain))) if plain else None
    if acct is None or acct.reset_expires_at is None or tokens.is_expired(acct.reset_expires_at, utcnow()):
        raise HTTPException(status_code=400, detail="This reset link is invalid or has expired. Ask for a new one.")
    problem = rules.password_problem(new_password, acct.email)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    acct.password_hash = hash_password(new_password)
    acct.reset_hash = acct.reset_expires_at = None
    acct.session_version += 1
    return acct
