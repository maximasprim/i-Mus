"""Shop search, filters, categories and suggestions. Written without being able to run them against a database."""
from tests.conftest import API, make_product, make_tenant, publish_tenant, signup
from tests.test_orders_inventory import host


def setup_shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    veg = client.post(f"{API}/tenants/{tid}/categories", json={"name": "Vegetables", "slug": "veg"}, headers=owner).json()["id"]
    leafy = client.post(f"{API}/tenants/{tid}/categories", json={"name": "Leafy", "slug": "leafy", "parent_id": veg}, headers=owner).json()["id"]
    fruit = client.post(f"{API}/tenants/{tid}/categories", json={"name": "Fruit", "slug": "fruit"}, headers=owner).json()["id"]
    attr = client.post(f"{API}/tenants/{tid}/attributes", json={"code": "grade", "label": "Grade", "data_type": "text", "is_filterable": True}, headers=owner).json()["id"]
    client.post(f"{API}/tenants/{tid}/categories/{veg}/attributes", json={"attribute_id": attr}, headers=owner)
    items = [
        ("tomatoes", 15000, veg, ["red", "salad"], {"grade": "A"}),
        ("sukuma", 5000, leafy, ["greens"], {}),
        ("bananas", 30000, fruit, [], {}),
        ("onions", 9000, veg, [], {"grade": "B"}),
    ]
    for slug_, price, cat, tags, attrs in items:
        make_product(client, owner, tid, slug_, price_minor=price, category_id=cat, tags=tags, status="published", attributes=attrs)
    publish_tenant(factory, tid)
    return owner, tid, host(slug)


def names(r):
    assert r.status_code == 200, r.text
    return [p["slug"] for p in r.json()["items"]]


def test_plain_listing_still_works(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    r = client.get(f"{API}/storefront/products", headers=h)
    assert sorted(names(r)) == ["bananas", "onions", "sukuma", "tomatoes"] and r.json()["total"] == 4


def test_search_matches_names_tags_and_every_word(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    assert names(client.get(f"{API}/storefront/products", params={"q": "tomato"}, headers=h)) == ["tomatoes"]
    assert names(client.get(f"{API}/storefront/products", params={"q": "salad"}, headers=h)) == ["tomatoes"]
    assert names(client.get(f"{API}/storefront/products", params={"q": "red tomato"}, headers=h)) == ["tomatoes"]
    assert names(client.get(f"{API}/storefront/products", params={"q": "red banana"}, headers=h)) == []
    assert names(client.get(f"{API}/storefront/products", params={"q": "vegetables"}, headers=h)) != []  # category name counts


def test_percent_in_a_search_is_a_literal(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    assert client.get(f"{API}/storefront/products", params={"q": "%"}, headers=h).status_code == 200


def test_category_includes_sub_categories(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    assert sorted(names(client.get(f"{API}/storefront/products", params={"category": "veg"}, headers=h))) == ["onions", "sukuma", "tomatoes"]
    assert names(client.get(f"{API}/storefront/products", params={"category": "leafy"}, headers=h)) == ["sukuma"]
    assert names(client.get(f"{API}/storefront/products", params={"category": "nope"}, headers=h)) == []


def test_price_range_and_sorts(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    assert sorted(names(client.get(f"{API}/storefront/products", params={"min_price": 9000, "max_price": 15000}, headers=h))) == ["onions", "tomatoes"]
    assert names(client.get(f"{API}/storefront/products", params={"sort": "price_asc"}, headers=h)) == ["sukuma", "onions", "tomatoes", "bananas"]
    assert names(client.get(f"{API}/storefront/products", params={"sort": "price_desc"}, headers=h))[0] == "bananas"
    assert names(client.get(f"{API}/storefront/products", params={"sort": "name"}, headers=h)) == ["bananas", "onions", "sukuma", "tomatoes"]
    assert client.get(f"{API}/storefront/products", params={"sort": "popular"}, headers=h).status_code == 200


def test_attribute_filter(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    assert names(client.get(f"{API}/storefront/products", params=[("attr", "grade:a")], headers=h)) == ["tomatoes"]
    assert names(client.get(f"{API}/storefront/products", params=[("attr", "grade:c")], headers=h)) == []


def test_bad_input_is_422(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    for params in ({"sort": "bogus"}, {"min_price": 500, "max_price": 100}, {"min_price": -1}, [("attr", "nocolon")]):
        assert client.get(f"{API}/storefront/products", params=params, headers=h).status_code == 422, params


def test_unpublished_products_never_appear(client, db_session_factory):
    owner, tid, h = setup_shop(client, db_session_factory)
    make_product(client, owner, tid, "secret-draft", price_minor=100)
    assert names(client.get(f"{API}/storefront/products", params={"q": "secret"}, headers=h)) == []


def test_did_you_mean_only_when_nothing_found(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    r = client.get(f"{API}/storefront/products", params={"q": "tomatos"}, headers=h)
    assert r.json()["total"] == 0 and r.json()["did_you_mean"] == "tomatoes"
    assert client.get(f"{API}/storefront/products", params={"q": "tomato"}, headers=h).json()["did_you_mean"] is None


def test_categories_and_filters(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    cats = {c["slug"]: c for c in client.get(f"{API}/storefront/categories", headers=h).json()}
    assert cats["veg"]["count"] == 2 and cats["leafy"]["parent_id"] == cats["veg"]["id"]
    f = client.get(f"{API}/storefront/filters", headers=h).json()
    assert f["price"] == {"min": 5000, "max": 30000}
    assert f["attributes"] == [{"code": "grade", "label": "Grade", "values": [{"value": "A", "count": 1}, {"value": "B", "count": 1}]}]
    assert client.get(f"{API}/storefront/filters", params={"category": "fruit"}, headers=h).json()["attributes"] == []


def test_suggestions(client, db_session_factory):
    _, _, h = setup_shop(client, db_session_factory)
    r = client.get(f"{API}/storefront/search/suggest", params={"q": "tom"}, headers=h).json()
    assert [p.lower() for p in r["products"]] == ["tomatoes"]
    assert client.get(f"{API}/storefront/search/suggest", params={"q": "a"}, headers=h).json() == {"products": [], "categories": []}
    assert client.get(f"{API}/storefront/search/suggest", params={"q": "veg"}, headers=h).json()["categories"][0]["slug"] == "veg"
