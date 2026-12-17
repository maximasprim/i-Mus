"""Suppliers and purchase orders. Written without being able to run them (see docs/status.md)."""
from tests.conftest import API, make_product, make_tenant, signup


def shop(client, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    return owner, tid


def supplier(client, owner, tid, name="Kamau Farms", **kw):
    r = client.post(f"{API}/tenants/{tid}/suppliers", json={"name": name, **kw}, headers=owner)
    assert r.status_code == 201, r.text
    return r.json()


def po(client, owner, tid, supplier_id, lines, **kw):
    return client.post(f"{API}/tenants/{tid}/purchase-orders", json={"supplier_id": supplier_id, "lines": lines, **kw}, headers=owner)


def line(product, qty=10, cost=8000, variant=None):
    return {"product_id": product["id"], "variant_id": variant, "quantity": qty, "unit_cost_minor": cost}


def available(client, owner, tid, product_id, variant_id=None):
    items = client.get(f"{API}/tenants/{tid}/inventory", params={"product_id": product_id}, headers=owner).json()["items"]
    return sum(i["available"] for i in items if i["variant_id"] == variant_id)


def to_ordered(client, owner, tid, pid):
    r = client.post(f"{API}/tenants/{tid}/purchase-orders/{pid}/transition", json={"to": "ordered"}, headers=owner)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- suppliers ----------

def test_supplier_crud_and_duplicate_name(client):
    owner, tid = shop(client)
    s = supplier(client, owner, tid, phone="0712345678", email="K@Example.com")
    assert s["email"] == "k@example.com"
    assert client.post(f"{API}/tenants/{tid}/suppliers", json={"name": "Kamau Farms"}, headers=owner).status_code == 409
    r = client.patch(f"{API}/tenants/{tid}/suppliers/{s['id']}", json={"is_active": False, "clear_email": True}, headers=owner)
    assert r.json()["is_active"] is False and r.json()["email"] is None


def test_other_shop_cannot_see_suppliers(client):
    owner, tid = shop(client)
    s = supplier(client, owner, tid)
    other = signup(client, "rival@example.com")
    make_tenant(client, other, "rival")
    assert client.get(f"{API}/tenants/{tid}/suppliers", headers=other).status_code == 404
    assert client.patch(f"{API}/tenants/{tid}/suppliers/{s['id']}", json={"name": "x"}, headers=other).status_code == 404


# ---------- creating and editing ----------

def test_create_draft_with_totals_and_numbers(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    r = po(client, owner, tid, s["id"], [line(p, 10, 8000)], notes=" first ")
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["number"], body["status"], body["total_cost_minor"], body["notes"]) == (1, "draft", 80000, "first")
    assert body["lines"][0]["name"] and body["lines"][0]["received"] == 0
    assert po(client, owner, tid, s["id"], [line(p, 1, 100)]).json()["number"] == 2


def test_bad_lines_are_refused(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    for lines in ([], [line(p, 0)], [line(p, 1, -5)], [line(p), line(p)]):
        assert po(client, owner, tid, s["id"], lines).status_code == 422, lines
    assert po(client, owner, tid, s["id"], [{"product_id": "00000000-0000-0000-0000-000000000000", "quantity": 1, "unit_cost_minor": 1}]).status_code == 422


def test_inactive_or_foreign_supplier_refused(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    client.patch(f"{API}/tenants/{tid}/suppliers/{s['id']}", json={"is_active": False}, headers=owner)
    assert po(client, owner, tid, s["id"], [line(p)]).status_code == 422
    other, otid = shop(client, "rival")
    foreign = supplier(client, other, otid, "Theirs")
    assert po(client, owner, tid, foreign["id"], [line(p)]).status_code == 422


def test_variant_products_need_a_variant(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tshirt")
    v = client.post(f"{API}/tenants/{tid}/products/{p['id']}/variants", json={"options": {"Size": "M"}}, headers=owner).json()
    s = supplier(client, owner, tid)
    assert po(client, owner, tid, s["id"], [line(p)]).status_code == 422
    r = po(client, owner, tid, s["id"], [line(p, variant=v["id"])])
    assert r.status_code == 201 and r.json()["lines"][0]["variant_label"] == "M"


def test_only_drafts_can_be_edited_and_edit_replaces_lines(client):
    owner, tid = shop(client)
    a = make_product(client, owner, tid, "tomatoes")
    b = make_product(client, owner, tid, "onions")
    s = supplier(client, owner, tid)
    created = po(client, owner, tid, s["id"], [line(a, 5, 1000)]).json()
    url = f"{API}/tenants/{tid}/purchase-orders/{created['id']}"
    r = client.patch(url, json={"lines": [line(b, 2, 3000)]}, headers=owner)
    assert r.status_code == 200 and [l["name"] for l in r.json()["lines"]] == [b["name"]] and r.json()["total_cost_minor"] == 6000
    to_ordered(client, owner, tid, created["id"])
    assert client.patch(url, json={"notes": "late"}, headers=owner).status_code == 409


# ---------- lifecycle and receiving ----------

def test_cannot_receive_a_draft(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    created = po(client, owner, tid, s["id"], [line(p)]).json()
    r = client.post(f"{API}/tenants/{tid}/purchase-orders/{created['id']}/receive", json={"lines": [{"line_id": created["lines"][0]["id"], "quantity": 1}]}, headers=owner)
    assert r.status_code == 409


def test_partial_then_full_receipt_adds_stock(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    created = po(client, owner, tid, s["id"], [line(p, 10)]).json()
    to_ordered(client, owner, tid, created["id"])
    lid = created["lines"][0]["id"]
    url = f"{API}/tenants/{tid}/purchase-orders/{created['id']}/receive"
    r = client.post(url, json={"lines": [{"line_id": lid, "quantity": 4}]}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "partially_received" and r.json()["lines"][0]["received"] == 4
    assert available(client, owner, tid, p["id"]) == 4
    r = client.post(url, json={"lines": [{"line_id": lid, "quantity": 6}]}, headers=owner)
    assert r.json()["status"] == "received" and r.json()["closed_at"]
    assert available(client, owner, tid, p["id"]) == 10


def test_cannot_receive_more_than_ordered_and_nothing_is_booked(client):
    owner, tid = shop(client)
    a = make_product(client, owner, tid, "tomatoes")
    b = make_product(client, owner, tid, "onions")
    s = supplier(client, owner, tid)
    created = po(client, owner, tid, s["id"], [line(a, 5), line(b, 5)]).json()
    to_ordered(client, owner, tid, created["id"])
    ids = {l["name"]: l["id"] for l in created["lines"]}
    r = client.post(
        f"{API}/tenants/{tid}/purchase-orders/{created['id']}/receive",
        json={"lines": [{"line_id": ids[a["name"]], "quantity": 5}, {"line_id": ids[b["name"]], "quantity": 6}]}, headers=owner,
    )
    assert r.status_code == 422 and "Only 5 more" in r.json()["error"]["detail"]
    assert available(client, owner, tid, a["id"]) == 0  # the valid line was not booked either


def test_duplicate_or_foreign_line_in_receipt_refused(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    created = po(client, owner, tid, s["id"], [line(p, 5)]).json()
    to_ordered(client, owner, tid, created["id"])
    lid = created["lines"][0]["id"]
    url = f"{API}/tenants/{tid}/purchase-orders/{created['id']}/receive"
    assert client.post(url, json={"lines": [{"line_id": lid, "quantity": 1}, {"line_id": lid, "quantity": 1}]}, headers=owner).status_code == 422
    assert client.post(url, json={"lines": [{"line_id": "00000000-0000-0000-0000-000000000000", "quantity": 1}]}, headers=owner).status_code == 422
    assert client.post(url, json={"lines": [{"line_id": lid, "quantity": 0}]}, headers=owner).status_code == 422


def test_variant_stock_goes_to_that_variant(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tshirt")
    m = client.post(f"{API}/tenants/{tid}/products/{p['id']}/variants", json={"options": {"Size": "M"}}, headers=owner).json()
    l = client.post(f"{API}/tenants/{tid}/products/{p['id']}/variants", json={"options": {"Size": "L"}}, headers=owner).json()
    s = supplier(client, owner, tid)
    created = po(client, owner, tid, s["id"], [line(p, 7, 500, m["id"])]).json()
    to_ordered(client, owner, tid, created["id"])
    client.post(f"{API}/tenants/{tid}/purchase-orders/{created['id']}/receive", json={"lines": [{"line_id": created["lines"][0]["id"], "quantity": 7}]}, headers=owner)
    assert available(client, owner, tid, p["id"], m["id"]) == 7
    assert available(client, owner, tid, p["id"], l["id"]) == 0


def test_cancel_rules(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    a = po(client, owner, tid, s["id"], [line(p, 5)]).json()
    assert client.post(f"{API}/tenants/{tid}/purchase-orders/{a['id']}/transition", json={"to": "cancelled"}, headers=owner).status_code == 200
    assert client.post(f"{API}/tenants/{tid}/purchase-orders/{a['id']}/transition", json={"to": "ordered"}, headers=owner).status_code == 409
    b = po(client, owner, tid, s["id"], [line(p, 5)]).json()
    to_ordered(client, owner, tid, b["id"])
    client.post(f"{API}/tenants/{tid}/purchase-orders/{b['id']}/receive", json={"lines": [{"line_id": b["lines"][0]["id"], "quantity": 2}]}, headers=owner)
    assert client.post(f"{API}/tenants/{tid}/purchase-orders/{b['id']}/transition", json={"to": "cancelled"}, headers=owner).status_code == 409  # stock already arrived
    assert client.post(f"{API}/tenants/{tid}/purchase-orders/{b['id']}/transition", json={"to": "closed"}, headers=owner).status_code == 200


def test_movement_history_names_the_purchase_order(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    created = po(client, owner, tid, s["id"], [line(p, 3)]).json()
    to_ordered(client, owner, tid, created["id"])
    client.post(f"{API}/tenants/{tid}/purchase-orders/{created['id']}/receive", json={"lines": [{"line_id": created["lines"][0]["id"], "quantity": 3}]}, headers=owner)
    moves = client.get(f"{API}/tenants/{tid}/inventory/movements", params={"product_id": p["id"]}, headers=owner).json()["items"]
    assert moves[0]["delta"] == 3 and moves[0]["reason"] == "Purchase order 1"


def test_list_filter_and_isolation(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    s = supplier(client, owner, tid)
    a = po(client, owner, tid, s["id"], [line(p)]).json()
    po(client, owner, tid, s["id"], [line(p)])
    to_ordered(client, owner, tid, a["id"])
    assert client.get(f"{API}/tenants/{tid}/purchase-orders", params={"status": "ordered"}, headers=owner).json()["total"] == 1
    assert client.get(f"{API}/tenants/{tid}/purchase-orders", params={"status": "bogus"}, headers=owner).status_code == 422
    other = signup(client, "rival@example.com")
    make_tenant(client, other, "rival")
    assert client.get(f"{API}/tenants/{tid}/purchase-orders/{a['id']}", headers=other).status_code == 404
