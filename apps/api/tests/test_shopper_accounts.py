"""Shopper accounts: sign-up per shop, sessions, addresses, wishlist, orders, reset, deletion. Written without a database to run them on."""
import re

from app.notifications.models import EmailOutbox
from tests.conftest import API, make_product, make_tenant, publish_tenant, signup
from tests.test_orders_inventory import checkout, host, store

PW = "a long fine phrase 1"
BASE = f"{API}/storefront/account"


def join(client, slug="farm", email="jane@example.com", password=PW):
    r = client.post(f"{BASE}/register", json={"email": email, "password": password, "name": "Jane"}, headers=host(slug))
    assert r.status_code == 201, r.text
    return {**host(slug), "Authorization": f"Bearer {r.json()['token']}"}


def test_register_login_and_me(client, db_session_factory):
    store(client, db_session_factory)
    h = join(client)
    assert client.get(f"{BASE}/me", headers=h).json()["email"] == "jane@example.com"
    r = client.post(f"{BASE}/login", json={"email": "JANE@example.com", "password": PW}, headers=host("farm"))
    assert r.status_code == 200 and r.json()["token"]
    assert client.post(f"{BASE}/login", json={"email": "jane@example.com", "password": "wrong password!"}, headers=host("farm")).status_code == 401
    assert client.post(f"{BASE}/login", json={"email": "nobody@example.com", "password": PW}, headers=host("farm")).status_code == 401


def test_register_rules(client, db_session_factory):
    store(client, db_session_factory)
    join(client)
    dup = client.post(f"{BASE}/register", json={"email": "Jane@Example.com", "password": PW}, headers=host("farm"))
    assert dup.status_code == 409
    for body in ({"email": "bad", "password": PW}, {"email": "x@example.com", "password": "short"}, {"email": "x@example.com", "password": PW, "phone": "123"}):
        assert client.post(f"{BASE}/register", json=body, headers=host("farm")).status_code == 422, body


def test_an_account_belongs_to_one_shop_only(client, db_session_factory):
    store(client, db_session_factory, "farm")
    store(client, db_session_factory, "shoes")
    a = join(client, "farm")
    assert client.get(f"{BASE}/me", headers={**host("shoes"), "Authorization": a["Authorization"]}).status_code == 401
    # the same email can open a separate account at the other shop
    assert join(client, "shoes")["Authorization"] != a["Authorization"]
    assert client.post(f"{BASE}/login", json={"email": "jane@example.com", "password": PW}, headers=host("shoes")).status_code == 200


def test_no_token_or_garbage_is_401(client, db_session_factory):
    store(client, db_session_factory)
    assert client.get(f"{BASE}/me", headers=host("farm")).status_code == 401
    assert client.get(f"{BASE}/me", headers={**host("farm"), "Authorization": "Bearer nonsense"}).status_code == 401
    # a staff login token is not a shopper token
    staff = signup(client, "staff@example.com")
    assert client.get(f"{BASE}/me", headers={**host("farm"), **staff}).status_code == 401


