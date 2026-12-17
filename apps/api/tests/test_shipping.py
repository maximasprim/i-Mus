"""Shipping zones and zone-priced checkout. Written without being able to run them."""
from tests.conftest import API, set_plan, signup
from tests.test_orders_inventory import checkout, first_order, host, store

ADDR = {"method": "delivery", "county": "Nairobi", "address_line": "Moi Ave 1"}


def zone(client, owner, tid, name="Nairobi", counties=("Nairobi",), fee=20000, **extra):
    return client.post(f"{API}/tenants/{tid}/shipping-zones", json={"name": name, "counties": list(counties), "fee_minor": fee, **extra}, headers=owner)


def test_create_list_and_normalise(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    r = zone(client, owner, tid, counties=["nairobi", "KIAMBU", "murang'a"], free_over_minor=500000)
    assert r.status_code == 201, r.text
    assert r.json()["counties"] == ["Nairobi", "Kiambu", "Murang'a"]
    assert [z["name"] for z in client.get(f"{API}/tenants/{tid}/shipping-zones", headers=owner).json()] == ["Nairobi"]


def test_validation(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    assert zone(client, owner, tid, counties=["Kampala"]).status_code == 422
    assert zone(client, owner, tid, counties=[]).status_code == 422
    assert zone(client, owner, tid, counties=["Nairobi", "nairobi"]).status_code == 422
    assert zone(client, owner, tid, min_days=5, max_days=2).status_code == 422
    assert zone(client, owner, tid, fee=-1).status_code == 422
    assert zone(client, owner, tid, free_over_minor=0).status_code == 422


def test_a_county_has_one_active_zone_and_names_are_unique(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    assert zone(client, owner, tid).status_code == 201
    assert zone(client, owner, tid, name="Other", counties=["Nairobi", "Kisumu"]).status_code == 409
    assert zone(client, owner, tid, name="Nairobi", counties=["Kisumu"]).status_code == 409  # same name
    assert zone(client, owner, tid, name="Lake", counties=["Kisumu"], fee=60000).status_code == 201


def test_checkout_uses_the_zone_fee(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None, delivery_fee_minor=99999)
    zone(client, owner, tid, counties=["Nairobi"], fee=20000)
    r = checkout(client, delivery=ADDR)
    assert r.status_code == 201, r.text
    assert r.json()["delivery_fee_minor"] == 20000 and r.json()["total_minor"] == 35000
    delivery = client.get(f"{API}/tenants/{tid}/orders/{first_order(client, owner, tid)['id']}", headers=owner).json()["delivery"]
    assert delivery["zone"] == "Nairobi" and delivery["county"] == "Nairobi" and delivery["eta_days"] == [1, 3]


def test_county_spelling_is_forgiven_at_checkout(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    zone(client, owner, tid, counties=["Murang'a"], fee=30000)
    assert checkout(client, delivery={**ADDR, "county": "muranga"}).json()["delivery_fee_minor"] == 30000


def test_free_delivery_over_the_threshold(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    zone(client, owner, tid, fee=20000, free_over_minor=30000)
    assert checkout(client, qty=1, delivery=ADDR).json()["delivery_fee_minor"] == 20000  # 15000 of goods
    assert checkout(client, qty=2, delivery=ADDR, phone="0722222222").json()["delivery_fee_minor"] == 0  # 30000 reaches it


def test_unserved_county_is_refused_politely(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    zone(client, owner, tid)
    r = checkout(client, delivery={**ADDR, "county": "Turkana"})
    assert r.status_code == 422 and r.json()["error"]["detail"]["code"] == "no_delivery"
    assert checkout(client, delivery={"method": "pickup"}).status_code == 201  # pickup is never blocked


def test_flat_fee_still_applies_without_zones_or_with_only_inactive_ones(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None, delivery_fee_minor=12000)
    assert checkout(client, delivery=ADDR).json()["delivery_fee_minor"] == 12000
    zid = zone(client, owner, tid, fee=1).json()["id"]
    client.patch(f"{API}/tenants/{tid}/shipping-zones/{zid}", json={"is_active": False}, headers=owner)
    assert checkout(client, delivery=ADDR, phone="0733333333").json()["delivery_fee_minor"] == 12000


def test_storefront_lists_zones_for_the_checkout_page(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None, delivery_fee_minor=12000)
    assert client.get(f"{API}/storefront/shipping", headers=host("farm")).json() == {"uses_zones": False, "flat_fee_minor": 12000, "zones": []}
    zone(client, owner, tid, counties=["Nairobi", "Kiambu"])
    body = client.get(f"{API}/storefront/shipping", headers=host("farm")).json()
    assert body["uses_zones"] is True and body["zones"][0]["counties"] == ["Nairobi", "Kiambu"] and "id" not in body["zones"][0]


def test_update_move_and_delete(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    a = zone(client, owner, tid, counties=["Nairobi"]).json()["id"]
    b = zone(client, owner, tid, name="Lake", counties=["Kisumu"]).json()["id"]
    assert client.patch(f"{API}/tenants/{tid}/shipping-zones/{a}", json={"fee_minor": 25000, "counties": ["Nairobi", "Kiambu"]}, headers=owner).json()["fee_minor"] == 25000
    assert client.patch(f"{API}/tenants/{tid}/shipping-zones/{b}", json={"counties": ["Kiambu"]}, headers=owner).status_code == 409
    assert client.patch(f"{API}/tenants/{tid}/shipping-zones/{a}", json={"free_over_minor": None}, headers=owner).json()["free_over_minor"] is None
    assert client.delete(f"{API}/tenants/{tid}/shipping-zones/{b}", headers=owner).status_code == 204
    assert [z["id"] for z in client.get(f"{API}/tenants/{tid}/shipping-zones", headers=owner).json()] == [a]


def test_an_order_keeps_its_fee_after_the_zone_changes(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    zid = zone(client, owner, tid, fee=20000).json()["id"]
    placed = checkout(client, delivery=ADDR).json()
    client.patch(f"{API}/tenants/{tid}/shipping-zones/{zid}", json={"fee_minor": 99000}, headers=owner)
    assert client.get(f"{API}/storefront/orders/{placed['order_number']}", headers={**host("farm"), "X-Order-Token": placed["tracking_token"]}).json()["delivery_fee_minor"] == 20000


def test_permissions_and_isolation(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    set_plan(db_session_factory, tid, "growth")  # the free plan has room for the owner only
    zid = zone(client, owner, tid).json()["id"]
    support = signup(client, "support@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "support@example.com", "role_key": "customer_support"}, headers=owner)
    assert zone(client, support, tid, name="X", counties=["Kisumu"]).status_code == 403
    manager = signup(client, "mgr@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "mgr@example.com", "role_key": "store_manager"}, headers=owner)
    assert client.get(f"{API}/tenants/{tid}/shipping-zones", headers=manager).status_code == 200
    assert zone(client, manager, tid, name="X", counties=["Kisumu"]).status_code == 403  # may read, not change
    other = signup(client, "other@example.com")
    other_tid = client.post(f"{API}/tenants", json={"name": "Other", "slug": "other"}, headers=other).json()["id"]
    assert client.patch(f"{API}/tenants/{other_tid}/shipping-zones/{zid}", json={"fee_minor": 1}, headers=other).status_code == 404
    assert client.delete(f"{API}/tenants/{other_tid}/shipping-zones/{zid}", headers=other).status_code == 404
    assert client.get(f"{API}/tenants/{tid}/shipping-zones", headers=other).status_code == 404
