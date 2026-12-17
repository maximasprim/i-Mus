"""The optional "require verified sellers" shop policy. Written, not run."""
import uuid

from app.marketplace.models import VendorDocument
from tests.conftest import API, make_product
from tests.test_marketplace import approved_vendor, market


def accept(factory, tid, vid, kinds=("id_document", "business_registration")):
    with factory() as db:
        for k in kinds:
            db.add(VendorDocument(tenant_id=uuid.UUID(tid), vendor_id=uuid.UUID(vid), kind=k, filename="a.pdf", content_type="application/pdf", data=b"%PDF-1", status="accepted"))
        db.commit()


def policy(client, owner, tid, on):
    return client.put(f"{API}/tenants/{tid}/vendors/policy", json={"require_verified_sellers": on}, headers=owner)


def test_policy_is_off_by_default_and_can_be_switched(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    assert client.get(f"{API}/tenants/{tid}/vendors/policy", headers=owner).json()["require_verified_sellers"] is False
    assert policy(client, owner, tid, True).json()["require_verified_sellers"] is True
    assert client.get(f"{API}/tenants/{tid}/vendors/policy", headers=owner).json()["require_verified_sellers"] is True


def test_unverified_seller_cannot_have_products_published_when_required(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    vid = approved_vendor(client, owner, tid)
    policy(client, owner, tid, True)
    r = client.post(f"{API}/tenants/{tid}/products", json={"name": "Honey", "slug": "honey", "price_minor": 100, "vendor_id": vid, "status": "published"}, headers=owner)
    assert r.status_code == 409 and r.json()["error"]["detail"]["code"] == "seller_not_verified"
    draft = client.post(f"{API}/tenants/{tid}/products", json={"name": "Honey", "slug": "honey", "price_minor": 100, "vendor_id": vid}, headers=owner)
    assert draft.status_code == 201
    pub = client.patch(f"{API}/tenants/{tid}/products/{draft.json()['id']}", json={"status": "published"}, headers=owner)
    assert pub.status_code == 409


def test_verified_seller_can_be_published_and_the_shops_own_products_are_unaffected(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    vid = approved_vendor(client, owner, tid)
    policy(client, owner, tid, True)
    accept(db_session_factory, tid, vid)
    ok = client.post(f"{API}/tenants/{tid}/products", json={"name": "Honey", "slug": "honey", "price_minor": 100, "vendor_id": vid, "status": "published"}, headers=owner)
    assert ok.status_code == 201, ok.text
    own = client.post(f"{API}/tenants/{tid}/products", json={"name": "Eggs", "slug": "eggs", "price_minor": 100, "status": "published"}, headers=owner)
    assert own.status_code == 201


def test_one_missing_document_is_not_enough(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    vid = approved_vendor(client, owner, tid)
    policy(client, owner, tid, True)
    accept(db_session_factory, tid, vid, kinds=("id_document",))
    r = client.post(f"{API}/tenants/{tid}/products", json={"name": "Honey", "slug": "honey", "price_minor": 100, "vendor_id": vid, "status": "published"}, headers=owner)
    assert r.status_code == 409 and r.json()["error"]["detail"]["missing"] == ["business_registration"]


def test_payouts_need_verification_when_required(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    vid = approved_vendor(client, owner, tid)
    policy(client, owner, tid, True)
    r = client.post(f"{API}/tenants/{tid}/vendors/payouts", json={"vendor_id": vid, "from": "2026-01-01", "to": "2026-01-31"}, headers=owner)
    assert r.status_code == 409 and r.json()["error"]["detail"]["code"] == "seller_not_verified"


def test_policy_needs_the_marketplace_plan_and_permission(client, db_session_factory):
    owner, tid = market(client, db_session_factory, plan="starter")
    assert policy(client, owner, tid, True).status_code == 403
    assert client.put(f"{API}/tenants/{tid}/vendors/policy", json={"require_verified_sellers": True}).status_code == 401
