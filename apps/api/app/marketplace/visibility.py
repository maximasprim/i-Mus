"""One place that says whether a vendor's products may be shown or sold. A product with no vendor is the shop's own."""
from sqlalchemy import exists, select

from app.catalog.models import Product
from app.marketplace.models import Vendor


def vendor_allows_sale():
    """SQL condition: the product is the shop's own, or its vendor is approved."""
    blocked = exists(select(1).where(Vendor.tenant_id == Product.tenant_id, Vendor.id == Product.vendor_id, Vendor.status != "approved"))
    return ~blocked
