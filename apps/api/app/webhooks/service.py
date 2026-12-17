import ipaddress
import logging
import socket
import uuid
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.webhooks import rules
from app.webhooks.models import WebhookDelivery, WebhookEndpoint

log = logging.getLogger("webhooks")
Sender = Callable[[str, dict[str, str], bytes], tuple[int | None, str | None]]


def emit(db: Session, tenant_id: uuid.UUID, event: str, build: Callable[[], dict]) -> int:
    """Queues one delivery per active endpoint that subscribed to the event. `build` is only called when someone is listening.
    Runs inside the caller's transaction, so an event exists exactly when the change that caused it was saved."""
    endpoints = [e for e in db.scalars(select(WebhookEndpoint).where(WebhookEndpoint.tenant_id == tenant_id, WebhookEndpoint.is_active.is_(True))).all() if event in (e.events or [])]
    if not endpoints:
        return 0
    data = build()
    now = utcnow()
    for e in endpoints:
        delivery = WebhookDelivery(tenant_id=tenant_id, endpoint_id=e.id, event=event, payload={}, next_attempt_at=now)
        delivery.id = uuid.uuid4()
        delivery.payload = {"id": str(delivery.id), "event": event, "created_at": now.isoformat(), "tenant_id": str(tenant_id), "data": data}
        db.add(delivery)
    return len(endpoints)


def order_data(db: Session, order) -> dict:
    from app.orders.models import OrderItem  # imported here: the orders module calls emit(), so a top-level import would loop

    items = db.scalars(select(OrderItem).where(OrderItem.tenant_id == order.tenant_id, OrderItem.order_id == order.id)).all()
    return {
        "number": order.number, "status": order.status, "currency": order.currency,
        "subtotal_minor": order.subtotal_minor, "discount_minor": order.discount_minor, "tax_minor": order.tax_minor,
        "delivery_fee_minor": order.delivery_fee_minor, "total_minor": order.total_minor,
        "customer": {"name": order.customer_name, "phone": order.customer_phone, "email": order.customer_email},
        "delivery": order.delivery,
        "items": [{"name": i.product_name, "sku": i.sku, "variant": i.variant_label, "quantity": i.quantity, "unit_price_minor": i.unit_price_minor} for i in items],
    }


def _resolve_public(host: str, port: int) -> str | None:
    """The first address the name points to, only if EVERY address it points to is public. Used so the request goes to the address we checked."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return None
    addrs = [i[4][0] for i in infos]
    if not addrs or not all(rules.ip_is_public(a) for a in addrs):
        return None
    return addrs[0]


def http_sender(url: str, headers: dict[str, str], body: bytes) -> tuple[int | None, str | None]:
    """Posts to the shop's server. Never follows redirects, never reaches private addresses, and connects to the very address it checked."""
    parts = urlsplit(url)
    host, port = parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)
    try:
        ipaddress.ip_address(host)
        ip = host if rules.ip_is_public(host) else None
    except ValueError:
        ip = _resolve_public(host, port)
    if ip is None:
        return None, "The address points to a private or unknown network."
    literal = f"[{ip}]" if ":" in ip else ip
    target = f"{parts.scheme}://{literal}:{port}{parts.path or '/'}" + (f"?{parts.query}" if parts.query else "")
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0), follow_redirects=False) as http:
            r = http.post(target, content=body, headers={**headers, "Host": parts.netloc.split("@")[-1]}, extensions={"sni_hostname": host})
        return r.status_code, None
    except httpx.TimeoutException:
        return None, "The server took too long to answer."
    except httpx.HTTPError as exc:
        return None, f"Could not connect: {type(exc).__name__}"


def send_one(delivery: WebhookDelivery, endpoint: WebhookEndpoint, sender: Sender, now: datetime) -> None:
    """One attempt. Updates the delivery and the endpoint's failure count; the caller commits."""
    body = rules.serialize(delivery.payload)
    ts = int(now.timestamp())
    headers = {
        "Content-Type": "application/json", "User-Agent": "CommerceSaaS-Webhooks/1",
        "X-Webhook-Id": str(delivery.id), "X-Webhook-Event": delivery.event, "X-Webhook-Signature": rules.signature_header(endpoint.secret, ts, body),
    }
    delivery.attempts += 1
    code, err = sender(endpoint.url, headers, body)
    delivery.last_status_code = code
    if rules.is_success(code):
        delivery.status, delivery.sent_at, delivery.last_error = "sent", now, None
        endpoint.failed_in_a_row = 0
        return
    delivery.last_error = (err or f"The server answered {code}")[:300]
    if rules.should_retry(code) and delivery.attempts < rules.MAX_ATTEMPTS:
        delivery.next_attempt_at = now + rules.backoff(delivery.attempts)
        return
    delivery.status = "failed"
    endpoint.failed_in_a_row += 1
    if endpoint.failed_in_a_row >= rules.DISABLE_AFTER_FAILED and endpoint.is_active:
        endpoint.is_active = False
        endpoint.disabled_reason = f"Switched off after {rules.DISABLE_AFTER_FAILED} failed deliveries in a row."


def deliver_due(db: Session, tenant_id: uuid.UUID, sender: Sender = http_sender, *, now: datetime | None = None, limit: int = 50) -> dict[str, int]:
    now = now or utcnow()
    rows = db.scalars(
        select(WebhookDelivery).where(WebhookDelivery.tenant_id == tenant_id, WebhookDelivery.status == "queued", WebhookDelivery.next_attempt_at <= now)
        .order_by(WebhookDelivery.next_attempt_at).limit(limit).with_for_update(skip_locked=True)
    ).all()
    out = {"sent": 0, "retry": 0, "failed": 0}
    endpoints: dict[uuid.UUID, WebhookEndpoint | None] = {}
    for d in rows:
        if d.endpoint_id not in endpoints:
            endpoints[d.endpoint_id] = db.scalar(select(WebhookEndpoint).where(WebhookEndpoint.tenant_id == tenant_id, WebhookEndpoint.id == d.endpoint_id))
        ep = endpoints[d.endpoint_id]
        if ep is None or not ep.is_active:
            d.status, d.last_error = "failed", "The endpoint was removed or switched off."
            out["failed"] += 1
            continue
        send_one(d, ep, sender, now)
        out[{"sent": "sent", "queued": "retry", "failed": "failed"}[d.status]] += 1
    return out
