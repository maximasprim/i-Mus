"""Platform operations summary: superadmin and platform_ops only, aggregate data only. Written without being able to run
them (see docs/status.md)."""
from tests.conftest import API, make_platform_user, make_superadmin, make_tenant, signup


def get(client, headers):
    return client.get(f"{API}/admin/ops/summary", headers=headers)


def test_superadmin_sees_summary_and_it_is_not_ai(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    r = get(client, root)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["uses_ai"] is False and "headline" in b and b["shops"]["total"] == 0


def test_platform_ops_role_allowed_others_refused(client, db_session_factory):
    ops = make_platform_user(client, db_session_factory, "platform_ops", "ops@example.com")
    assert get(client, ops).status_code == 200
    for role in ("billing_admin", "support_admin", "platform_analyst", "security_auditor"):
        h = make_platform_user(client, db_session_factory, role, f"{role}@example.com")
        assert get(client, h).status_code == 403, role


def test_shop_owner_and_anonymous_refused(client):
    owner = signup(client, "owner@example.com")
    make_tenant(client, owner, "farm")
    assert get(client, owner).status_code == 403
    assert client.get(f"{API}/admin/ops/summary").status_code in (401, 403)


def test_counts_shops_and_carries_no_personal_data(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner = signup(client, "owner@example.com")
    make_tenant(client, owner, "farm", name="Farm Fresh")
    b = get(client, root).json()
    assert b["shops"]["total"] == 1
    assert "owner@example.com" not in str(b)


def test_failed_email_is_reported(client, db_session_factory):
    from app.notifications.models import EmailOutbox

    root = make_superadmin(client, db_session_factory)
    with db_session_factory() as db:
        db.add(EmailOutbox(to_email="x@example.com", subject="s", body="b", status="failed", attempts=5, last_error="boom"))
        db.commit()
    b = get(client, root).json()
    assert any(f["id"] == "email_failed" for f in b["findings"])
    assert "x@example.com" not in str(b) and "boom" not in str(b)
