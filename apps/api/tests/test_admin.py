from tests.conftest import API, make_platform_user, make_product, make_superadmin, make_tenant, publish_tenant, set_plan, signup


def _world(client, factory):
    """Three tenants: starter (suspended), growth trial, scale (paid, active)."""
    root = make_superadmin(client, factory)
    a = signup(client, "a@example.com")
    b = signup(client, "b@example.com")
    c = signup(client, "c@example.com")
    a_id = make_tenant(client, a, "alpha-farm", "Alpha Farm")
    b_id = make_tenant(client, b, "beta-shoes", "Beta Shoes")
    c_id = make_tenant(client, c, "gamma-tech", "Gamma Tech")
    set_plan(factory, b_id, "growth", "trialing")
    set_plan(factory, c_id, "scale", "active")
    make_product(client, a, a_id, slug="p1")
    make_product(client, a, a_id, slug="p2")
    publish_tenant(factory, c_id)
    client.patch(f"{API}/admin/tenants/{a_id}/status", json={"status": "suspended"}, headers=root)
    return root, {"a": a_id, "b": b_id, "c": c_id}


def test_admin_reads_require_a_platform_role(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    for path in ("/admin/tenants", f"/admin/tenants/{tid}", "/admin/dashboard", "/admin/audit"):
        assert client.get(f"{API}{path}", headers=h).status_code == 403, path
        assert client.get(f"{API}{path}").status_code == 401, path


def test_tenant_list_search_filter_and_counts(client, db_session_factory):
    root, ids = _world(client, db_session_factory)

    page = client.get(f"{API}/admin/tenants", headers=root).json()
    assert page["total"] == 3
    by_slug = {t["slug"]: t for t in page["items"]}
    assert by_slug["alpha-farm"]["product_count"] == 2 and by_slug["alpha-farm"]["status"] == "suspended"
    assert by_slug["beta-shoes"]["plan_code"] == "growth" and by_slug["beta-shoes"]["subscription_status"] == "trialing"
    assert by_slug["gamma-tech"]["published"] is True and by_slug["gamma-tech"]["member_count"] == 1

    assert [t["slug"] for t in client.get(f"{API}/admin/tenants?q=SHOES", headers=root).json()["items"]] == ["beta-shoes"]
    assert client.get(f"{API}/admin/tenants?status=suspended", headers=root).json()["total"] == 1
    assert client.get(f"{API}/admin/tenants?plan=scale", headers=root).json()["total"] == 1
    assert client.get(f"{API}/admin/tenants?limit=2", headers=root).json()["total"] == 3
    assert len(client.get(f"{API}/admin/tenants?limit=2&offset=2", headers=root).json()["items"]) == 1
    # SQL wildcards in the search box are treated literally
    assert client.get(f"{API}/admin/tenants?q=%25", headers=root).json()["total"] == 0
    assert client.get(f"{API}/admin/tenants?status=bogus", headers=root).status_code == 422


def test_tenant_detail(client, db_session_factory):
    root, ids = _world(client, db_session_factory)
    d = client.get(f"{API}/admin/tenants/{ids['a']}", headers=root).json()
    assert d["slug"] == "alpha-farm" and d["product_count"] == 2 and d["subscription"]["plan_code"] == "starter"
    assert {"tenant.created", "tenant.status_changed"} <= {e["action"] for e in d["recent_activity"]}
    assert client.get(f"{API}/admin/tenants/00000000-0000-0000-0000-000000000000", headers=root).status_code == 404


def test_dashboard_numbers_come_from_records(client, db_session_factory):
    root, _ = _world(client, db_session_factory)
    d = client.get(f"{API}/admin/dashboard", headers=root).json()
    assert d["tenants"]["total"] == 3
    assert d["tenants"]["by_status"] == {"active": 2, "suspended": 1}
    assert d["tenants"]["published"] == 1
    assert d["tenants"]["new_last_30_days"] == 3
    assert d["subscriptions"]["trialing"] == 1
    assert d["subscriptions"]["contracted_mrr_minor_by_currency"] == {"KES": 900000}  # only the active paid scale plan
    assert d["usage"] == {"users": 4, "products": 2}
    assert "gmv" in d["not_yet_available"] and "gmv" not in d["tenants"]


def test_empty_platform_dashboard_is_zeroes_not_errors(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    d = client.get(f"{API}/admin/dashboard", headers=root).json()
    assert d["tenants"]["total"] == 0 and d["subscriptions"]["contracted_mrr_minor_by_currency"] == {}


def test_read_only_analyst_can_read_but_not_change_or_see_audit(client, db_session_factory):
    root, ids = _world(client, db_session_factory)
    analyst = make_platform_user(client, db_session_factory, "platform_analyst", "analyst@example.com")
    assert client.get(f"{API}/admin/dashboard", headers=analyst).status_code == 200
    assert client.get(f"{API}/admin/tenants", headers=analyst).status_code == 200
    assert client.patch(f"{API}/admin/tenants/{ids['b']}/status", json={"status": "suspended"}, headers=analyst).status_code == 403
    assert client.put(f"{API}/admin/tenants/{ids['b']}/plan", json={"plan_code": "scale"}, headers=analyst).status_code == 403
    assert client.get(f"{API}/admin/audit", headers=analyst).status_code == 403


def test_audit_trail_filters_for_security_auditor(client, db_session_factory):
    root, ids = _world(client, db_session_factory)
    auditor = make_platform_user(client, db_session_factory, "security_auditor", "auditor@example.com")
    r = client.get(f"{API}/admin/audit?tenant_id={ids['a']}&action=tenant.status_changed", headers=auditor).json()
    assert r["total"] == 1 and r["items"][0]["meta"] == {"from": "active", "to": "suspended"}
    assert client.get(f"{API}/admin/audit?limit=1", headers=auditor).json()["total"] > 1
    assert client.get(f"{API}/admin/audit?limit=500", headers=auditor).status_code == 422


def test_me_reports_platform_role_only_for_staff(client, db_session_factory):
    plain = signup(client, "plain@example.com")
    staff = make_platform_user(client, db_session_factory, "security_auditor", "staff@example.com")
    assert client.get(f"{API}/auth/me", headers=plain).json()["platform_role"] is None
    assert client.get(f"{API}/auth/me", headers=staff).json()["platform_role"] == "security_auditor"
