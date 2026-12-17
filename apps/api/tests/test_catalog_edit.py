"""Product photos and editing/deleting categories and attributes. Written without being able to run them."""
from tests.conftest import API, make_product, make_tenant, publish_tenant, set_plan, signup
from tests.test_orders_inventory import host

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
JPG = b"\xff\xd8\xff\xe0" + b"1" * 50


def shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    product = make_product(client, owner, tid, "tomatoes")
    publish_tenant(factory, tid)
    return owner, tid, product


def upload(client, owner, tid, pid, data=PNG, alt="", ctype="image/png"):
    return client.post(f"{API}/tenants/{tid}/products/{pid}/images", params={"alt": alt}, content=data, headers={**owner, "Content-Type": ctype})


# ---------- photos ----------

def test_upload_list_and_serve_a_photo(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    r = upload(client, owner, tid, p["id"], alt="  red   tomatoes ")
    assert r.status_code == 201, r.text
    assert r.json()["alt_text"] == "red tomatoes" and r.json()["position"] == 0
    iid = r.json()["id"]
    got = client.get(f"{API}/tenants/{tid}/products/{p['id']}", headers=owner).json()
    assert [i["id"] for i in got["images"]] == [iid]
    c = client.get(f"{API}/tenants/{tid}/products/{p['id']}/images/{iid}/content", headers=owner)
    assert c.status_code == 200 and c.content == PNG and c.headers["content-type"] == "image/png"
    assert c.headers["x-content-type-options"] == "nosniff"


def test_type_comes_from_the_bytes_not_the_header(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    assert upload(client, owner, tid, p["id"], data=b"<svg onload=alert(1)></svg>", ctype="image/png").status_code == 422
    r = upload(client, owner, tid, p["id"], data=JPG, ctype="text/html")
    assert r.status_code == 201
    c = client.get(f"{API}/tenants/{tid}/products/{p['id']}/images/{r.json()['id']}/content", headers=owner)
    assert c.headers["content-type"] == "image/jpeg"


def test_size_and_count_limits(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    assert upload(client, owner, tid, p["id"], data=PNG + b"0" * (3 * 1024 * 1024)).status_code == 413
    assert upload(client, owner, tid, p["id"], data=b"").status_code == 422
    for _ in range(8):
        assert upload(client, owner, tid, p["id"]).status_code == 201
    assert upload(client, owner, tid, p["id"]).status_code == 422


def test_positions_increase_and_can_be_changed(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    a = upload(client, owner, tid, p["id"]).json()
    b = upload(client, owner, tid, p["id"], data=JPG).json()
    assert (a["position"], b["position"]) == (0, 1)
    r = client.patch(f"{API}/tenants/{tid}/products/{p['id']}/images/{b['id']}", json={"position": 0, "alt_text": "front"}, headers=owner)
    assert r.status_code == 200 and r.json()["alt_text"] == "front"


def test_delete_a_photo(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    iid = upload(client, owner, tid, p["id"]).json()["id"]
    assert client.delete(f"{API}/tenants/{tid}/products/{p['id']}/images/{iid}", headers=owner).status_code == 204
    assert client.get(f"{API}/tenants/{tid}/products/{p['id']}/images/{iid}/content", headers=owner).status_code == 404


def test_public_media_only_for_published_products_on_the_right_store(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    iid = upload(client, owner, tid, p["id"]).json()["id"]
    assert client.get(f"{API}/storefront/media/{iid}", headers=host("farm")).status_code == 404  # product still a draft
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"status": "published"}, headers=owner)
    r = client.get(f"{API}/storefront/media/{iid}", headers=host("farm"))
    assert r.status_code == 200 and r.content == PNG and "public" in r.headers["cache-control"]
    other_owner, other_tid, _ = shop(client, db_session_factory, slug="shoes")
    assert client.get(f"{API}/storefront/media/{iid}", headers=host("shoes")).status_code == 404  # another store's host
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"status": "archived"}, headers=owner)
    assert client.get(f"{API}/storefront/media/{iid}", headers=host("farm")).status_code == 404


def test_photos_are_tenant_isolated_and_need_permission(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    set_plan(db_session_factory, tid, "growth")  # the free plan has room for the owner only
    iid = upload(client, owner, tid, p["id"]).json()["id"]
    outsider = signup(client, "outsider@example.com")
    assert upload(client, outsider, tid, p["id"]).status_code == 404
    assert client.get(f"{API}/tenants/{tid}/products/{p['id']}/images/{iid}/content", headers=outsider).status_code == 404
    support = signup(client, "support@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "support@example.com", "role_key": "customer_support"}, headers=owner)
    assert upload(client, support, tid, p["id"]).status_code == 403


# ---------- categories ----------

def make_cat(client, owner, tid, slug, parent=None):
    r = client.post(f"{API}/tenants/{tid}/categories", json={"name": slug.title(), "slug": slug, "parent_id": parent}, headers=owner)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_rename_and_deactivate_a_category(client, db_session_factory):
    owner, tid, _ = shop(client, db_session_factory)
    cid = make_cat(client, owner, tid, "veg")
    r = client.patch(f"{API}/tenants/{tid}/categories/{cid}", json={"name": "Vegetables", "is_active": False, "position": 3}, headers=owner)
    assert r.status_code == 200 and r.json()["name"] == "Vegetables" and r.json()["is_active"] is False and r.json()["position"] == 3


def test_category_slug_conflict(client, db_session_factory):
    owner, tid, _ = shop(client, db_session_factory)
    make_cat(client, owner, tid, "veg")
    cid = make_cat(client, owner, tid, "fruit")
    assert client.patch(f"{API}/tenants/{tid}/categories/{cid}", json={"slug": "veg"}, headers=owner).status_code == 409


def test_cannot_create_a_loop_in_the_tree(client, db_session_factory):
    owner, tid, _ = shop(client, db_session_factory)
    a = make_cat(client, owner, tid, "a")
    b = make_cat(client, owner, tid, "b", a)
    assert client.patch(f"{API}/tenants/{tid}/categories/{a}", json={"parent_id": b}, headers=owner).status_code == 422
    assert client.patch(f"{API}/tenants/{tid}/categories/{a}", json={"parent_id": a}, headers=owner).status_code == 422
    assert client.patch(f"{API}/tenants/{tid}/categories/{b}", json={"parent_id": None}, headers=owner).status_code == 200


def test_delete_category_rules(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    parent = make_cat(client, owner, tid, "parent")
    child = make_cat(client, owner, tid, "child", parent)
    assert client.delete(f"{API}/tenants/{tid}/categories/{parent}", headers=owner).status_code == 409  # has a sub-category
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"category_id": child}, headers=owner)
    assert client.delete(f"{API}/tenants/{tid}/categories/{child}", headers=owner).status_code == 409  # has a product
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"category_id": None}, headers=owner)
    assert client.delete(f"{API}/tenants/{tid}/categories/{child}", headers=owner).status_code == 204
    assert client.delete(f"{API}/tenants/{tid}/categories/{parent}", headers=owner).status_code == 204


def test_cannot_edit_another_stores_category(client, db_session_factory):
    owner, tid, _ = shop(client, db_session_factory)
    cid = make_cat(client, owner, tid, "veg")
    other = signup(client, "other@example.com")
    other_tid = make_tenant(client, other, "other")
    assert client.patch(f"{API}/tenants/{other_tid}/categories/{cid}", json={"name": "X"}, headers=other).status_code == 404
    assert client.delete(f"{API}/tenants/{other_tid}/categories/{cid}", headers=other).status_code == 404


# ---------- attributes ----------

def make_attr(client, owner, tid, code="grade", **extra):
    body = {"code": code, "label": code.title(), "data_type": "select", "options": ["a", "b"], **extra}
    r = client.post(f"{API}/tenants/{tid}/attributes", json=body, headers=owner)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_edit_attribute_label_and_options(client, db_session_factory):
    owner, tid, _ = shop(client, db_session_factory)
    aid = make_attr(client, owner, tid)
    r = client.patch(f"{API}/tenants/{tid}/attributes/{aid}", json={"label": "Grade", "options": ["a", "b", "c"], "is_required": True}, headers=owner)
    assert r.status_code == 200 and r.json()["options"] == ["a", "b", "c"] and r.json()["is_required"] is True
    assert client.patch(f"{API}/tenants/{tid}/attributes/{aid}", json={"options": []}, headers=owner).status_code == 422
    assert client.patch(f"{API}/tenants/{tid}/attributes/{aid}", json={"options": ["a", "a"]}, headers=owner).status_code == 422


def test_cannot_remove_an_option_products_use(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    aid = make_attr(client, owner, tid)
    cid = make_cat(client, owner, tid, "veg")
    client.post(f"{API}/tenants/{tid}/categories/{cid}/attributes", json={"attribute_id": aid}, headers=owner)
    r = client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"category_id": cid, "attributes": {"grade": "b"}}, headers=owner)
    assert r.status_code == 200, r.text
    assert client.patch(f"{API}/tenants/{tid}/attributes/{aid}", json={"options": ["a"]}, headers=owner).status_code == 422
    assert client.patch(f"{API}/tenants/{tid}/attributes/{aid}", json={"options": ["b", "z"]}, headers=owner).status_code == 200


