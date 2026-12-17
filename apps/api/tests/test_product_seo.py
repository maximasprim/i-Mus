"""Product search text through the API. Written, not run."""
from tests.conftest import API, make_product, make_tenant, signup


def shop(client):
    owner = signup(client, "o@example.com")
    return owner, make_tenant(client, owner, "farm")


def test_create_with_seo_fields_cleans_them(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes", seo_title="<b>Buy</b> tomatoes", seo_description="Ripe.", tags=["Fresh", "fresh", "Veg"], keywords=["tomato", "ripe"])
    assert p["seo_title"] == "Buy tomatoes" and p["seo_description"] == "Ripe."
    assert p["tags"] == ["Fresh", "Veg"]


def test_patch_updates_only_what_is_sent(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes", seo_title="Old", tags=["a"])
    r = client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"keywords": ["red", "ripe"]}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["keywords"] == ["red", "ripe"] and r.json()["seo_title"] == "Old" and r.json()["tags"] == ["a"]
    r = client.patch(f"{API}/tenants/{tid}/products/{p['id']}", json={"seo_title": None, "tags": []}, headers=owner)
    assert r.json()["seo_title"] is None and r.json()["tags"] == []


def test_defaults_are_empty(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, "tomatoes")
    assert (p["seo_title"], p["seo_description"], p["tags"], p["keywords"]) == (None, None, [], [])
