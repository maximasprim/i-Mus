"""Imports every model so metadata is complete (Alembic, tests, create_all)."""

from app.ai.models import AIUsage  # noqa: F401
from app.audit.models import AuditEvent  # noqa: F401
from app.billing.models import Invoice, Plan, Subscription, SubscriptionReminder  # noqa: F401
from app.catalog.models import (  # noqa: F401
    AttributeDefinition,
    Category,
    CategoryAttribute,
    ImportJob,
    Product,
    ProductImage,
    ProductAttributeValue,
)
from app.customers.models import Customer  # noqa: F401
from app.iam.models import AuthToken, Membership, RefreshToken, User  # noqa: F401
from app.inventory.models import InventoryBalance, StockMovement, Warehouse  # noqa: F401
from app.notifications.models import EmailOutbox  # noqa: F401
from app.orders.models import Order, OrderCounter, OrderEvent, OrderItem, StockReservation  # noqa: F401
from app.payments.models import LedgerEntry, PaymentAttempt, Refund  # noqa: F401
from app.promotions.models import Promotion, PromotionRedemption  # noqa: F401
from app.purchasing.models import PurchaseOrder, PurchaseOrderCounter, PurchaseOrderLine, Supplier  # noqa: F401
from app.shipping.models import ShippingZone  # noqa: F401
from app.variants.models import ProductVariant  # noqa: F401
from app.storefront.models import ShopImage, ShopLogo, ShopPage, StorefrontLayout, StorefrontSettings, StorefrontTheme  # noqa: F401
from app.support.models import SupportArticle, SupportRequest  # noqa: F401
from app.risk.models import RiskReview  # noqa: F401
from app.ai.action_models import CopilotAction  # noqa: F401
from app.marketplace.models import Dispute, OrderPart, Vendor, VendorDocument, VendorPayout  # noqa: F401
from app.shoppers.models import ShopperAccount, ShopperAddress, WishlistItem  # noqa: F401
from app.reviews.models import ProductReview  # noqa: F401
from app.shipments.models import Shipment  # noqa: F401
from app.webhooks.models import WebhookDelivery, WebhookEndpoint  # noqa: F401
from app.site.models import SalesInquiry, SiteContent  # noqa: F401
from app.tenancy.models import Tenant, TenantDomain, TenantOnboarding  # noqa: F401
from app.controls.models import FeatureFlag, PlatformSetting  # noqa: F401
from app.loyalty.models import LoyaltyEntry, LoyaltyRedemption, Referral, ReferralCode  # noqa: F401
