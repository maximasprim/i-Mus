import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, set_rls_tenant
from app.core.security import decode_access_claims
from app.iam import mfa
from app.iam.account import session_is_stale
from app.iam.models import Membership, User
from app.iam.permissions import has_permission
from app.tenancy.models import Tenant

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class TenantContext:
    """A tenant the caller has been verified to belong to, with the permission they were checked for."""

    tenant: Tenant
    user: User
    role_key: str

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.tenant.id


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    claims = decode_access_claims(creds.credentials)
    user = db.get(User, claims[0]) if claims else None
    if user is None or not user.is_active or session_is_stale(claims[1], user.token_version):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def require_permission(permission: str):
    """Dependency factory for routes shaped /tenants/{tenant_id}/...

    The tenant id in the URL is never trusted by itself: the caller must hold a membership
    in that tenant whose role grants `permission`. Non-members get 404 so tenant existence
    is not disclosed.
    """

    def dependency(
        tenant_id: uuid.UUID,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> TenantContext:
        membership = db.scalar(
            select(Membership).where(Membership.tenant_id == tenant_id, Membership.user_id == user.id)
        )
        tenant = db.get(Tenant, tenant_id) if membership else None
        if membership is None or tenant is None:
            raise HTTPException(status_code=404, detail="Not found")
        if not has_permission(membership.role_key, permission):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        if tenant.status != "active":
            raise HTTPException(status_code=403, detail=f"Store is {tenant.status}")
        set_rls_tenant(db, tenant.id)
        return TenantContext(tenant=tenant, user=user, role_key=membership.role_key)

    return dependency


def require_platform_role(*roles: str):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.platform_role not in roles:
            raise HTTPException(status_code=403, detail="Platform access required")
        if get_settings().staff_mfa_required and not mfa.enabled(user):
            raise HTTPException(status_code=403, detail="Platform staff must turn on authenticator sign-in first. Open Security in your account, turn it on, then sign in again.")
        return user

    return dependency
