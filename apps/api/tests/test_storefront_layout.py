"""Homepage layout, templates and image slots. Written without being able to run them (see docs/status.md)."""
from tests.conftest import API, make_tenant, publish_tenant, signup

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000000020001e221bc330000000049454e44ae426082")


def host(slug: str) -> dict:
    return {"X-Storefront-Host": f"{slug}.shop.test"}


def shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug, name="Farm Fresh")
    publish_tenant(factory, tid)
    return owner, tid


def test_default_layout_then_saved_layout_is_public(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    first = client.get(f"{API}/storefront/layout", headers=host("farm")).json()
    assert first["hero"] is None and first["sections"][0]["type"] == "all_products" and first["images"] == []
    body = {"hero": {"headline": "Fresh today", "button_label": "Shop", "button_href": "/"}, "sections": [{"type": "featured_products", "title": "Picks", "product_slugs": ["tomatoes"]}],
            "nav": [{"label": "About", "href": "/pages/about"}], "footer_links": [], "seo_title": "Farm Fresh", "seo_description": "Fresh produce"}
    assert client.put(f"{API}/tenants/{tid}/storefront/layout", json=body, headers=owner).status_code == 200
    got = client.get(f"{API}/storefront/layout", headers=host("farm")).json()
    assert got["hero"]["headline"] == "Fresh today" and got["nav"][0]["href"] == "/pages/about" and got["sections"][0]["product_slugs"] == ["tomatoes"]


def test_bad_layouts_are_refused_and_other_shops_unaffected(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    other, _ = shop(client, db_session_factory, slug="other")
    assert client.put(f"{API}/tenants/{tid}/storefront/layout", json={"nav": [{"label": "x", "href": "javascript:alert(1)"}]}, headers=owner).status_code == 422
    assert client.put(f"{API}/tenants/{tid}/storefront/layout", json={"css": "body{}"}, headers=owner).status_code == 422
    client.put(f"{API}/tenants/{tid}/storefront/layout", json={"hero": {"headline": "Mine"}}, headers=owner)
    assert client.get(f"{API}/storefront/layout", headers=host("other")).json()["hero"] is None
    assert client.put(f"{API}/tenants/{tid}/storefront/layout", json={}, headers=other).status_code == 404


def test_template_applies_look_and_layout_but_keeps_shop_texts(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    client.put(f"{API}/tenants/{tid}/storefront/theme", json={"title": "Mama Mboga", "announcement": "Free delivery"}, headers=owner)
    listing = client.get(f"{API}/tenants/{tid}/storefront/layout", headers=owner).json()
    assert {t["key"] for t in listing["templates"]} >= {"general_retail", "agriculture_groceries", "fashion", "electronics", "professional_supplies"}
    r = client.post(f"{API}/tenants/{tid}/storefront/templates/fashion/apply", headers=owner)
    assert r.status_code == 200, r.text
    theme = client.get(f"{API}/storefront/theme", headers=host("farm")).json()
    assert theme["preset"] == "modern" and theme["grid_columns"] == 4 and theme["title"] == "Mama Mboga" and theme["announcement"] == "Free delivery"
    assert client.get(f"{API}/storefront/layout", headers=host("farm")).json()["hero"]["headline"] == "New arrivals"
    assert client.post(f"{API}/tenants/{tid}/storefront/templates/nope/apply", headers=owner).status_code == 404


def test_image_slots(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    put = lambda kind, data, ct="image/png": client.put(f"{API}/tenants/{tid}/storefront/images/{kind}", content=data, headers={**owner, "Content-Type": ct})
    assert put("favicon", b"not an image").status_code == 422
    assert put("favicon", b"x" * (256 * 1024 + 1)).status_code == 413
    assert put("avatar", PNG).status_code == 404
    assert put("favicon", PNG).status_code == 200 and put("hero", PNG).status_code == 200
    assert sorted(client.get(f"{API}/storefront/layout", headers=host("farm")).json()["images"]) == ["favicon", "hero"]
    r = client.get(f"{API}/storefront/images/favicon", headers=host("farm"))
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert client.get(f"{API}/storefront/images/social", headers=host("farm")).status_code == 404
    assert client.get(f"{API}/tenants/{tid}/storefront/images/hero", headers=owner).status_code == 200
    assert client.delete(f"{API}/tenants/{tid}/storefront/images/favicon", headers=owner).status_code == 204
    assert client.get(f"{API}/storefront/images/favicon", headers=host("farm")).status_code == 404
