"""Role → permission mapping.

Roles are code-defined for the foundation slice. Custom per-tenant roles
(stored in the database) are scheduled for the control-plane phase.
"""

ALL = "*"

TENANT_ROLES: dict[str, frozenset[str]] = {
    "owner": frozenset({ALL}),
    "store_admin": frozenset({ALL}),
    "store_manager": frozenset({"catalog:read", "catalog:write", "orders:read", "orders:write", "shipments:write", "customers:read", "customers:write", "settings:read", "vendors:read", "vendors:write"}),
    "catalog_manager": frozenset({"catalog:read", "catalog:write"}),
    "inventory_manager": frozenset({"catalog:read", "inventory:read", "inventory:write"}),
    "sales_manager": frozenset({"catalog:read", "orders:read", "orders:write", "shipments:write", "customers:read", "customers:write"}),
    "customer_support": frozenset({"catalog:read", "orders:read", "customers:read", "customers:write"}),
    "marketing_manager": frozenset({"catalog:read", "promotions:read", "promotions:write"}),
    "accountant": frozenset({"orders:read", "reports:read", "billing:read", "refunds:write"}),
    "fulfillment_staff": frozenset({"orders:read", "fulfillment:write", "shipments:write"}),
    "vendor": frozenset({"seller:read", "seller:write"}),  # marketplace seller: sees only their own products, statements and payouts (see app/marketplace/seller.py)
    "analyst": frozenset({"catalog:read", "orders:read", "reports:read"}),
}

PLATFORM_ROLES = frozenset(
    {"superadmin", "platform_ops", "billing_admin", "support_admin", "security_auditor", "platform_analyst"}
)


def has_permission(role_key: str, permission: str) -> bool:
    perms = TENANT_ROLES.get(role_key)
    if perms is None:
        return False
    return ALL in perms or permission in perms
