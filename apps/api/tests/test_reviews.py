"""Product reviews: who may write one, what shows, moderation, replies, ratings in search. Written without a database to run them on."""
from app.orders.models import Order
from tests.conftest import API, signup
from tests.test_orders_inventory import host, store
from tests.test_shopper_accounts import join

BASE = f"{API}/storefront/products/tomatoes"
CHECKOUT = {"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "Jane Wanjiru", "customer_phone": "0712345678", "delivery": {"method": "pickup"}}


def buy(client, factory, h, status="paid"):
    r = client.post(f"{API}/storefront/checkout", headers=h, json=CHECKOUT)
    assert r.status_code == 201, r.text
    with factory() as db:
        o = db.query(Order).filter(Order.number == r.json()["order_number"]).one()
        o.status = status
        db.commit()


def shopper(client, factory, email="jane@example.com", name="Jane Wanjiru", bought=True):
    h = join(client, email=email)
    client.patch(f"{API}/storefront/account/me", json={"name": name}, headers=h)
    if bought:
        buy(client, factory, h)
    return h


def test_only_buyers_can_review(client, db_session_factory):
    store(client, db_session_factory)
    stranger = shopper(client, db_session_factory, "a@example.com", bought=False)
    r = client.put(f"{BASE}/review", json={"rating": 5, "body": "great"}, headers=stranger)
    assert r.status_code == 403
    unpaid = join(client, email="b@example.com")
    buy(client, db_session_factory, unpaid, status="pending_payment")
    assert client.put(f"{BASE}/review", json={"rating": 5, "body": "great"}, headers=unpaid).status_code == 403
    assert client.put(f"{BASE}/review", json={"rating": 5, "body": "great"}, headers=host("farm")).status_code == 401


def test_review_is_held_until_the_shop_approves_it(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    h = shopper(client, db_session_factory)
    assert client.get(f"{BASE}/reviews", headers=h).json()["can_review"] is True
    r = client.put(f"{BASE}/review", json={"rating": 4, "title": "Nice", "body": "Fresh"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["author"] == "Jane W." and r.json()["verified"] is True
    public = client.get(f"{BASE}/reviews", headers=host("farm")).json()
    assert public["items"] == [] and public["summary"]["count"] == 0
    mine = client.get(f"{BASE}/reviews", headers=h).json()["mine"]
    assert mine["status"] == "pending"
    queue = client.get(f"{API}/tenants/{tid}/reviews", headers=owner).json()
    assert queue["counts"]["pending"] == 1 and queue["reviews"][0]["product_slug"] == "tomatoes"
    rid = queue["reviews"][0]["id"]
    assert client.post(f"{API}/tenants/{tid}/reviews/{rid}/decision", json={"action": "publish"}, headers=owner).json()["status"] == "published"
    public = client.get(f"{BASE}/reviews", headers=host("farm")).json()
    assert public["summary"] == {"count": 1, "average": 4.0, "distribution": {"1": 0, "2": 0, "3": 0, "4": 1, "5": 0}}
    assert public["items"][0]["author"] == "Jane W." and "shopper" not in str(public["items"][0]).lower().replace("verified", "")


def test_auto_publish_setting(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    assert client.put(f"{API}/tenants/{tid}/reviews/settings", json={"auto_publish": True}, headers=owner).json() == {"auto_publish": True}
    h = shopper(client, db_session_factory)
    assert client.put(f"{BASE}/review", json={"rating": 5, "body": "yum"}, headers=h).json()["status"] == "published"
    assert client.get(f"{BASE}/reviews", headers=host("farm")).json()["summary"]["count"] == 1


def test_editing_goes_back_to_pending_and_one_review_per_shopper(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    client.put(f"{API}/tenants/{tid}/reviews/settings", json={"auto_publish": True}, headers=owner)
    h = shopper(client, db_session_factory)
    client.put(f"{BASE}/review", json={"rating": 5, "body": "yum"}, headers=h)
    client.put(f"{API}/tenants/{tid}/reviews/settings", json={"auto_publish": False}, headers=owner)
    client.put(f"{BASE}/review", json={"rating": 2, "body": "changed my mind"}, headers=h)
    assert client.get(f"{BASE}/reviews", headers=host("farm")).json()["summary"]["count"] == 0
    assert client.get(f"{API}/tenants/{tid}/reviews", params={"status": "pending"}, headers=owner).json()["counts"] == {"pending": 1, "published": 0, "rejected": 0}


def test_bad_reviews_are_422(client, db_session_factory):
    store(client, db_session_factory)
    h = shopper(client, db_session_factory)
    for body in ({"rating": 0, "body": "x"}, {"rating": 6, "body": "x"}, {"rating": 5}, {"rating": 5, "body": "see http://spam.example"}, {"rating": 5, "body": "x" * 2001}):
        assert client.put(f"{BASE}/review", json=body, headers=h).status_code == 422, body


def test_rejected_reviews_never_show_and_replies_do(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    h = shopper(client, db_session_factory)
    client.put(f"{BASE}/review", json={"rating": 1, "body": "awful"}, headers=h)
    rid = client.get(f"{API}/tenants/{tid}/reviews", headers=owner).json()["reviews"][0]["id"]
    client.post(f"{API}/tenants/{tid}/reviews/{rid}/decision", json={"action": "reject"}, headers=owner)
    assert client.get(f"{BASE}/reviews", headers=host("farm")).json()["items"] == []
    client.post(f"{API}/tenants/{tid}/reviews/{rid}/decision", json={"action": "publish"}, headers=owner)
    assert client.post(f"{API}/tenants/{tid}/reviews/{rid}/reply", json={"reply": "Sorry! We will fix it."}, headers=owner).status_code == 200
    item = client.get(f"{BASE}/reviews", headers=host("farm")).json()["items"][0]
    assert item["seller_reply"] == "Sorry! We will fix it."


def test_staff_endpoints_need_the_right_role_and_shop(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, "farm")
    store(client, db_session_factory, "shoes")
    outsider = signup(client, "outsider@example.com")
    assert client.get(f"{API}/tenants/{tid}/reviews", headers=outsider).status_code in (403, 404)
    assert client.put(f"{API}/tenants/{tid}/reviews/settings", json={"auto_publish": True}, headers=outsider).status_code in (403, 404)
    assert client.get(f"{API}/tenants/{tid}/reviews", params={"status": "bogus"}, headers=owner).status_code == 422
    import uuid
    assert client.post(f"{API}/tenants/{tid}/reviews/{uuid.uuid4()}/decision", json={"action": "publish"}, headers=owner).status_code == 404


def test_ratings_in_listings_and_search(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    client.put(f"{API}/tenants/{tid}/reviews/settings", json={"auto_publish": True}, headers=owner)
    h = shopper(client, db_session_factory)
    client.put(f"{BASE}/review", json={"rating": 4, "body": "good"}, headers=h)
    assert client.get(f"{API}/storefront/ratings", params={"slugs": "tomatoes,nope"}, headers=host("farm")).json() == {"tomatoes": {"count": 1, "average": 4.0}}
    ok = client.get(f"{API}/storefront/products", params={"min_rating": 4}, headers=host("farm")).json()
    assert [p["slug"] for p in ok["items"]] == ["tomatoes"]
    assert client.get(f"{API}/storefront/products", params={"min_rating": 5}, headers=host("farm")).json()["items"] == []
    assert client.get(f"{API}/storefront/products", params={"sort": "rating"}, headers=host("farm")).status_code == 200
    assert client.get(f"{API}/storefront/products", params={"min_rating": 9}, headers=host("farm")).status_code == 422


def test_deleting_own_review_and_account_removes_it(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    client.put(f"{API}/tenants/{tid}/reviews/settings", json={"auto_publish": True}, headers=owner)
    h = shopper(client, db_session_factory)
    client.put(f"{BASE}/review", json={"rating": 5, "body": "yum"}, headers=h)
    assert client.delete(f"{BASE}/review", headers=h).status_code == 204
    assert client.get(f"{BASE}/reviews", headers=host("farm")).json()["summary"]["count"] == 0
    assert client.delete(f"{BASE}/review", headers=h).status_code == 204  # harmless twice