def test_sign_out_everywhere_and_password_change_end_old_sessions(client, db_session_factory):
    store(client, db_session_factory)
    h = join(client)
    assert client.post(f"{BASE}/sign-out-everywhere", headers=h).status_code == 200
    assert client.get(f"{BASE}/me", headers=h).status_code == 401
    h2 = {**host("farm"), "Authorization": "Bearer " + client.post(f"{BASE}/login", json={"email": "jane@example.com", "password": PW}, headers=host("farm")).json()["token"]}
    assert client.post(f"{BASE}/password", json={"current_password": "nope nope nope", "new_password": "another fine phrase 2"}, headers=h2).status_code == 403
    r = client.post(f"{BASE}/password", json={"current_password": PW, "new_password": "another fine phrase 2"}, headers=h2)
    assert r.status_code == 200
    assert client.get(f"{BASE}/me", headers=h2).status_code == 401
    assert client.get(f"{BASE}/me", headers={**host("farm"), "Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_profile_update(client, db_session_factory):
    store(client, db_session_factory)
    h = join(client)
    r = client.patch(f"{BASE}/me", json={"name": "  Jane   W ", "phone": "0712 345 678"}, headers=h)
    assert r.json()["name"] == "Jane W" and r.json()["phone"] == "254712345678"
    assert client.patch(f"{BASE}/me", json={"phone": "12"}, headers=h).status_code == 422
    assert client.patch(f"{BASE}/me", json={"phone": ""}, headers=h).json()["phone"] is None


def test_addresses(client, db_session_factory):
    store(client, db_session_factory)
    h = join(client)
    good = {"label": "Home", "name": "Jane", "phone": "0712345678", "county": "nairobi", "address_line": "Moi Ave 1"}
    r = client.post(f"{BASE}/addresses", json=good, headers=h)
    assert r.status_code == 201 and r.json()["county"] == "Nairobi" and r.json()["phone"] == "254712345678"
    assert client.post(f"{BASE}/addresses", json={**good, "county": "Atlantis"}, headers=h).status_code == 422
    for _ in range(4):
        assert client.post(f"{BASE}/addresses", json=good, headers=h).status_code == 201
    assert client.post(f"{BASE}/addresses", json=good, headers=h).status_code == 422  # five is the limit
    rows = client.get(f"{BASE}/addresses", headers=h).json()
    assert len(rows) == 5
    assert client.delete(f"{BASE}/addresses/{rows[0]['id']}", headers=h).status_code == 204
    assert client.delete(f"{BASE}/addresses/{rows[0]['id']}", headers=h).status_code == 404


def test_addresses_are_private_to_their_owner(client, db_session_factory):
    store(client, db_session_factory)
    a = join(client, email="a@example.com")
    b = join(client, email="b@example.com")
    aid = client.post(f"{BASE}/addresses", json={"name": "A", "phone": "0712345678", "county": "Nairobi", "address_line": "x"}, headers=a).json()["id"]
    assert client.get(f"{BASE}/addresses", headers=b).json() == []
    assert client.delete(f"{BASE}/addresses/{aid}", headers=b).status_code == 404


def test_wishlist(client, db_session_factory):
    store(client, db_session_factory)
    h = join(client)
    assert client.put(f"{BASE}/wishlist/tomatoes", headers=h).status_code == 204
    assert client.put(f"{BASE}/wishlist/tomatoes", headers=h).status_code == 204  # adding twice is harmless
    assert [p["slug"] for p in client.get(f"{BASE}/wishlist", headers=h).json()] == ["tomatoes"]
    assert client.get(f"{BASE}/wishlist/slugs", headers=h).json() == ["tomatoes"]
    assert client.put(f"{BASE}/wishlist/nope", headers=h).status_code == 404
    assert client.delete(f"{BASE}/wishlist/tomatoes", headers=h).status_code == 204
    assert client.get(f"{BASE}/wishlist", headers=h).json() == []
    assert client.put(f"{BASE}/wishlist/tomatoes", headers=host("farm")).status_code == 401


def test_unpublished_product_drops_off_the_wishlist(client, db_session_factory):
    owner, tid, p = store(client, db_session_factory)
    h = join(client)
    client.put(f"{BASE}/wishlist/tomatoes", headers=h)
    assert client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"status": "draft"}, headers=owner).status_code == 200
    assert client.get(f"{BASE}/wishlist", headers=h).json() == []


def test_orders_placed_while_signed_in_show_under_my_orders(client, db_session_factory):
    store(client, db_session_factory)
    h = join(client)
    mine = client.post(f"{API}/storefront/checkout", headers=h, json={"items": [{"product_slug": "tomatoes", "quantity": 2}], "customer_name": "Jane", "customer_phone": "0712345678", "delivery": {"method": "pickup"}})
    assert mine.status_code == 201, mine.text
    assert checkout(client).status_code == 201  # a guest order must not appear
    rows = client.get(f"{BASE}/orders", headers=h).json()
    assert [o["number"] for o in rows] == [mine.json()["order_number"]]
    d = client.get(f"{BASE}/orders/{rows[0]['number']}", headers=h).json()
    assert d["items"][0]["quantity"] == 2 and d["total_minor"] == mine.json()["total_minor"]
    other = join(client, email="other@example.com")
    assert client.get(f"{BASE}/orders", headers=other).json() == []
    assert client.get(f"{BASE}/orders/{rows[0]['number']}", headers=other).status_code == 404


