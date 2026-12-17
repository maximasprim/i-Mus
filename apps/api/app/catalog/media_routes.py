import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.catalog import images as rules
from app.catalog.models import Product, ProductImage
from app.marketplace.visibility import vendor_allows_sale
from app.catalog.schemas import ImageOut, ImagePatch
from app.core.db import get_db
from app.iam.deps import TenantContext, require_permission
from app.tenancy.models import Tenant
from app.tenancy.resolver import storefront_tenant

router = APIRouter(tags=["catalog"])

# Photos are served as inert images: no sniffing, no scripts, and the type is the one we detected ourselves.
_SAFE_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"}


def _product(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    p = db.scalar(select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id))
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return p


def _image(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, image_id: uuid.UUID) -> ProductImage:
    img = db.scalar(select(ProductImage).where(ProductImage.tenant_id == tenant_id, ProductImage.product_id == product_id, ProductImage.id == image_id))
    if img is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    return img


async def _read_capped(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > rules.MAX_BYTES:
        raise HTTPException(status_code=413, detail="Photos can be at most 3 MB.")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > rules.MAX_BYTES:  # a client can lie about Content-Length, so count what actually arrives
            raise HTTPException(status_code=413, detail="Photos can be at most 3 MB.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/tenants/{tenant_id}/products/{product_id}/images", response_model=ImageOut, status_code=201)
async def upload_image(
    product_id: uuid.UUID,
    request: Request,
    alt: str = Query(default="", max_length=400),
    ctx: TenantContext = Depends(require_permission("catalog:write")),
    db: Session = Depends(get_db),
) -> ImageOut:
    """The request body is the raw image file (not multipart)."""
    _product(db, ctx.tenant_id, product_id)
    data = await _read_capped(request)
    count = db.scalar(select(func.count()).select_from(ProductImage).where(ProductImage.tenant_id == ctx.tenant_id, ProductImage.product_id == product_id)) or 0
    problem = rules.upload_problem(data, count)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    last = db.scalar(select(func.max(ProductImage.position)).where(ProductImage.tenant_id == ctx.tenant_id, ProductImage.product_id == product_id))
    img = ProductImage(
        tenant_id=ctx.tenant_id, product_id=product_id, content_type=rules.sniff_image(data) or "", data=data,
        alt_text=rules.clean_alt(alt), position=0 if last is None else last + 1,
    )
    db.add(img)
    db.flush()
    record_audit(db, request, action="product.image_added", entity_type="product", entity_id=product_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return ImageOut(id=img.id, alt_text=img.alt_text, position=img.position)


@router.get("/tenants/{tenant_id}/products/{product_id}/images/{image_id}/content")
def image_content(image_id: uuid.UUID, product_id: uuid.UUID, ctx: TenantContext = Depends(require_permission("catalog:read")), db: Session = Depends(get_db)) -> Response:
    img = _image(db, ctx.tenant_id, product_id, image_id)
    return Response(content=img.data, media_type=img.content_type, headers={**_SAFE_HEADERS, "Cache-Control": "private, max-age=60"})


@router.patch("/tenants/{tenant_id}/products/{product_id}/images/{image_id}", response_model=ImageOut)
def patch_image(
    image_id: uuid.UUID, product_id: uuid.UUID, body: ImagePatch, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> ImageOut:
    img = _image(db, ctx.tenant_id, product_id, image_id)
    if body.alt_text is not None:
        img.alt_text = rules.clean_alt(body.alt_text)
    if body.position is not None:
        img.position = body.position
    record_audit(db, request, action="product.image_updated", entity_type="product", entity_id=product_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()
    return ImageOut(id=img.id, alt_text=img.alt_text, position=img.position)


@router.delete("/tenants/{tenant_id}/products/{product_id}/images/{image_id}", status_code=204)
def delete_image(
    image_id: uuid.UUID, product_id: uuid.UUID, request: Request,
    ctx: TenantContext = Depends(require_permission("catalog:write")), db: Session = Depends(get_db),
) -> None:
    img = _image(db, ctx.tenant_id, product_id, image_id)
    db.delete(img)
    record_audit(db, request, action="product.image_removed", entity_type="product", entity_id=product_id, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id)
    db.commit()


@router.get("/storefront/media/{image_id}")
def public_image(image_id: uuid.UUID, tenant: Tenant = Depends(storefront_tenant), db: Session = Depends(get_db)) -> Response:
    """Only photos of published products, and only on the owning store's own host."""
    img = db.scalar(
        select(ProductImage).join(Product, (Product.tenant_id == ProductImage.tenant_id) & (Product.id == ProductImage.product_id))
        .where(ProductImage.tenant_id == tenant.id, ProductImage.id == image_id, Product.status == "published", vendor_allows_sale())
    )
    if img is None:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=img.data, media_type=img.content_type, headers={**_SAFE_HEADERS, "Cache-Control": "public, max-age=300"})
