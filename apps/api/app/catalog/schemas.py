import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,58}$")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _check_slug(v: str) -> str:
    v = v.strip().lower()
    if not SLUG_RE.match(v) or len(v) > 120:
        raise ValueError("slug must be lowercase letters, numbers and hyphens")
    return v


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str
    parent_id: uuid.UUID | None = None
    position: int = 0

    _slug = field_validator("slug")(_check_slug)


class CategoryOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    parent_id: uuid.UUID | None
    position: int
    is_active: bool

    model_config = {"from_attributes": True}


class AttributeIn(BaseModel):
    code: str
    label: str = Field(min_length=1, max_length=120)
    data_type: Literal["text", "number", "boolean", "date", "select"]
    options: list[str] | None = None
    unit: str | None = Field(default=None, max_length=20)
    is_required: bool = False
    is_filterable: bool = False

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        if not CODE_RE.match(v):
            raise ValueError("code must be snake_case, starting with a letter")
        return v


class AttributeOut(BaseModel):
    id: uuid.UUID
    code: str
    label: str
    data_type: str
    options: list[str] | None
    unit: str | None
    is_required: bool
    is_filterable: bool

    model_config = {"from_attributes": True}


class AttachAttributeIn(BaseModel):
    attribute_id: uuid.UUID


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str
    sku: str | None = Field(default=None, max_length=80)
    description: str = Field(default="", max_length=20000)
    price_minor: int = Field(ge=0, le=10_000_000_000)
    currency: str = Field(default="KES", min_length=3, max_length=3)
    category_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None  # marketplace shops only: list this product under an approved vendor
    seo_title: str | None = Field(default=None, max_length=300)
    seo_description: str | None = Field(default=None, max_length=1000)
    tags: list[str] = Field(default_factory=list, max_length=50)
    keywords: list[str] = Field(default_factory=list, max_length=50)
    status: Literal["draft", "published"] = "draft"
    attributes: dict[str, Any] = Field(default_factory=dict)
    barcode: str | None = Field(default=None, max_length=40)
    brand: str | None = Field(default=None, max_length=120)
    manufacturer: str | None = Field(default=None, max_length=200)
    compare_at_price_minor: int | None = Field(default=None, ge=0, le=2_000_000_000)
    cost_price_minor: int | None = Field(default=None, ge=0, le=2_000_000_000)
    weight_grams: int | None = Field(default=None, ge=0, le=1_000_000_000)
    length_mm: int | None = Field(default=None, ge=0, le=100_000_000)
    width_mm: int | None = Field(default=None, ge=0, le=100_000_000)
    height_mm: int | None = Field(default=None, ge=0, le=100_000_000)

    _slug = field_validator("slug")(_check_slug)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    sku: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=20000)
    price_minor: int | None = Field(default=None, ge=0, le=10_000_000_000)
    category_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None  # send null to move a product back to the shop's own catalogue
    seo_title: str | None = Field(default=None, max_length=300)
    seo_description: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = Field(default=None, max_length=50)
    keywords: list[str] | None = Field(default=None, max_length=50)
    status: Literal["draft", "published", "archived"] | None = None
    attributes: dict[str, Any] | None = None
    barcode: str | None = Field(default=None, max_length=40)
    brand: str | None = Field(default=None, max_length=120)
    manufacturer: str | None = Field(default=None, max_length=200)
    compare_at_price_minor: int | None = Field(default=None, ge=0, le=2_000_000_000)
    cost_price_minor: int | None = Field(default=None, ge=0, le=2_000_000_000)
    weight_grams: int | None = Field(default=None, ge=0, le=1_000_000_000)
    length_mm: int | None = Field(default=None, ge=0, le=100_000_000)
    width_mm: int | None = Field(default=None, ge=0, le=100_000_000)
    height_mm: int | None = Field(default=None, ge=0, le=100_000_000)


class ImageOut(BaseModel):
    id: uuid.UUID
    alt_text: str
    position: int


class ImagePatch(BaseModel):
    alt_text: str | None = Field(default=None, max_length=200)
    position: int | None = Field(default=None, ge=0, le=100)


class CategoryPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = None
    parent_id: uuid.UUID | None = None
    position: int | None = None
    is_active: bool | None = None

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str | None) -> str | None:
        return None if v is None else _check_slug(v)


class AttributePatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    unit: str | None = Field(default=None, max_length=20)
    options: list[str] | None = None
    is_required: bool | None = None
    is_filterable: bool | None = None


class VariantOut(BaseModel):
    id: uuid.UUID
    options: dict[str, str]
    label: str
    sku: str | None
    price_minor: int
    available: int | None  # None: stock not tracked


class ProductOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    sku: str | None
    description: str
    price_minor: int
    currency: str
    compare_at_price_minor: int | None = None  # only set when higher than price_minor
    discount_percent: int | None = None
    barcode: str | None = None
    brand: str | None = None
    manufacturer: str | None = None
    weight_grams: int | None = None
    length_mm: int | None = None
    width_mm: int | None = None
    height_mm: int | None = None
    category_id: uuid.UUID | None
    vendor_id: uuid.UUID | None = None
    vendor_name: str | None = None
    seo_title: str | None = None
    seo_description: str | None = None
    tags: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    status: str
    attributes: dict[str, Any]
    images: list[ImageOut] = Field(default_factory=list)
    variants: list[VariantOut] = Field(default_factory=list)  # active variants only
    option_matrix: dict[str, list[str]] = Field(default_factory=dict)


class ProductPage(BaseModel):
    items: list[ProductOut]
    total: int
    limit: int
    offset: int


class SearchPage(ProductPage):
    did_you_mean: str | None = None
    sort: str | None = None
