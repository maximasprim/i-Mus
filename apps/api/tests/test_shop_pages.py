"""Shop pages. Written without being able to run them (see docs/status.md)."""
from tests.conftest import API, make_tenant, publish_tenant, signup


def host(slug: str) -> dict:
    return {"X-Storefront-Host": f"{slug}.shop.test"}


def shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    publish_tenant(factory, tid)
    return owner, tid


PAGE = {"title": "Returns", "intro": "Within 7 days", "sections": [{"heading": "How", "body": "Message us."}]}


def test_unwritten_page_is_404_and_listing_empty(client, db_session_factory):
    shop(client, db_session_factory)
    assert client.get(f"{API}/storefront/pages/returns", headers=host("farm")).status_code == 404
    assert client.get(f"{API}/storefront/pages", headers=host("farm")).json()["pages"] == []


def test_owner_writes_and_public_reads(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    assert client.put(f"{API}/tenants/{tid}/storefront/pages/returns", json=PAGE, headers=owner).status_code == 200
    body = client.get(f"{API}/storefront/pages/returns", headers=host("farm")).json()
    assert body["title"] == "Returns" and body["sections"][0]["heading"] == "How"
    assert client.get(f"{API}/storefront/pages", headers=host("farm")).json()["pages"] == [{"key": "returns", "title": "Returns"}]


def test_pages_are_per_shop(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    other, _ = shop(client, db_session_factory, slug="other")
    client.put(f"{API}/tenants/{tid}/storefront/pages/returns", json=PAGE, headers=owner)
    assert client.get(f"{API}/storefront/pages/returns", headers=host("other")).status_code == 404
    assert client.put(f"{API}/tenants/{tid}/storefront/pages/returns", json=PAGE, headers=other).status_code == 404


def test_bad_page_and_unknown_key_refused(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    assert client.put(f"{API}/tenants/{tid}/storefront/pages/returns", json={"title": ""}, headers=owner).status_code == 422
    assert client.put(f"{API}/tenants/{tid}/storefront/pages/secret", json=PAGE, headers=owner).status_code == 422


def test_owner_can_remove_a_page(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    client.put(f"{API}/tenants/{tid}/storefront/pages/about", json={**PAGE, "title": "About"}, headers=owner)
    assert client.delete(f"{API}/tenants/{tid}/storefront/pages/about", headers=owner).status_code == 204
    assert client.get(f"{API}/storefront/pages/about", headers=host("farm")).status_code == 404
