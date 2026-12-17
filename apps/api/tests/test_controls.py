"""Platform settings, feature flags, maintenance mode and platform analytics. Written without a database to run them on."""
import uuid

import pytest

from app.core.ratelimit import limiter
from tests.conftest import API, make_platform_user, make_superadmin, make_tenant, signup
from tests.test_analytics import ledger, place, shop, today_noon

S = f"{API}/admin/settings"
F = f"{API}/admin/flags"


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


def test_status_is_public_and_has_defaults(client):
    r = client.get(f"{API}/platform/status")
    assert r.status_code == 200
    assert r.json() == {"maintenance": {"on": False, "message": ""}, "announcement": None, "signups_open": True, "currencies": ["KES"], "default_currency": "KES"}


def test_only_the_superadmin_changes_settings(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    ops = make_platform_user(client, db_session_factory, "platform_ops", "ops@example.com")
    plain = signup(client, "plain@example.com")
    body = {"enabled": True, "message": "Back at 6pm"}
    assert client.put(f"{S}/maintenance", json=body, headers=ops).status_code == 403
    assert client.put(f"{S}/maintenance", json=body, headers=plain).status_code == 403
    assert client.put(f"{S}/maintenance", json=body, headers=root).status_code == 200
    assert client.get(S, headers=ops).json()["settings"]["maintenance"]["enabled"] is True  # any staff may read
    assert client.get(S, headers=plain).status_code == 403
    assert client.put(f"{S}/nope", json={}, headers=root).status_code == 404
    assert client.put(f"{S}/maintenance", json={"enabled": "yes"}, headers=root).status_code == 422


def test_maintenance_pauses_checkout_but_not_browsing_or_staff(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    root = make_superadmin(client, db_session_factory)
    client.put(f"{S}/maintenance", json={"enabled": True, "message": "Back at 6pm"}, headers=root)
    r = client.post(f"{API}/storefront/checkout", headers={"X-Storefront-Host": "farm.shop.test"}, json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "W", "customer_phone": "0712345678", "delivery": {"method": "pickup"}})
    assert r.status_code == 503 and r.json()["error"]["detail"] == "Back at 6pm"
    assert client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": "farm.shop.test"}).status_code == 200
    assert client.get(f"{API}/tenants/{tid}/orders", headers=owner).status_code == 200
    assert client.get(f"{API}/platform/status").json()["maintenance"] == {"on": True, "message": "Back at 6pm"}
    client.put(f"{S}/maintenance", json={"enabled": False}, headers=root)
    place(client)  # works again


def test_pausing_signups(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    client.put(f"{S}/signups_open", json={"open": False}, headers=root)
    r = client.post(f"{API}/auth/register", json={"email": "new@example.com", "password": "correct-horse-battery", "full_name": "New"})
    assert r.status_code == 403
    assert client.post(f"{API}/auth/login", json={"email": "root@example.com", "password": "correct-horse-battery"}).status_code in (200, 401, 422)  # signing in is never blocked
    client.put(f"{S}/signups_open", json={"open": True}, headers=root)
    assert client.post(f"{API}/auth/register", json={"email": "new@example.com", "password": "correct-horse-battery", "full_name": "New"}).status_code == 201


def test_announcement_shows_until_it_expires(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    assert client.put(f"{S}/announcement", json={"active": True, "text": "Planned work Sunday", "level": "warning", "until": "2999-01-01"}, headers=root).status_code == 200
    assert client.get(f"{API}/platform/status").json()["announcement"] == {"level": "warning", "text": "Planned work Sunday"}
    client.put(f"{S}/announcement", json={"active": True, "text": "Old news", "until": "2000-01-01"}, headers=root)
    assert client.get(f"{API}/platform/status").json()["announcement"] is None


def test_setting_changes_are_audited(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    client.put(f"{S}/currencies", json={"supported": ["KES", "USD"], "default": "KES"}, headers=root)
    events = client.get(f"{API}/admin/audit", headers=root).json()
    assert "platform.setting_changed" in str(events)


def test_flag_lifecycle_and_evaluation(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner, tid = shop(client, db_session_factory)
    other = signup(client, "o2@example.com")
    tid2 = make_tenant(client, other, "other")
    assert client.put(f"{F}/Bad Key", json={}, headers=root).status_code in (404, 422)
    assert client.put(f"{F}/new_checkout", json={"enabled": True, "rollout_pct": 101}, headers=root).status_code == 422
    r = client.put(f"{F}/new_checkout", json={"description": "New checkout", "enabled": True, "rollout_pct": 0, "allow_tenants": [tid], "deny_tenants": [tid2]}, headers=root)
    assert r.status_code == 200 and r.json()["allow_tenants"] == [tid]
    assert client.get(f"{API}/admin/tenants/{tid}/flags", headers=root).json()["flags"] == {"new_checkout": True}
    assert client.get(f"{API}/admin/tenants/{tid2}/flags", headers=root).json()["flags"] == {"new_checkout": False}
    client.put(f"{F}/new_checkout", json={"enabled": False, "rollout_pct": 100, "allow_tenants": [tid]}, headers=root)  # kill switch
    assert client.get(f"{API}/admin/tenants/{tid}/flags", headers=root).json()["flags"] == {"new_checkout": False}
    assert [f["key"] for f in client.get(F, headers=root).json()["flags"]] == ["new_checkout"]
    assert client.delete(f"{F}/new_checkout", headers=root).status_code == 204
    assert client.delete(f"{F}/new_checkout", headers=root).status_code == 404
    assert client.get(f"{API}/admin/tenants/{uuid.uuid4()}/flags", headers=root).status_code == 404


def test_flag_service_helpers(client, db_session_factory):
    from app.controls import service

    root = make_superadmin(client, db_session_factory)
    owner, tid = shop(client, db_session_factory)
    client.put(f"{F}/everyone", json={"enabled": True, "rollout_pct": 100}, headers=root)
    with db_session_factory() as db:
        assert service.enabled_for(db, "everyone", uuid.UUID(tid)) is True
        assert service.enabled_for(db, "missing", uuid.UUID(tid)) is False


def test_platform_analytics_keeps_three_kinds_of_money_apart(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner, tid = shop(client, db_session_factory)
    o = place(client)
    ledger(db_session_factory, tid, o["order_number"], "sale", 15000, today_noon(), "AAA0000001")
    ledger(db_session_factory, tid, o["order_number"], "refund", -5000, today_noon(), "RRR0000001")
    from app.billing.models import Invoice, Plan
    from app.core.db import utcnow

    with db_session_factory() as db:
        plan = db.query(Plan).first()
        if plan is not None:
            db.add(Invoice(tenant_id=uuid.UUID(tid), plan_id=plan.id, cycle="monthly", amount_minor=99900, currency="KES", status="paid", paid_at=utcnow()))
            db.commit()
    a = client.get(f"{API}/admin/analytics", headers=root)
    assert a.status_code == 200, a.text
    j = a.json()
    assert j["shop_sales"]["sales_minor_by_currency"] == {"KES": 15000} and j["shop_sales"]["refunds_minor_by_currency"] == {"KES": 5000}
    assert set(j) >= {"saas_revenue", "shop_sales", "marketplace_seller_funds", "subscriptions", "ai", "shops"}
    assert "platform's own revenue" in j["saas_revenue"]["what"] and "Not the platform's revenue" in j["shop_sales"]["what"]
    if "KES" in j["saas_revenue"]["collected_minor_by_currency"]:
        assert j["saas_revenue"]["collected_minor_by_currency"]["KES"] == 99900  # plan payment is not mixed into shop sales
    assert j["shop_sales"]["shops_with_sales"] == 1
    assert client.get(f"{API}/admin/analytics", params={"from": "bad"}, headers=root).status_code == 422
    assert client.get(f"{API}/admin/analytics", headers=owner).status_code == 403


def test_tls_ask_only_for_known_hosts_and_only_with_the_key(client, db_session_factory, monkeypatch):
    from app.core import config
    from app.tenancy.models import TenantDomain
    from app.core.db import utcnow

    owner, tid = shop(client, db_session_factory)
    ask = f"{API}/internal/tls-ask"
    base = config.get_settings().platform_domain
    assert client.get(ask, params={"domain": f"farm.{base}", "key": "k"}).status_code == 404       # off until a secret is set
    monkeypatch.setenv("TLS_ASK_SECRET", "s3cret-value")
    config.get_settings.cache_clear()
    try:
        assert client.get(ask, params={"domain": f"farm.{base}", "key": "wrong"}).status_code == 404
        assert client.get(ask, params={"domain": f"farm.{base}", "key": "s3cret-value"}).status_code == 200      # a live shop's subdomain
        assert client.get(ask, params={"domain": f"nobody.{base}", "key": "s3cret-value"}).status_code == 404
        assert client.get(ask, params={"domain": f"a.b.{base}", "key": "s3cret-value"}).status_code == 404      # one level only
        assert client.get(ask, params={"domain": "shop.example.co.ke", "key": "s3cret-value"}).status_code == 404  # custom domain not added
        with db_session_factory() as db:
            db.add(TenantDomain(tenant_id=uuid.UUID(tid), domain="shop.example.co.ke", verification_token="t" * 32))
            db.commit()
        assert client.get(ask, params={"domain": "shop.example.co.ke", "key": "s3cret-value"}).status_code == 404  # added but not verified
        with db_session_factory() as db:
            d = db.query(TenantDomain).first()
            d.verified_at = utcnow()
            db.commit()
        assert client.get(ask, params={"domain": "SHOP.example.co.ke.", "key": "s3cret-value"}).status_code == 200
    finally:
        monkeypatch.delenv("TLS_ASK_SECRET")
        config.get_settings.cache_clear()
