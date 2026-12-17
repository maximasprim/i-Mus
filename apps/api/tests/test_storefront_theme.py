"""Storefront themes. Written without being able to run them (see docs/status.md)."""
from tests.conftest import API, make_tenant, publish_tenant, signup


def host(slug: str) -> dict:
    return {"X-Storefront-Host": f"{slug}.shop.test"}


def shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug, name="Farm Fresh")
    publish_tenant(factory, tid)
    return owner, tid


def test_defaults_use_the_shop_name(client, db_session_factory):
    shop(client, db_session_factory)
    body = client.get(f"{API}/storefront/theme", headers=host("farm")).json()
    assert body["title"] == "Farm Fresh" and body["preset"] == "classic" and body["grid_columns"] == 3


def test_owner_saves_and_public_sees_it(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    r = client.put(f"{API}/tenants/{tid}/storefront/theme", json={"preset": "earthy", "accent": "#7c2d12", "title": "Mama Mboga", "announcement": "Free delivery in Nairobi", "grid_columns": 4}, headers=owner)
    assert r.status_code == 200, r.text
    body = client.get(f"{API}/storefront/theme", headers=host("farm")).json()
    assert (body["title"], body["preset"], body["accent"], body["grid_columns"]) == ("Mama Mboga", "earthy", "#7c2d12", 4)
    assert body["announcement"] == "Free delivery in Nairobi"


def test_saving_replaces_the_whole_theme(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    client.put(f"{API}/tenants/{tid}/storefront/theme", json={"tagline": "Fresh daily", "preset": "modern"}, headers=owner)
    client.put(f"{API}/tenants/{tid}/storefront/theme", json={"preset": "earthy"}, headers=owner)
    body = client.get(f"{API}/storefront/theme", headers=host("farm")).json()
    assert body["tagline"] == "" and body["preset"] == "earthy"


def test_bad_theme_is_refused_with_reasons(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    for bad in ({"accent": "#ffff00"}, {"accent": "red"}, {"preset": "neon"}, {"css": "x"}, {"grid_columns": 9}, {"title": "x" * 61}):
        r = client.put(f"{API}/tenants/{tid}/storefront/theme", json=bad, headers=owner)
        assert r.status_code == 422, bad
        assert r.json()["error"]["detail"]["errors"]


def test_staff_without_settings_write_cannot_change_it(client, db_session_factory):
    from app.iam.permissions import has_permission

    assert not has_permission("store_manager", "settings:write")
    assert not has_permission("catalog_manager", "settings:read")


def test_other_shop_cannot_edit_or_read_staff_view(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    other = signup(client, "rival@example.com")
    make_tenant(client, other, "rival")
    assert client.put(f"{API}/tenants/{tid}/storefront/theme", json={"preset": "modern"}, headers=other).status_code == 404
    assert client.get(f"{API}/tenants/{tid}/storefront/theme", headers=other).status_code == 404


def test_themes_do_not_leak_between_shops(client, db_session_factory):
    owner_a, tid_a = shop(client, db_session_factory, "farm")
    shop(client, db_session_factory, "dairy")
    client.put(f"{API}/tenants/{tid_a}/storefront/theme", json={"preset": "modern", "title": "A"}, headers=owner_a)
    assert client.get(f"{API}/storefront/theme", headers=host("dairy")).json()["preset"] == "classic"


def test_script_text_is_stored_as_plain_text(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    client.put(f"{API}/tenants/{tid}/storefront/theme", json={"title": "<script>alert(1)</script>"}, headers=owner)
    assert client.get(f"{API}/storefront/theme", headers=host("farm")).json()["title"] == "<script>alert(1)</script>"  # the web page escapes it


PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000000020001e221bc330000000049454e44ae426082")


def test_logo_upload_serve_and_remove(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    assert client.get(f"{API}/storefront/logo", headers=host("farm")).status_code == 404
    assert client.get(f"{API}/storefront/theme", headers=host("farm")).json()["has_logo"] is False
    assert client.put(f"{API}/tenants/{tid}/storefront/logo", content=b"not an image", headers={**owner, "Content-Type": "image/png"}).status_code == 422
    assert client.put(f"{API}/tenants/{tid}/storefront/logo", content=b"x" * (1024 * 1024 + 1), headers={**owner, "Content-Type": "image/png"}).status_code == 413
    assert client.put(f"{API}/tenants/{tid}/storefront/logo", content=PNG, headers={**owner, "Content-Type": "image/png"}).status_code == 200
    r = client.get(f"{API}/storefront/logo", headers=host("farm"))
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == PNG
    assert client.get(f"{API}/storefront/theme", headers=host("farm")).json()["has_logo"] is True
    other, _ = shop(client, db_session_factory, slug="other")
    assert client.get(f"{API}/storefront/logo", headers=host("other")).status_code == 404
    assert client.delete(f"{API}/tenants/{tid}/storefront/logo", headers=owner).status_code == 204
    assert client.get(f"{API}/storefront/logo", headers=host("farm")).status_code == 404
