"""Outgoing webhooks, tested with a fake sender (no network). Written without a database to run them on."""
import uuid

from app.core.db import utcnow
from app.webhooks import rules, service
from app.webhooks.models import WebhookDelivery, WebhookEndpoint
from tests.conftest import API, make_product, make_tenant, publish_tenant, signup
from tests.test_orders_inventory import host, store

URL = "https://hooks.example.com/in"


def hooks(tid):
    return f"{API}/tenants/{tid}/webhooks"


class Recorder:
    def __init__(self, code=200, err=None):
        self.calls, self.code, self.err = [], code, err

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        return self.code, self.err


def add(client, owner, tid, events=("order.created", "order.paid", "order.status_changed")):
    r = client.post(hooks(tid), json={"url": URL, "events": list(events)}, headers=owner)
    assert r.status_code == 201, r.text
    return r.json()


def run(factory, tid, sender, now=None):
    with factory() as db:
        out = service.deliver_due(db, uuid.UUID(str(tid)), sender, now=now)
        db.commit()
    return out


def place(client):
    r = client.post(f"{API}/storefront/checkout", headers=host("farm"), json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "Jane", "customer_phone": "0712345678", "delivery": {"method": "pickup"}})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_shows_the_secret_once(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    made = add(client, owner, tid)
    assert made["secret"].startswith("whsec_") and made["events"] == ["order.created", "order.paid", "order.status_changed"]
    listed = client.get(hooks(tid), headers=owner).json()
    assert all("secret" not in e for e in listed["endpoints"]) and listed["endpoints"][0]["secret_hint"] == "…" + made["secret"][-4:]


def test_bad_input_is_422_and_limits(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    for body in ({"url": "https://127.0.0.1/", "events": ["order.paid"]}, {"url": "https://169.254.169.254/", "events": ["order.paid"]}, {"url": URL, "events": []}, {"url": URL, "events": ["nope"]}, {"url": "ftp://x.example.com", "events": ["order.paid"]}):
        assert client.post(hooks(tid), json=body, headers=owner).status_code == 422, body
    for _ in range(rules.MAX_ENDPOINTS):
        add(client, owner, tid)
    assert client.post(hooks(tid), json={"url": URL, "events": ["order.paid"]}, headers=owner).status_code == 422


def test_only_the_owner_manages_webhooks(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    outsider = signup(client, "outsider@example.com")
    assert client.get(hooks(tid), headers=outsider).status_code in (403, 404)
    assert client.post(hooks(tid), json={"url": URL, "events": ["order.paid"]}, headers=outsider).status_code in (403, 404)


def test_placing_an_order_queues_and_sends_a_signed_event(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    made = add(client, owner, tid)
    order = place(client)
    sender = Recorder()
    assert run(db_session_factory, tid, sender) == {"sent": 1, "retry": 0, "failed": 0}
    url, headers, body = sender.calls[0]
    assert url == URL and headers["X-Webhook-Event"] == "order.created"
    assert rules.verify_header(made["secret"], headers["X-Webhook-Signature"], body, int(utcnow().timestamp()))
    import json
    payload = json.loads(body)
    assert payload["event"] == "order.created" and payload["data"]["number"] == order["order_number"] and payload["id"] == headers["X-Webhook-Id"]
    assert payload["data"]["items"][0]["quantity"] == 1
    assert run(db_session_factory, tid, sender) == {"sent": 0, "retry": 0, "failed": 0}  # nothing is sent twice


def test_only_subscribed_events_are_queued(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    add(client, owner, tid, events=("refund.recorded",))
    place(client)
    with db_session_factory() as db:
        assert db.query(WebhookDelivery).count() == 0


def test_other_shops_events_never_reach_my_endpoint(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, "farm")
    store(client, db_session_factory, "shoes")
    add(client, owner, tid)
    client.post(f"{API}/storefront/checkout", headers=host("shoes"), json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "J", "customer_phone": "0712345678", "delivery": {"method": "pickup"}})
    with db_session_factory() as db:
        assert db.query(WebhookDelivery).count() == 0


def test_failures_are_retried_with_backoff_then_give_up(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    add(client, owner, tid, events=("order.created",))
    place(client)
    down = Recorder(code=503)
    t = utcnow()
    assert run(db_session_factory, tid, down, now=t) == {"sent": 0, "retry": 1, "failed": 0}
    assert run(db_session_factory, tid, down, now=t) == {"sent": 0, "retry": 0, "failed": 0}  # not due yet
    from datetime import timedelta
    for i in range(2, rules.MAX_ATTEMPTS + 1):
        t += timedelta(hours=7)
        out = run(db_session_factory, tid, down, now=t)
    assert out["failed"] == 1
    with db_session_factory() as db:
        d = db.query(WebhookDelivery).one()
        assert d.status == "failed" and d.attempts == rules.MAX_ATTEMPTS and d.last_status_code == 503


def test_a_refusal_is_not_retried(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    add(client, owner, tid, events=("order.created",))
    place(client)
    assert run(db_session_factory, tid, Recorder(code=404)) == {"sent": 0, "retry": 0, "failed": 1}


def test_endpoint_switches_off_after_many_failures_and_can_be_turned_back_on(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    made = add(client, owner, tid, events=("order.created",))
    with db_session_factory() as db:
        for i in range(rules.DISABLE_AFTER_FAILED):
            d = WebhookDelivery(tenant_id=uuid.UUID(tid), endpoint_id=uuid.UUID(made["id"]), event="order.created", payload={"n": i}, next_attempt_at=utcnow())
            db.add(d)
        db.commit()
    run(db_session_factory, tid, Recorder(code=400), now=utcnow())
    listed = client.get(hooks(tid), headers=owner).json()["endpoints"][0]
    assert listed["is_active"] is False and "failed deliveries" in listed["disabled_reason"]
    assert client.patch(f"{hooks(tid)}/{made['id']}", json={"is_active": True}, headers=owner).json()["failed_in_a_row"] == 0


def test_test_ping_and_retry_failed(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    made = add(client, owner, tid)
    assert client.post(f"{hooks(tid)}/{made['id']}/test", headers=owner).status_code == 200
    run(db_session_factory, tid, Recorder(code=410))
    rows = client.get(f"{hooks(tid)}/{made['id']}/deliveries", headers=owner).json()
    assert rows[0]["event"] == "webhook.test" and rows[0]["status"] == "failed"
    assert client.post(f"{hooks(tid)}/deliveries/{rows[0]['id']}/retry", headers=owner).json()["status"] == "queued"
    sender = Recorder()
    assert run(db_session_factory, tid, sender)["sent"] == 1
    assert client.post(f"{hooks(tid)}/deliveries/{rows[0]['id']}/retry", headers=owner).status_code == 422  # it was sent


def test_rotate_and_delete(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    made = add(client, owner, tid)
    new = client.post(f"{hooks(tid)}/{made['id']}/rotate-secret", headers=owner).json()["secret"]
    assert new != made["secret"]
    assert client.delete(f"{hooks(tid)}/{made['id']}", headers=owner).status_code == 204
    assert client.delete(f"{hooks(tid)}/{made['id']}", headers=owner).status_code == 404
    with db_session_factory() as db:
        assert db.query(WebhookEndpoint).count() == 0


def test_the_sender_refuses_private_addresses():
    assert service.http_sender("https://127.0.0.1/x", {}, b"{}")[0] is None
    assert service.http_sender("https://10.0.0.5/x", {}, b"{}")[0] is None
    assert service.http_sender("https://169.254.169.254/latest", {}, b"{}")[1]
