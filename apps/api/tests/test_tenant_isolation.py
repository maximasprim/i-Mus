"""Proves a user in tenant B cannot read or change tenant A's private data."""

from tests.conftest import API, make_product, make_tenant, publish_tenant, signup


def setup_two_tenants(client):
    a_headers = signup(client, "owner-a@example.com")
    b_headers = signup(client, "owner-b@example.com")
    a_id = make_tenant(client, a_headers, "farm-a")
    b_id = make_tenant(client, b_headers, "shoes-b")
    return a_headers, b_headers, a_id, b_id


def test_other_tenant_cannot_list_or_read_products(client):
    a_headers, b_headers, a_id, b_id = setup_two_tenants(client)
    product = make_product(client, a_headers, a_id)

    # B pointing at A's tenant id: 404 (existence is not disclosed)
    assert client.get(f"{API}/tenants/{a_id}/products", headers=b_headers).status_code == 404
    assert client.get(f"{API}/tenants/{a_id}/products/{product['id']}", headers=b_headers).status_code == 404

    # B's own tenant, A's product id: not found
    assert client.get(f"{API}/tenants/{b_id}/products/{product['id']}", headers=b_headers).status_code == 404

    # B's own listing never contains A's data
    r = client.get(f"{API}/tenants/{b_id}/products", headers=b_headers)
    assert r.status_code == 200 and r.json()["total"] == 0


def test_other_tenant_cannot_modify_or_delete(client):
    a_headers, b_headers, a_id, b_id = setup_two_tenants(client)
    product = make_product(client, a_headers, a_id)

    assert client.patch(f"{API}/tenants/{a_id}/products/{product['id']}", json={"name": "hacked"}, headers=b_headers).status_code == 404
    assert client.patch(f"{API}/tenants/{b_id}/products/{product['id']}", json={"name": "hacked"}, headers=b_headers).status_code == 404
    assert client.delete(f"{API}/tenants/{a_id}/products/{product['id']}", headers=b_headers).status_code == 404
    assert client.delete(f"{API}/tenants/{b_id}/products/{product['id']}", headers=b_headers).status_code == 404

    still = client.get(f"{API}/tenants/{a_id}/products/{product['id']}", headers=a_headers).json()
    assert still["name"] == "Tomatoes" and still["status"] == "draft"


def test_other_tenant_cannot_create_in_victim_tenant(client):
    a_headers, b_headers, a_id, _ = setup_two_tenants(client)
    r = client.post(f"{API}/tenants/{a_id}/products", json={"name": "x", "slug": "x", "price_minor": 1}, headers=b_headers)
    assert r.status_code == 404
    assert client.get(f"{API}/tenants/{a_id}/products", headers=a_headers).json()["total"] == 0


def test_cannot_reference_other_tenants_category(client):
    a_headers, b_headers, a_id, b_id = setup_two_tenants(client)
    cat = client.post(f"{API}/tenants/{a_id}/categories", json={"name": "Veg", "slug": "veg"}, headers=a_headers).json()

    r = client.post(
        f"{API}/tenants/{b_id}/products",
        json={"name": "x", "slug": "x", "price_minor": 1, "category_id": cat["id"]},
        headers=b_headers,
    )
    assert r.status_code == 422

    r = client.post(
        f"{API}/tenants/{b_id}/categories", json={"name": "Sub", "slug": "sub", "parent_id": cat["id"]}, headers=b_headers
    )
    assert r.status_code == 422


def test_cannot_attach_other_tenants_attribute(client):
    a_headers, b_headers, a_id, b_id = setup_two_tenants(client)
    attr = client.post(
        f"{API}/tenants/{a_id}/attributes", json={"code": "grade", "label": "Grade", "data_type": "text"}, headers=a_headers
    ).json()
    b_cat = client.post(f"{API}/tenants/{b_id}/categories", json={"name": "Shoes", "slug": "shoes"}, headers=b_headers).json()

    r = client.post(f"{API}/tenants/{b_id}/categories/{b_cat['id']}/attributes", json={"attribute_id": attr["id"]}, headers=b_headers)
    assert r.status_code == 404


def test_each_tenant_can_define_the_same_attribute_code_independently(client):
    a_headers, b_headers, a_id, b_id = setup_two_tenants(client)
    ra = client.post(f"{API}/tenants/{a_id}/attributes", json={"code": "size", "label": "Size", "data_type": "text"}, headers=a_headers)
    rb = client.post(
        f"{API}/tenants/{b_id}/attributes",
        json={"code": "size", "label": "Shoe size", "data_type": "select", "options": ["40", "41", "42"]},
        headers=b_headers,
    )
    assert ra.status_code == 201 and rb.status_code == 201
    assert ra.json()["id"] != rb.json()["id"]
    assert [a["data_type"] for a in client.get(f"{API}/tenants/{a_id}/attributes", headers=a_headers).json()] == ["text"]


def test_storefront_only_exposes_that_tenants_published_products(client, db_session_factory):
    a_headers, b_headers, a_id, b_id = setup_two_tenants(client)
    publish_tenant(db_session_factory, a_id)
    publish_tenant(db_session_factory, b_id)
    make_product(client, a_headers, a_id, slug="tomatoes", status="published")
    make_product(client, a_headers, a_id, slug="secret-draft")
    make_product(client, b_headers, b_id, slug="sneakers", status="published")

    r = client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": "farm-a.shop.test"})
    assert [p["slug"] for p in r.json()["items"]] == ["tomatoes"]

    r = client.get(f"{API}/storefront/products/sneakers", headers={"X-Storefront-Host": "farm-a.shop.test"})
    assert r.status_code == 404
    r = client.get(f"{API}/storefront/products/secret-draft", headers={"X-Storefront-Host": "farm-a.shop.test"})
    assert r.status_code == 404


def test_requires_authentication(client):
    _, _, a_id, _ = setup_two_tenants(client)
    assert client.get(f"{API}/tenants/{a_id}/products").status_code == 401
    assert client.get(f"{API}/tenants/{a_id}/products", headers={"Authorization": "Bearer nonsense"}).status_code == 401
