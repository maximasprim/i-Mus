"""Data export, erasure and retention. Written without a database to run them on."""
import io
import json
import uuid
import zipfile
from datetime import timedelta

from sqlalchemy import select

from app.core.db import utcnow
from app.orders.models import Order
from app.worker.jobs import run_once
from tests.conftest import API, make_superadmin, make_tenant, signup
from tests.test_orders_inventory import first_order, host, store
from tests.test_shopper_accounts import BASE, PW, join

PW_STAFF = "correct-horse-battery"


def place(client, h=None, phone="0712345678", name="Jane Wanjiru", email="jane@example.com"):
    r = client.post(f"{API}/storefront/checkout", headers=h or host("farm"), json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": name, "customer_phone": phone, "customer_email": email,
                                                                                      "delivery": {"method": "delivery", "county": "Nairobi", "town": "Westlands", "address_line": "Gate 3, Riverside Drive"}})
    assert r.status_code == 201, r.text
    return r.json()


def set_status(factory, tid, number, status, age_days=0):
    with factory() as db:
        o = db.scalar(select(Order).where(Order.tenant_id == uuid.UUID(tid), Order.number == number))
        o.status = status
        if age_days:
            o.created_at = utcnow() - timedelta(days=age_days)
        db.commit()


def customers(client, owner, tid):
    return client.get(f"{API}/tenants/{tid}/customers", headers=owner).json()["items"]


