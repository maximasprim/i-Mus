import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.netinfo import client_ip
from app.audit.service import record_audit
from app.controls import service as controls
from app.core.db import get_db
from app.core.ratelimit import limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.core.db import utcnow
from app.iam import account, account_service, mfa, phone_rules, refresh_service
from app.notifications.sms import SmsError, get_sms_provider
from app.iam.deps import get_current_user
from app.iam.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    otp: str | None = Field(default=None, max_length=32)  # authenticator code or recovery code, when MFA is on


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    platform_role: str | None = None
    email_verified: bool = False
    mfa_enabled: bool = False
    phone_verified: bool = False
    phone: str | None = None  # masked


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: str | None = None


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)


def _user_out(u: User) -> UserOut:
    return UserOut(id=str(u.id), email=u.email, full_name=u.full_name, platform_role=u.platform_role, email_verified=u.email_verified_at is not None, mfa_enabled=mfa.enabled(u), phone_verified=u.phone_verified_at is not None, phone=phone_rules.mask(u.phone))


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)) -> UserOut:
    controls.signups_problem(db)
    email = body.email.lower()
    problem = account.password_problem(body.password, email)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(email=email, password_hash=hash_password(body.password), full_name=body.full_name.strip())
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered")
    record_audit(db, request, action="user.registered", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    account_service.send_verification(db, user)
    db.commit()
    return _user_out(user)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    email = body.email.lower()
    if not limiter.allow(f"login:ip:{client_ip(request)}", 300, 600) or not limiter.allow(f"login:email:{email}", 10, 600):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Please wait a few minutes.")
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if mfa.enabled(user):
        if not body.otp:
            raise HTTPException(status_code=401, detail="mfa_required")  # the password was right; the app now asks for the code
        if not limiter.allow(f"mfa:{user.id}", 5, 300):
            raise HTTPException(status_code=429, detail="Too many attempts. Please wait a few minutes.")
        if not mfa.check(db, user, body.otp):
            raise HTTPException(status_code=401, detail="That code is not right. Check your authenticator app and try again.")
        db.commit()  # records the used time step or recovery code
    refresh = refresh_service.issue(db, user, user_agent=_device_agent(request), ip=client_ip(request))
    db.commit()
    return TokenOut(access_token=create_access_token(user.id, user.token_version), refresh_token=refresh)


def _device_agent(request: Request) -> str:
    """The browser's own text, forwarded by the web server (its own User-Agent would only say "node"). Used only as a label, never to decide anything."""
    return request.headers.get("x-client-user-agent") or request.headers.get("user-agent") or ""


@router.post("/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    """Trades a refresh token for a new access token and a new refresh token. Each refresh token works once."""
    if not limiter.allow(f"refresh:ip:{client_ip(request)}", 120, 600):
        raise HTTPException(status_code=429, detail="Too many requests. Please wait a few minutes.")
    access, new_refresh = refresh_service.renew(db, body.refresh_token)
    db.commit()
    return TokenOut(access_token=access, refresh_token=new_refresh)


class SessionsIn(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=200)


class RevokeIn(BaseModel):
    family_id: uuid.UUID


@router.post("/sessions")
def list_sessions(body: SessionsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Where this account is signed in. Send this browser's refresh token to have it marked as the current one."""
    return {"sessions": refresh_service.alive_sessions(db, user.id, current_plain=body.refresh_token)}


@router.post("/sessions/revoke")
def revoke_session(body: RevokeIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Signs one device out: its refresh token stops working at once. Its short-lived access token can still act for up to 30 minutes."""
    if not refresh_service.end_for_user(db, user.id, body.family_id):
        raise HTTPException(status_code=404, detail="That sign-in was not found.")
    record_audit(db, request, action="user.session_revoked", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    db.commit()
    return {"message": "Signed out on that device."}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(body: RefreshIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    n = refresh_service.end_others(db, user.id, body.refresh_token)
    record_audit(db, request, action="user.sessions_revoked_others", entity_type="user", entity_id=user.id, actor_user_id=user.id, meta={"count": n})
    db.commit()
    return {"message": f"Signed out on {n} other device(s).", "count": n}


@router.post("/logout", status_code=204)
def logout(body: RefreshIn, db: Session = Depends(get_db)) -> None:
    """Ends this sign-in on the server, so a copied refresh token stops working too."""
    refresh_service.end(db, body.refresh_token)
    db.commit()


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return _user_out(user)


# ---------- password reset and email verification ----------

class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(max_length=128)


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


def _client(request: Request) -> str:
    return client_ip(request)


@router.post("/forgot-password", status_code=202)
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)) -> dict:
    if not limiter.allow(f"forgot:ip:{_client(request)}", 10, 3600) or not limiter.allow(f"forgot:email:{body.email.lower()}", 3, 3600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    account_service.request_password_reset(db, body.email)
    db.commit()
    return {"message": "If that email is registered, a reset link is on its way."}


@router.post("/reset-password")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)) -> dict:
    if not limiter.allow(f"reset:ip:{_client(request)}", 20, 3600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    account_service.reset_password(db, request, body.token, body.new_password)
    db.commit()
    return {"message": "Password changed. Sign in with your new password."}


@router.post("/verify-email")
def verify_email(body: TokenIn, request: Request, db: Session = Depends(get_db)) -> dict:
    if not limiter.allow(f"verify:ip:{_client(request)}", 30, 3600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    account_service.verify_email(db, request, body.token)
    db.commit()
    return {"message": "Email confirmed."}


@router.post("/resend-verification", status_code=202)
def resend_verification(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not limiter.allow(f"resend:{user.id}", 3, 3600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    account_service.send_verification(db, user)
    db.commit()
    return {"message": "If your email is not confirmed yet, a new link is on its way."}


# ---------- phone verification ----------

class PhoneStartIn(BaseModel):
    phone: str = Field(max_length=30)


class PhoneVerifyIn(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


@router.post("/phone/start", status_code=202)
def phone_start(body: PhoneStartIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Sends a six-digit code by SMS to a Kenyan mobile number. The number is not saved as the account's number until the code is confirmed."""
    phone = phone_rules.normalize(body.phone)
    if phone is None:
        raise HTTPException(status_code=422, detail="Enter a Kenyan mobile number such as 0712345678 or +254712345678.")
    if not limiter.allow(f"phone:user:{user.id}", phone_rules.MAX_PER_DAY, 86400) or not limiter.allow(f"phone:ip:{client_ip(request)}", 30, 3600) or not limiter.allow(f"phone:to:{phone}", 3, 86400):
        raise HTTPException(status_code=429, detail="Too many codes requested. Please try again tomorrow.")
    now = utcnow()
    wait = phone_rules.can_send(now=now, last_sent_at=user.phone_code_sent_at)
    if wait:
        raise HTTPException(status_code=429, detail=f"Please wait {wait} seconds before asking for another code.")
    code = phone_rules.new_code()
    user.phone_pending, user.phone_code_hash = phone, phone_rules.hash_code(user.id, phone, code)
    user.phone_code_expires_at, user.phone_code_attempts, user.phone_code_sent_at = now + phone_rules.CODE_TTL, 0, now
    db.commit()
    try:
        get_sms_provider().send(phone, f"Your verification code is {code}. It expires in 10 minutes. Do not share it.")
    except SmsError:
        user.phone_code_hash = user.phone_pending = user.phone_code_expires_at = user.phone_code_sent_at = None  # nothing was sent, so no wait
        db.commit()
        raise HTTPException(status_code=502, detail="We could not send the text message. Check the number and try again shortly.")
    return {"message": "A code is on its way.", "phone": phone_rules.mask(phone)}


@router.post("/phone/verify")
def phone_verify(body: PhoneVerifyIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not limiter.allow(f"phone:verify:{user.id}", 20, 600):
        raise HTTPException(status_code=429, detail="Too many tries. Please wait a few minutes.")
    db.refresh(user, with_for_update=True)  # one guess at a time, so the wrong-try counter cannot be raced
    verdict = phone_rules.check(now=utcnow(), expires_at=user.phone_code_expires_at, attempts=user.phone_code_attempts, stored_hash=user.phone_code_hash,
                                user_id=user.id, phone=user.phone_pending, code=body.code)
    if verdict == "wrong":
        user.phone_code_attempts += 1
        db.commit()
        raise HTTPException(status_code=422, detail="That code is not right.")
    if verdict != "ok":
        messages = {"none": "Ask for a code first.", "expired": "That code has expired. Ask for a new one.", "locked": "Too many wrong tries. Ask for a new code."}
        raise HTTPException(status_code=422, detail=messages[verdict])
    user.phone, user.phone_verified_at = user.phone_pending, utcnow()
    user.phone_pending = user.phone_code_hash = user.phone_code_expires_at = None
    user.phone_code_attempts = 0
    record_audit(db, request, action="user.phone_verified", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    db.commit()
    return {"message": "Phone number confirmed.", "phone": phone_rules.mask(user.phone)}


# ---------- multi-factor sign-in ----------

class PasswordIn(BaseModel):
    password: str = Field(max_length=128)


class EnableIn(BaseModel):
    code: str = Field(max_length=32)


class DisableIn(BaseModel):
    password: str = Field(max_length=128)
    code: str = Field(max_length=32)


def _reauth(user: User, password: str) -> None:
    if not verify_password(password, user.password_hash):
        raise HTTPException(status_code=403, detail="Wrong password.")


@router.post("/mfa/setup")
def mfa_setup(body: PasswordIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Starts setup: returns a new secret to add to an authenticator app. Not active until /mfa/enable proves it works."""
    if not limiter.allow(f"mfa-setup:{user.id}", 10, 3600):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")
    _reauth(user, body.password)
    if mfa.enabled(user):
        raise HTTPException(status_code=409, detail="Multi-factor sign-in is already on. Turn it off first to set it up again.")
    out = mfa.begin_setup(user)
    db.commit()
    return out


@router.post("/mfa/enable")
def mfa_enable(body: EnableIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not limiter.allow(f"mfa-enable:{user.id}", 10, 600):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")
    codes = mfa.finish_setup(user, body.code)
    if codes is None:
        raise HTTPException(status_code=422, detail="That code is not right, or setup was not started. Start again and enter the current code from your app.")
    user.token_version += 1  # other signed-in sessions must sign in again, now with the second factor
    record_audit(db, request, action="auth.mfa_enabled", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    db.commit()
    return {"enabled": True, "recovery_codes": codes, "note": "Save these codes somewhere safe. Each works once, and they are not shown again. You have been signed out elsewhere."}


@router.post("/mfa/disable")
def mfa_disable(body: DisableIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not limiter.allow(f"mfa:{user.id}", 5, 300):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a few minutes.")
    _reauth(user, body.password)
    if not mfa.enabled(user):
        raise HTTPException(status_code=409, detail="Multi-factor sign-in is not on.")
    if not mfa.check(db, user, body.code):
        raise HTTPException(status_code=403, detail="That code is not right.")
    mfa.clear(user)
    user.token_version += 1
    record_audit(db, request, action="auth.mfa_disabled", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    db.commit()
    return {"enabled": False}
