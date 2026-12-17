import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, utcnow

ATTRIBUTE_TYPES = ("text", "number", "boolean", "date", "select")
PRODUCT_STATUSES = ("draft", "published", "archived")


class Category(Base, TimestampMixin):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_categories_tenant_id"),
        UniqueConstraint("tenant_id", "slug", name="uq_categories_tenant_slug"),
        # A parent must belong to the same tenant.
        ForeignKeyConstraint(
            ["tenant_id", "parent_id"], ["categories.tenant_id", "categories.id"], name="fk_categories_parent"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class AttributeDefinition(Base, TimestampMixin):
    __tablename__ = "attribute_definitions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_attr_defs_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_attr_defs_tenant_code"),
        CheckConstraint(
            "data_type in ('text','number','boolean','date','select')", name="ck_attr_defs_type"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    data_type: Mapped[str] = mapped_column(String(20))
    options: Mapped[list | None] = mapped_column(JSON, nullable=True)  # allowed values for "select"
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_required: Mapped[bool] = mapped_column(Boolean, default=False)
    is_filterable: Mapped[bool] = mapped_column(Boolean, default=False)


class CategoryAttribute(Base):
    """Attaches an attribute definition to a category (category-specific attribute group)."""

    __tablename__ = "category_attributes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "category_id"], ["categories.tenant_id", "categories.id"], name="fk_catattr_category"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "attribute_id"],
            ["attribute_definitions.tenant_id", "attribute_definitions.id"],
            name="fk_catattr_attribute",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    attribute_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)


class Product(Base, TimestampMixin):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        UniqueConstraint("tenant_id", "slug", name="uq_products_tenant_slug"),
        UniqueConstraint("tenant_id", "barcode", name="uq_products_tenant_barcode"),
        ForeignKeyConstraint(
            ["tenant_id", "category_id"], ["categories.tenant_id", "categories.id"], name="fk_products_category"
        ),
        CheckConstraint("price_minor >= 0", name="ck_products_price_nonneg"),
        CheckConstraint("status in ('draft','published','archived')", name="ck_products_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # marketplace seller; None = the shop's own product. FK added in migration 0022 (not here: 0001 builds this table from the model before vendors exist)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    sku: Mapped[str | None] = mapped_column(String(80), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    seo_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    seo_description: Mapped[str | None] = mapped_column(String(320), nullable=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    price_minor: Mapped[int] = mapped_column(Integer)  # minor units (e.g. cents); never floats
    compare_at_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the "was" price shown struck through; display only
    cost_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)  # what the shop pays; staff-only, never in a public response
    barcode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(80), nullable=True)
    manufacturer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    weight_grams: Mapped[int | None] = mapped_column(Integer, nullable=True)
    length_mm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width_mm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_mm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="KES")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    # False = unlimited (made-to-order, services). Set True by the first stock entry.
    track_inventory: Mapped[bool] = mapped_column(Boolean, default=False)


class ProductAttributeValue(Base):
    __tablename__ = "product_attribute_values"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            ondelete="CASCADE",
            name="fk_pav_product",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "attribute_id"],
            ["attribute_definitions.tenant_id", "attribute_definitions.id"],
            name="fk_pav_attribute",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    attribute_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_number: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    value_bool: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    value_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class ProductImage(Base):
    """A product photo. Stored in the database for now (3 MB cap, 8 per product): one backup, one isolation
    model, no storage credentials. Move to object storage if volume grows."""

    __tablename__ = "product_images"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_product_images_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"], ["products.tenant_id", "products.id"], ondelete="CASCADE", name="fk_product_images_product"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    content_type: Mapped[str] = mapped_column(String(30))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    alt_text: Mapped[str] = mapped_column(String(200), default="")
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ImportJob(Base):
    """A large product CSV waiting for, or done with, background import. The file is kept until the job ends, then dropped."""
    __tablename__ = "import_jobs"
    __table_args__ = (CheckConstraint("status in ('queued','running','done','failed')", name="ck_import_jobs_status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(10), default="queued")
    csv: Mapped[str | None] = mapped_column(Text)
    skip_invalid: Mapped[bool] = mapped_column(Boolean, default=False)
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    message: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