def test_shopper_downloads_their_data(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    h = join(client)
    place(client, h)
    r = client.get(f"{BASE}/export", headers=h)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    d = json.loads(r.text)
    assert d["account"]["email"] == "jane@example.com" and len(d["orders"]) == 1 and d["orders"][0]["items"][0]["name"]
    assert d["orders"][0]["delivery"]["address_line"] == "Gate 3, Riverside Drive"
    assert "password" not in r.text.lower().replace("password and sign-in data are not included", "")
    assert client.get(f"{BASE}/export", headers=host("farm")).status_code == 401


def test_a_shopper_only_gets_their_own_data(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    a, b = join(client, email="a@example.com"), join(client, email="b@example.com")
    place(client, a, phone="0711111111", name="Alice", email="a@example.com")
    assert json.loads(client.get(f"{BASE}/export", headers=b).text)["orders"] == []


def test_deleting_a_shopper_account_also_clears_points_and_referrals(client, db_session_factory):
    from app.loyalty import service as loyalty
    from app.loyalty.models import LoyaltyEntry

    owner, tid, _ = store(client, db_session_factory)
    h = join(client)
    me = client.get(f"{BASE}/me", headers=h).json()
    with db_session_factory() as db:
        loyalty.post(db, uuid.UUID(tid), uuid.UUID(me["id"]), "adjust", 50, "adjust:test")
        db.commit()
    assert client.request("DELETE", BASE, json={"password": PW}, headers=h).status_code == 200
    with db_session_factory() as db:
        assert db.query(LoyaltyEntry).count() == 0


def test_staff_export_of_one_customer_is_audited(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    place(client)
    cid = customers(client, owner, tid)[0]["id"]
    r = client.get(f"{API}/tenants/{tid}/customers/{cid}/export", headers=owner)
    assert r.status_code == 200 and json.loads(r.text)["customer"]["phone"] == "254712345678"  # stored in international form
    outsider = signup(client, "outsider@example.com")
    assert client.get(f"{API}/tenants/{tid}/customers/{cid}/export", headers=outsider).status_code in (403, 404)


def test_erasing_a_customer_keeps_the_money_and_removes_the_person(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    placed = place(client)
    set_status(db_session_factory, tid, placed["order_number"], "delivered")
    cid = customers(client, owner, tid)[0]["id"]
    url = f"{API}/tenants/{tid}/customers/{cid}/erase"
    assert client.post(url, json={"reason": "Customer asked"}, headers=owner).status_code == 422       # not confirmed
    assert client.post(url, json={"confirm": True, "reason": "x"}, headers=owner).status_code == 422   # reason too short
    r = client.post(url, json={"confirm": True, "reason": "Customer asked by email"}, headers=owner)
    assert r.status_code == 200 and r.json()["orders_scrubbed"] == 1
    o = first_order(client, owner, tid)
    assert o["customer_name"] == "Erased customer" and o["customer_phone"].startswith("erased-")
    assert o["total_minor"] == placed["total_minor"] and o["number"] == placed["order_number"]
    c = client.get(f"{API}/tenants/{tid}/customers/{cid}", headers=owner).json()
    assert c["name"] == "Erased customer" and c["email"] is None
    assert "Westlands" not in client.get(f"{API}/tenants/{tid}/orders/{o['id']}", headers=owner).text
    assert client.post(url, json={"confirm": True, "reason": "Again please"}, headers=owner).status_code == 409


def test_a_customer_with_an_order_in_progress_cannot_be_erased(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    place(client)
    cid = customers(client, owner, tid)[0]["id"]
    r = client.post(f"{API}/tenants/{tid}/customers/{cid}/erase", json={"confirm": True, "reason": "Customer asked"}, headers=owner)
    assert r.status_code == 422 and "in progress" in r.json()["error"]["detail"]


def test_shop_export_zip_has_the_shops_files_only(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, "farm")
    store(client, db_session_factory, "shoes")
    place(client)
    r = client.get(f"{API}/tenants/{tid}/export.zip", headers=owner)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"customers.csv", "orders.csv", "order_lines.csv", "payments.csv", "products.csv", "README.txt"} <= set(z.namelist())
    assert "254712345678" in z.read("customers.csv").decode() and "password" not in z.read("customers.csv").decode().lower()
    other = signup(client, "outsider@example.com")
    assert client.get(f"{API}/tenants/{tid}/export.zip", headers=other).status_code in (403, 404)


def test_only_the_owner_can_export_or_set_retention(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    staff = signup(client, "staff@example.com")
    inv = client.post(f"{API}/tenants/{tid}/members", json={"email": "staff@example.com", "role_key": "store_manager"}, headers=owner)
    if inv.status_code in (200, 201):
        assert client.get(f"{API}/tenants/{tid}/export.zip", headers=staff).status_code == 403
        assert client.put(f"{API}/tenants/{tid}/privacy", json={"pii_retention_months": 24}, headers=staff).status_code == 403
    assert client.put(f"{API}/tenants/{tid}/privacy", json={"pii_retention_months": 24}, headers=owner).status_code == 200
    assert client.get(f"{API}/tenants/{tid}/privacy", headers=owner).json()["pii_retention_months"] == 24
    for bad in (5, 500, -1, "24"):
        assert client.put(f"{API}/tenants/{tid}/privacy", json={"pii_retention_months": bad}, headers=owner).status_code == 422


def test_retention_job_scrubs_old_finished_orders_only(client, db_session_factory, daraja):
    owner, tid, _ = store(client, db_session_factory)
    old = place(client, phone="0711111111", name="Old Buyer", email="old@example.com")
    recent = place(client, phone="0722222222", name="New Buyer", email="new@example.com")
    pending = place(client, phone="0733333333", name="Waiting Buyer", email="wait@example.com")
    set_status(db_session_factory, tid, old["order_number"], "delivered", age_days=800)
    set_status(db_session_factory, tid, recent["order_number"], "delivered", age_days=10)
    set_status(db_session_factory, tid, pending["order_number"], "processing", age_days=800)
    assert run_once(db_session_factory, daraja)["pii_anonymised"] == 0           # off until the shop chooses a period
    client.put(f"{API}/tenants/{tid}/privacy", json={"pii_retention_months": 24}, headers=owner)
    run_once(db_session_factory, daraja)
    by = {o["number"]: o for o in client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"]}
    assert by[old["order_number"]]["customer_name"] == "Erased customer"
    assert by[recent["order_number"]]["customer_name"] == "New Buyer"
    assert by[pending["order_number"]]["customer_name"] == "Waiting Buyer"      # unfinished orders are never scrubbed


def test_staff_can_export_and_delete_their_own_account(client, db_session_factory):
    me = signup(client, "solo@example.com")
    d = json.loads(client.get(f"{API}/auth/me/export", headers=me).text)
    assert d["account"]["email"] == "solo@example.com" and "password_hash" not in str(d).lower() and "hash" not in d["account"]
    assert client.post(f"{API}/auth/me/delete", json={"password": PW_STAFF}, headers=me).status_code == 422          # not confirmed
    assert client.post(f"{API}/auth/me/delete", json={"password": "wrong wrong wrong", "confirm": True}, headers=me).status_code == 403
    assert client.post(f"{API}/auth/me/delete", json={"password": PW_STAFF, "confirm": True}, headers=me).json() == {"deleted": True}
    assert client.get(f"{API}/auth/me", headers=me).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "solo@example.com", "password": PW_STAFF}).status_code == 401


def test_owners_and_platform_staff_cannot_delete_until_they_hand_over(client, db_session_factory):
    owner = signup(client, "boss@example.com")
    make_tenant(client, owner, "bossshop")
    r = client.post(f"{API}/auth/me/delete", json={"password": PW_STAFF, "confirm": True}, headers=owner)
    assert r.status_code == 409 and "owner" in r.json()["error"]["detail"]
    root = make_superadmin(client, db_session_factory)
    r = client.post(f"{API}/auth/me/delete", json={"password": PW_STAFF, "confirm": True}, headers=root)
    assert r.status_code == 409 and "platform" in r.json()["error"]["detail"].lower()
