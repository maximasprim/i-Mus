from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, set_rls_tenant
from app.tenancy.models import Tenant, TenantDomain

RESERVED_SLUGS = frozenset({"www", "api", "admin", "app", "mail", "static", "assets", "cdn", "support", "status"})


def normalize_host(host: str) -> str:
    return host.split(":")[0].strip().strip(".").lower()


def resolve_tenant_from_host(db: Session, host: str, platform_domain: str) -> Tenant | None:
    """Maps a hostname to an *active, published* tenant.

    1. A verified custom domain.
    2. <slug>.<platform_domain> (exactly one label deep).
    Unverified domains never resolve.
    """
    host = normalize_host(host)
    if not host:
        return None

    tenant: Tenant | None = None
    domain = db.scalar(
        select(TenantDomain).where(TenantDomain.domain == host, TenantDomain.verified_at.is_not(None))
    )
    if domain is not None:
        tenant = db.get(Tenant, domain.tenant_id)
    else:
        suffix = "." + platform_domain.lower()
        if host.endswith(suffix):
            slug = host[: -len(suffix)]
            if slug and "." not in slug and slug not in RESERVED_SLUGS:
                tenant = db.scalar(select(Tenant).where(Tenant.slug == slug))

    if tenant is None or tenant.status != "active" or tenant.published_at is None:
        return None
    return tenant


def storefront_tenant(request: Request, db: Session = Depends(get_db)) -> Tenant:
    """Tenant for PUBLIC storefront endpoints only.

    The Next.js server forwards the shopper's hostname in X-Storefront-Host. That header
    selects which public storefront to show; it grants no authority and is never used for
    authenticated or back-office routes (those use verified membership).
    """
    host = request.headers.get("x-storefront-host") or request.headers.get("host", "")
    tenant = resolve_tenant_from_host(db, host, get_settings().platform_domain)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Store not found")
    # Every public storefront read runs scoped to this shop, so Postgres row security applies to it too.
    set_rls_tenant(db, tenant.id)
    return tenant