def test_a_bad_token_at_checkout_just_means_guest(client, db_session_factory):
    store(client, db_session_factory)
    r = client.post(f"{API}/storefront/checkout", headers={**host("farm"), "Authorization": "Bearer junk"}, json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "J", "customer_phone": "0712345678", "delivery": {"method": "pickup"}})
    assert r.status_code == 201


def test_password_reset_by_email(client, db_session_factory):
    store(client, db_session_factory)
    old = join(client)
    r = client.post(f"{BASE}/forgot", json={"email": "jane@example.com"}, headers=host("farm"))
    assert r.status_code == 200
    ghost = client.post(f"{BASE}/forgot", json={"email": "ghost@example.com"}, headers=host("farm"))
    assert ghost.json() == r.json()  # same answer whether or not the account exists
    with db_session_factory() as db:
        mails = db.query(EmailOutbox).filter(EmailOutbox.to_email == "jane@example.com").all()
    assert len(mails) == 1 and mails[0].to_email == "jane@example.com"
    token = re.search(r"token=([\w-]+)", mails[0].body).group(1)
    assert client.post(f"{BASE}/reset", json={"token": "wrong", "new_password": "brand new phrase 3"}, headers=host("farm")).status_code == 400
    ok = client.post(f"{BASE}/reset", json={"token": token, "new_password": "brand new phrase 3"}, headers=host("farm"))
    assert ok.status_code == 200
    assert client.get(f"{BASE}/me", headers=old).status_code == 401  # old sessions end
    assert client.post(f"{BASE}/reset", json={"token": token, "new_password": "brand new phrase 4"}, headers=host("farm")).status_code == 400  # one use
    assert client.post(f"{BASE}/login", json={"email": "jane@example.com", "password": "brand new phrase 3"}, headers=host("farm")).status_code == 200


def test_reset_token_is_for_its_own_shop(client, db_session_factory):
    store(client, db_session_factory, "farm")
    store(client, db_session_factory, "shoes")
    join(client, "farm")
    client.post(f"{BASE}/forgot", json={"email": "jane@example.com"}, headers=host("farm"))
    with db_session_factory() as db:
        body = db.query(EmailOutbox).filter(EmailOutbox.to_email == "jane@example.com").one().body
    token = re.search(r"token=([\w-]+)", body).group(1)
    assert client.post(f"{BASE}/reset", json={"token": token, "new_password": "brand new phrase 3"}, headers=host("shoes")).status_code == 400


def test_deleting_the_account_keeps_the_order_but_unlinks_it(client, db_session_factory):
    store(client, db_session_factory)
    h = join(client)
    client.put(f"{BASE}/wishlist/tomatoes", headers=h)
    placed = client.post(f"{API}/storefront/checkout", headers=h, json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "Jane", "customer_phone": "0712345678", "delivery": {"method": "pickup"}})
    assert placed.status_code == 201
    assert client.request("DELETE", BASE, json={"password": "wrong wrong wrong"}, headers=h).status_code == 403
    assert client.request("DELETE", BASE, json={"password": PW}, headers=h).status_code == 200
    assert client.get(f"{BASE}/me", headers=h).status_code == 401
    assert client.post(f"{BASE}/login", json={"email": "jane@example.com", "password": PW}, headers=host("farm")).status_code == 401
    from app.orders.models import Order
    with db_session_factory() as db:
        o = db.query(Order).one()
        assert o.shopper_id is None and o.customer_name == "Jane"
