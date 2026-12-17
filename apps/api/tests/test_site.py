"""Public website content and sales inquiries. Written, not run."""
import pytest

from app.core.ratelimit import limiter
from tests.conftest import API, make_platform_user, make_superadmin, signup


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


PAGE = {"title": "Features", "intro": "All in one.", "sections": [{"heading": "Orders", "body": "Track.", "bullets": ["A"]}]}
INQ = {"name": "Wanjiru", "email": "w@example.com", "message": "We want a shop for our farm."}


def test_unedited_pages_are_absent_and_unknown_keys_404(client):
    assert client.get(f"{API}/site/content").json() == {"pages": {}}
    assert client.get(f"{API}/site/content/features").json() == {"key": "features", "page": None}
    assert client.get(f"{API}/site/content/nonsense").status_code == 404


def test_superadmin_edits_and_resets(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    r = client.put(f"{API}/admin/site/content/features", json=PAGE, headers=root)
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/site/content/features").json()["page"]["title"] == "Features"
    assert "features" in client.get(f"{API}/site/content").json()["pages"]
    assert client.delete(f"{API}/admin/site/content/features", headers=root).status_code == 204
    assert client.get(f"{API}/site/content/features").json()["page"] is None


def test_edits_are_validated_and_html_is_stripped(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    assert client.put(f"{API}/admin/site/content/features", json={"title": ""}, headers=root).status_code == 422
    assert client.put(f"{API}/admin/site/content/features", json={**PAGE, "cta": {"label": "x", "href": "javascript:1"}}, headers=root).status_code == 422
    client.put(f"{API}/admin/site/content/about", json={**PAGE, "title": "<script>alert(1)</script>About"}, headers=root)
    assert client.get(f"{API}/site/content/about").json()["page"]["title"] == "alert(1)About"
    assert client.put(f"{API}/admin/site/content/bogus", json=PAGE, headers=root).status_code == 404


def test_only_superadmin_edits(client, db_session_factory):
    ops = make_platform_user(client, db_session_factory, "platform_ops", "ops@example.com")
    regular = signup(client, "regular@example.com")
    for h in (ops, regular):
        assert client.put(f"{API}/admin/site/content/features", json=PAGE, headers=h).status_code == 403
    assert client.put(f"{API}/admin/site/content/features", json=PAGE).status_code == 401


def test_inquiry_is_stored_and_listed_for_staff(client, db_session_factory):
    r = client.post(f"{API}/site/inquiries", json=INQ)
    assert r.status_code == 201, r.text
    support = make_platform_user(client, db_session_factory, "support_admin", "support@example.com")
    rows = client.get(f"{API}/admin/site/inquiries", headers=support).json()["inquiries"]
    assert [(i["email"], i["status"]) for i in rows] == [("w@example.com", "new")]
    done = client.patch(f"{API}/admin/site/inquiries/{rows[0]['id']}", params={"status": "handled"}, headers=support)
    assert done.json()["status"] == "handled"
    assert client.get(f"{API}/admin/site/inquiries", params={"status": "new"}, headers=support).json()["inquiries"] == []


def test_inquiries_are_private(client, db_session_factory):
    client.post(f"{API}/site/inquiries", json=INQ)
    assert client.get(f"{API}/admin/site/inquiries").status_code == 401
    assert client.get(f"{API}/admin/site/inquiries", headers=signup(client, "regular@example.com")).status_code == 403
    analyst = make_platform_user(client, db_session_factory, "platform_analyst", "an@example.com")
    assert client.get(f"{API}/admin/site/inquiries", headers=analyst).status_code == 403


def test_inquiry_validation_honeypot_and_rate_limit(client, db_session_factory):
    assert client.post(f"{API}/site/inquiries", json={**INQ, "email": "nope"}).status_code == 422
    support = make_platform_user(client, db_session_factory, "support_admin", "support@example.com")
    assert client.post(f"{API}/site/inquiries", json={**INQ, "website": "http://spam"}).status_code == 201  # looks accepted
    assert client.get(f"{API}/admin/site/inquiries", headers=support).json()["inquiries"] == []  # but nothing stored
    codes = [client.post(f"{API}/site/inquiries", json=INQ).status_code for _ in range(4)]
    assert codes == [201, 201, 429, 429]  # the honeypot request above used one of the 3 allowed per hour
