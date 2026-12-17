"""Product CSV import and export through the API. Written, not run."""
from tests.conftest import API, make_product, make_tenant, set_plan, signup

GOOD = "name,price,sku,status\nTomatoes,150,T1,draft\nOnions,80,,published\n"


def shop(client, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    return owner, make_tenant(client, owner, slug)


def preview(client, owner, tid, text):
    return client.post(f"{API}/tenants/{tid}/products/import/preview", json={"csv": text}, headers=owner)


def do_import(client, owner, tid, text, **extra):
    return client.post(f"{API}/tenants/{tid}/products/import", json={"csv": text, **extra}, headers=owner)


def product_slugs(client, owner, tid):
    return sorted(p["slug"] for p in client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"])


def test_preview_saves_nothing(client):
    owner, tid = shop(client)
    r = preview(client, owner, tid, GOOD)
    assert r.status_code == 200, r.text
    assert (r.json()["will_create"], r.json()["will_skip"], r.json()["invalid_rows"]) == (2, 0, 0)
    assert product_slugs(client, owner, tid) == []


def test_import_creates_products(client):
    owner, tid = shop(client)
    r = do_import(client, owner, tid, GOOD)
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 2
    assert product_slugs(client, owner, tid) == ["onions", "tomatoes"]
    got = client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"]
    assert {p["slug"]: (p["price_minor"], p["status"]) for p in got} == {"tomatoes": (15000, "draft"), "onions": (8000, "published")}


def test_problem_rows_block_the_import_unless_skipped(client):
    owner, tid = shop(client)
    text = "name,price\nGood,10\nBad,abc\n"
    r = preview(client, owner, tid, text)
    assert r.json()["invalid_rows"] == 1 and r.json()["errors"][0]["row"] == 3
    assert do_import(client, owner, tid, text).status_code == 422
    assert product_slugs(client, owner, tid) == []
    assert do_import(client, owner, tid, text, skip_invalid=True).json()["created"] == 1
    assert product_slugs(client, owner, tid) == ["good"]


def test_existing_products_are_skipped_not_changed(client):
    owner, tid = shop(client)
    make_product(client, owner, tid, "tomatoes")
    r = do_import(client, owner, tid, "name,price\nTomatoes,999\nOnions,80\n")
    assert r.json()["created"] == 1 and r.json()["skipped"] == 1
    got = {p["slug"]: p["price_minor"] for p in client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"]}
    assert got == {"tomatoes": 15000, "onions": 8000}


def test_plan_limit_stops_the_whole_import(client, db_session_factory):
    owner, tid = shop(client)
    set_plan(db_session_factory, tid, "starter")  # 25 products
    text = "name,price\n" + "\n".join(f"Item {i},10" for i in range(26))
    assert preview(client, owner, tid, text).json()["over_plan"] is True
    assert do_import(client, owner, tid, text).status_code == 403
    assert product_slugs(client, owner, tid) == []


def test_bad_files_are_refused(client):
    owner, tid = shop(client)
    assert do_import(client, owner, tid, "").status_code == 422
    assert do_import(client, owner, tid, "colour\nred\n").status_code == 422


def test_permissions(client, db_session_factory):
    owner, tid = shop(client)
    set_plan(db_session_factory, tid, "growth")  # the free plan has room for the owner only
    analyst = signup(client, "analyst@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "analyst@example.com", "role_key": "analyst"}, headers=owner)
    assert preview(client, analyst, tid, GOOD).status_code == 403
    assert do_import(client, analyst, tid, GOOD).status_code == 403
    assert client.get(f"{API}/tenants/{tid}/products/export.csv", headers=analyst).status_code == 200  # may read
    assert client.get(f"{API}/tenants/{tid}/products/export.csv").status_code == 401


def test_export_round_trips_and_neutralises_formulas(client):
    owner, tid = shop(client)
    make_product(client, owner, tid, "tomatoes", description="=HYPERLINK(\"http://x\")")
    r = client.get(f"{API}/tenants/{tid}/products/export.csv", headers=owner)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "'=HYPERLINK" in r.text and "\r\n" in r.text
    assert "150.00" in r.text
    owner2, tid2 = shop(client, "other")
    assert do_import(client, owner2, tid2, r.text).json()["created"] == 1
    got = client.get(f"{API}/tenants/{tid2}/products", headers=owner2).json()["items"][0]
    assert got["description"] == '=HYPERLINK("http://x")' and got["price_minor"] == 15000


def test_other_shops_do_not_see_each_others_slugs(client):
    owner, tid = shop(client)
    owner2, tid2 = shop(client, "other")
    make_product(client, owner, tid, "tomatoes")
    assert do_import(client, owner2, tid2, "name,price\nTomatoes,5\n").json()["created"] == 1


def test_price_above_the_database_limit_is_a_row_error(client):
    owner, tid = shop(client, "bigprice")
    r = do_import(client, owner, tid, "name,price\nGold,50000000\n")
    assert r.status_code == 422