def test_options_only_for_select_attributes(client, db_session_factory):
    owner, tid, _ = shop(client, db_session_factory)
    aid = make_attr(client, owner, tid, "weight", data_type="number", options=None)
    assert client.patch(f"{API}/tenants/{tid}/attributes/{aid}", json={"options": ["x"]}, headers=owner).status_code == 422


def test_detach_and_delete_attribute_rules(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    aid = make_attr(client, owner, tid)
    cid = make_cat(client, owner, tid, "veg")
    client.post(f"{API}/tenants/{tid}/categories/{cid}/attributes", json={"attribute_id": aid}, headers=owner)
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"category_id": cid, "attributes": {"grade": "a"}}, headers=owner)
    assert client.delete(f"{API}/tenants/{tid}/attributes/{aid}", headers=owner).status_code == 409  # still attached
    assert client.delete(f"{API}/tenants/{tid}/categories/{cid}/attributes/{aid}", headers=owner).status_code == 409  # a product holds a value
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"attributes": {}}, headers=owner)
    assert client.delete(f"{API}/tenants/{tid}/categories/{cid}/attributes/{aid}", headers=owner).status_code == 204
    assert client.delete(f"{API}/tenants/{tid}/categories/{cid}/attributes/{aid}", headers=owner).status_code == 404
    assert client.delete(f"{API}/tenants/{tid}/attributes/{aid}", headers=owner).status_code == 204
