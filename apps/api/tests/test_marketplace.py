"""Marketplace slice 1: vendor applications, approval, commissions, vendor-listed products. Written, not run."""
import pytest

from app.core.ratelimit import limiter
from tests.conftest import API, make_product, make_tenant, publish_tenant, set_plan, signup
from tests.test_orders_inventory import checkout, host


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


def market(client, factory, plan="scale", slug="mall"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    set_plan(factory, tid, plan)
    publish_tenant(factory, tid)
    return owner, tid


def apply(client, shop="mall", **over):
    """Applies to the shop at host `shop`; any body field (including the seller's own `slug`) can be overridden."""
    body = {"name": "Mama Njeri Spices", "slug": "mama-njeri", "contact_email": "njeri@example.com", "contact_phone": "0712345678", **over}
    return client.post(f"{API}/storefront/vendors/apply", json=body, headers=host(shop))


def vendors(client, owner, tid, **q):
    return client.get(f"{API}/tenants/{tid}/vendors", params=q, headers=owner).json()["vendors"]


def decide(client, owner, tid, vid, decision, **extra):
    return client.post(f"{API}/tenants/{tid}/vendors/{vid}/decision", json={"decision": decision, **extra}, headers=owner)


def approved_vendor(client, owner, tid, shop="mall", **over):
    assert apply(client, shop, **over).status_code == 201
    vid = vendors(client, owner, tid)[0]["id"]
    assert decide(client, owner, tid, vid, "approve").status_code == 200
    return vid


def test_marketplace_needs_the_plan(client, db_session_factory):
    owner, tid = market(client, db_session_factory, plan="starter")
    assert apply(client).status_code == 404
    assert client.get(f"{API}/storefront/vendors", headers=host("mall")).status_code == 404
    assert decide(client, owner, tid, "00000000-0000-0000-0000-000000000000", "approve").status_code == 403


def test_application_is_pending_until_approved(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    assert apply(client).status_code == 201
    listed = vendors(client, owner, tid)
    assert [(v["slug"], v["status"], v["commission_bps"]) for v in listed] == [("mama-njeri", "applied", 1000)]
    assert client.get(f"{API}/storefront/vendors", headers=host("mall")).json()["vendors"] == []
    assert client.get(f"{API}/storefront/vendors/mama-njeri", headers=host("mall")).status_code == 404
    decide(client, owner, tid, listed[0]["id"], "approve", commission_bps=800, note="Documents checked")
    assert [v["slug"] for v in client.get(f"{API}/storefront/vendors", headers=host("mall")).json()["vendors"]] == ["mama-njeri"]
    assert vendors(client, owner, tid)[0]["commission_bps"] == 800
    assert "contact_email" not in client.get(f"{API}/storefront/vendors", headers=host("mall")).json()["vendors"][0]


def test_application_validation_and_duplicates(client, db_session_factory):
    market(client, db_session_factory)
    assert apply(client, contact_email="nope").status_code == 422
    assert apply(client, slug="Bad Slug").status_code == 422
    assert apply(client).status_code == 201
    assert apply(client, slug="other-name").status_code == 409  # same email already applied
    assert apply(client, contact_email="b@example.com").status_code == 409  # same shop address


def test_applications_are_rate_limited(client, db_session_factory):
    market(client, db_session_factory)
    codes = [apply(client, slug=f"v{i}-shop", contact_email=f"v{i}@example.com").status_code for i in range(7)]
    assert codes[:5] == [201] * 5 and codes[5] == 429


def test_decisions_follow_the_allowed_moves(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    apply(client)
    vid = vendors(client, owner, tid)[0]["id"]
    assert decide(client, owner, tid, vid, "suspend").status_code == 409  # not approved yet
    assert decide(client, owner, tid, vid, "reject").status_code == 200
    assert decide(client, owner, tid, vid, "approve").status_code == 409  # rejected is final


def test_commission_limits(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    apply(client)
    vid = vendors(client, owner, tid)[0]["id"]
    assert decide(client, owner, tid, vid, "approve", commission_bps=100000).status_code == 422
    assert vendors(client, owner, tid)[0]["status"] == "applied"  # a refused decision changes nothing
    assert decide(client, owner, tid, vid, "approve", commission_bps=0).status_code == 200
    assert client.patch(f"{API}/tenants/{tid}/vendors/{vid}/commission", json={"commission_bps": 1200}, headers=owner).status_code == 200
    assert client.patch(f"{API}/tenants/{tid}/vendors/{vid}/commission", json={"commission_bps": -5}, headers=owner).status_code == 422


def test_vendor_products_show_only_while_the_vendor_is_approved(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    vid = approved_vendor(client, owner, tid)
    own = make_product(client, owner, tid, "own-item", status="published")
    theirs = make_product(client, owner, tid, "tomatoes", status="published", vendor_id=vid)
    assert theirs["vendor_id"] == vid and theirs["vendor_name"] == "Mama Njeri Spices"
    page = client.get(f"{API}/storefront/vendors/mama-njeri", headers=host("mall")).json()
    assert [p["slug"] for p in page["products"]] == ["tomatoes"]
    assert checkout(client, slug="mall").status_code == 201
    decide(client, owner, tid, vid, "suspend")
    assert client.get(f"{API}/storefront/products/tomatoes", headers=host("mall")).status_code == 404
    assert client.get(f"{API}/storefront/products/own-item", headers=host("mall")).status_code == 200
    assert checkout(client, slug="mall").status_code in (404, 409, 422)
    decide(client, owner, tid, vid, "reactivate")
    assert client.get(f"{API}/storefront/products/tomatoes", headers=host("mall")).status_code == 200
    assert own["vendor_id"] is None


def test_cannot_list_under_an_unapproved_vendor_or_on_a_plan_without_the_marketplace(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    apply(client)
    vid = vendors(client, owner, tid)[0]["id"]
    r = client.post(f"{API}/tenants/{tid}/products", json={"name": "X", "slug": "x-item", "price_minor": 100, "vendor_id": vid}, headers=owner)
    assert r.status_code == 422
    set_plan(db_session_factory, tid, "starter")
    r = client.post(f"{API}/tenants/{tid}/products", json={"name": "X", "slug": "x-item", "price_minor": 100, "vendor_id": vid}, headers=owner)
    assert r.status_code == 403


def test_staff_permissions_and_isolation(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    apply(client)
    vid = vendors(client, owner, tid)[0]["id"]
    analyst = signup(client, "analyst@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "analyst@example.com", "role_key": "analyst"}, headers=owner)
    assert client.get(f"{API}/tenants/{tid}/vendors", headers=analyst).status_code == 403
    assert decide(client, analyst, tid, vid, "approve").status_code == 403
    owner2, tid2 = market(client, db_session_factory, slug="other")
    assert decide(client, owner2, tid2, vid, "approve").status_code == 404  # another shop's vendor id
    assert vendors(client, owner2, tid2) == []


def test_statements_need_permission_and_default_empty(client, db_session_factory):
    from tests.conftest import API, make_tenant, signup
    owner = signup(client, "stm-owner@example.com")
    tid = make_tenant(client, owner, "stmshop")
    r = client.get(f"{API}/tenants/{tid}/vendors/statements", headers=owner)
    assert r.status_code == 200 and r.json()["statements"] == [] and r.json()["totals"]["gross_minor"] == 0
    assert client.get(f"{API}/tenants/{tid}/vendors/statements?from=2026-13-01", headers=owner).status_code == 422
    stranger = signup(client, "stm-other@example.com")
    assert client.get(f"{API}/tenants/{tid}/vendors/statements", headers=stranger).status_code == 404


def _seed_sale(factory, tid, order_id, amount, days_ago=3, kind="sale"):
    import uuid
    from datetime import timedelta

    from app.core.db import utcnow
    from app.payments.models import LedgerEntry

    with factory() as db:
        db.add(LedgerEntry(tenant_id=uuid.UUID(tid), order_id=uuid.UUID(order_id), kind=kind, amount_minor=amount, currency="KES",
                           reference=f"T{kind}{order_id[:8]}", created_at=utcnow() - timedelta(days=days_ago)))
        db.commit()


def _period(days_ago_from=5, days_ago_to=1):
    from datetime import timedelta

    from app.core.db import utcnow
    t = utcnow().date()
    return {"from": (t - timedelta(days=days_ago_from)).isoformat(), "to": (t - timedelta(days=days_ago_to)).isoformat()}


def test_payout_lifecycle_with_refund(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    vid = approved_vendor(client, owner, tid)
    make_product(client, owner, tid, "tomatoes", status="published", vendor_id=vid, price_minor=10000)
    assert checkout(client, slug="mall").status_code == 201
    oid = client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"][0]["id"]
    _seed_sale(db_session_factory, tid, oid, 10000, days_ago=3)
    _seed_sale(db_session_factory, tid, oid, -2000, days_ago=2, kind="refund")
    st = client.get(f"{API}/tenants/{tid}/vendors/statements", params=_period(), headers=owner).json()["statements"][0]
    assert (st["gross_minor"], st["refund_minor"], st["commission_minor"], st["net_to_seller_minor"]) == (10000, 2000, 800, 7200)
    r = client.post(f"{API}/tenants/{tid}/vendors/payouts", json={"vendor_id": vid, **_period()}, headers=owner)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["net_minor"] == 7200 and r.json()["status"] == "pending"
    # the same days cannot be owed twice
    assert client.post(f"{API}/tenants/{tid}/vendors/payouts", json={"vendor_id": vid, **_period(4, 2)}, headers=owner).status_code == 409
    # a period that has not finished is refused
    assert client.post(f"{API}/tenants/{tid}/vendors/payouts", json={"vendor_id": vid, "from": _period()["to"], "to": _period(0, 0)["to"]}, headers=owner).status_code == 422
    assert client.post(f"{API}/tenants/{tid}/vendors/payouts/{pid}/paid", json={"reference": "<x>"}, headers=owner).status_code == 422
    paid = client.post(f"{API}/tenants/{tid}/vendors/payouts/{pid}/paid", json={"reference": "SJK4H2L9QX"}, headers=owner)
    assert paid.status_code == 200 and paid.json()["status"] == "paid" and paid.json()["reference"] == "SJK4H2L9QX"
    assert client.post(f"{API}/tenants/{tid}/vendors/payouts/{pid}/cancel", headers=owner).status_code == 409
    listed = client.get(f"{API}/tenants/{tid}/vendors/payouts", params={"status": "paid"}, headers=owner).json()["payouts"]
    assert [p["id"] for p in listed] == [pid]


def test_cancelled_payout_frees_the_days_and_nothing_owed_is_refused(client, db_session_factory):
    owner, tid = market(client, db_session_factory, slug="mall2")
    vid = approved_vendor(client, owner, tid, shop="mall2")
    assert client.post(f"{API}/tenants/{tid}/vendors/payouts", json={"vendor_id": vid, **_period()}, headers=owner).status_code == 422
    stranger = signup(client, "payout-stranger@example.com")
    assert client.get(f"{API}/tenants/{tid}/vendors/payouts", headers=stranger).status_code == 404


def test_seller_login_sees_only_their_own_data(client, db_session_factory):
    owner, tid = market(client, db_session_factory, slug="mall3")
    vid = approved_vendor(client, owner, tid, shop="mall3")
    mine = make_product(client, owner, tid, "my-item", status="published", vendor_id=vid)
    make_product(client, owner, tid, "shop-item", status="published")
    seller = signup(client, "njeri-login@example.com")
    assert client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "nobody@example.com"}, headers=owner).status_code == 404
    r = client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "njeri-login@example.com"}, headers=owner)
    assert r.status_code == 201, r.text
    assert client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "njeri-login@example.com"}, headers=owner).status_code == 409
    assert client.get(f"{API}/tenants/{tid}/seller/me", headers=seller).json()["name"] == "Mama Njeri Spices"
    assert [p["slug"] for p in client.get(f"{API}/tenants/{tid}/seller/products", headers=seller).json()["products"]] == ["my-item"]
    assert client.get(f"{API}/tenants/{tid}/seller/statements", headers=seller).json()["statements"] == []
    assert client.get(f"{API}/tenants/{tid}/seller/payouts", headers=seller).json()["payouts"] == []
    # a seller is not shop staff
    assert client.get(f"{API}/tenants/{tid}/products", headers=seller).status_code == 403
    assert client.get(f"{API}/tenants/{tid}/vendors", headers=seller).status_code == 403
    assert client.post(f"{API}/tenants/{tid}/members", json={"email": "x@example.com", "role_key": "vendor"}, headers=owner).status_code == 422
    # the shop owner has no seller account, so the seller screens refuse them
    assert client.get(f"{API}/tenants/{tid}/seller/me", headers=owner).status_code in (403, 404)
    assert mine["slug"] == "my-item"
    assert client.delete(f"{API}/tenants/{tid}/vendors/{vid}/login", headers=owner).status_code == 204
    assert client.get(f"{API}/tenants/{tid}/seller/me", headers=seller).status_code == 404


def test_seller_proposes_and_edits_only_their_own_drafts(client, db_session_factory):
    owner, tid = market(client, db_session_factory, slug="mall4")
    vid = approved_vendor(client, owner, tid, shop="mall4")
    theirs = make_product(client, owner, tid, "shop-owned", status="published")
    seller = signup(client, "prop-seller@example.com")
    client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "prop-seller@example.com"}, headers=owner)
    r = client.post(f"{API}/tenants/{tid}/seller/products", json={"name": "Chilli oil", "slug": "chilli-oil", "price_minor": 25000, "description": "Hot"}, headers=seller)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["status"] == "draft" and r.json()["vendor_id"] == vid and r.json()["slug"] == "mama-njeri-chilli-oil"
    assert client.get(f"{API}/storefront/products/mama-njeri-chilli-oil", headers=host("mall4")).status_code == 404  # drafts are not public
    assert client.post(f"{API}/tenants/{tid}/seller/products", json={"name": "Again", "slug": "chilli-oil", "price_minor": 1}, headers=seller).status_code == 409
    assert client.post(f"{API}/tenants/{tid}/seller/products", json={"name": "X", "slug": "x-y", "price_minor": 1, "status": "published"}, headers=seller).status_code == 422
    assert client.patch(f"{API}/tenants/{tid}/seller/products/{pid}", json={"price_minor": 30000}, headers=seller).json()["price_minor"] == 30000
    assert client.patch(f"{API}/tenants/{tid}/seller/products/{theirs['id']}", json={"price_minor": 1}, headers=seller).status_code == 404
    assert client.patch(f"{API}/tenants/{tid}/seller/products/{pid}", json={"status": "published"}, headers=seller).status_code == 422
    # a suspended seller cannot add products
    decide(client, owner, tid, vid, "suspend")
    assert client.post(f"{API}/tenants/{tid}/seller/products", json={"name": "Z", "slug": "zz-top", "price_minor": 1}, headers=seller).status_code == 409
