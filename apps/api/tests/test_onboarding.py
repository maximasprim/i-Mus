from tests.conftest import API, make_product, make_superadmin, make_tenant, set_plan, signup

PROFILE = {
    "business_type": "agriculture",
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "contact_email": "Farm@Example.com",
    "contact_phone": "0712 345 678",
    "county": "Nakuru",
    "town": "Naivasha",
    "tax_rate_bps": 1600,
}
HOST = {"X-Storefront-Host": "farm.shop.test"}


def _ready_store(client, h, slug="farm"):
    tid = make_tenant(client, h, slug)
    assert client.put(f"{API}/tenants/{tid}/onboarding/profile", json=PROFILE, headers=h).status_code == 200
    make_product(client, h, tid, slug="tomatoes", status="published")
    return tid


def test_fresh_tenant_is_not_ready(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    s = client.get(f"{API}/tenants/{tid}/onboarding", headers=h).json()
    done = {c["key"]: c["done"] for c in s["checklist"]}
    assert done == {"profile": False, "plan": True, "products": False, "approval": True}
    assert s["ready_to_publish"] is False and s["published"] is False and s["current_step"] == "profile"


def test_profile_is_normalised_and_validated(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    s = client.put(f"{API}/tenants/{tid}/onboarding/profile", json=PROFILE, headers=h)
    assert s.status_code == 200
    assert {c["key"]: c["done"] for c in s.json()["checklist"]}["profile"] is True

    for bad in ({"contact_phone": "12345"}, {"timezone": "Mars/Base"}, {"currency": "EUR"}, {"tax_rate_bps": 20000}):
        r = client.put(f"{API}/tenants/{tid}/onboarding/profile", json={**PROFILE, **bad}, headers=h)
        assert r.status_code == 422, bad


def test_resume_pointer_saved_and_validated(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    assert client.put(f"{API}/tenants/{tid}/onboarding/step", json={"step": "products"}, headers=h).json()["current_step"] == "products"
    assert client.get(f"{API}/tenants/{tid}/onboarding", headers=h).json()["current_step"] == "products"
    assert client.put(f"{API}/tenants/{tid}/onboarding/step", json={"step": "nonsense"}, headers=h).status_code == 422


def test_publish_blocked_until_ready_then_storefront_goes_live(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")

    r = client.post(f"{API}/tenants/{tid}/publish", headers=h)
    assert r.status_code == 409
    assert set(r.json()["error"]["detail"]["missing"]) == {"profile", "products"}
    assert client.get(f"{API}/storefront/products", headers=HOST).status_code == 404

    client.put(f"{API}/tenants/{tid}/onboarding/profile", json=PROFILE, headers=h)
    make_product(client, h, tid, slug="tomatoes", status="published")
    r = client.post(f"{API}/tenants/{tid}/publish", headers=h)
    assert r.status_code == 200 and r.json()["published"] is True

    page = client.get(f"{API}/storefront/products", headers=HOST)
    assert page.status_code == 200 and page.json()["total"] == 1

    client.post(f"{API}/tenants/{tid}/unpublish", headers=h)
    assert client.get(f"{API}/storefront/products", headers=HOST).status_code == 404


def test_draft_only_store_is_not_ready(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    client.put(f"{API}/tenants/{tid}/onboarding/profile", json=PROFILE, headers=h)
    make_product(client, h, tid, slug="draft-only")  # stays a draft
    assert client.post(f"{API}/tenants/{tid}/publish", headers=h).status_code == 409


def test_only_authorised_staff_can_change_onboarding(client, db_session_factory):
    owner = signup(client, "owner@example.com")
    staff = signup(client, "staff@example.com")
    outsider = signup(client, "out@example.com")
    tid = _ready_store(client, owner)
    set_plan(db_session_factory, tid, "growth")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "staff@example.com", "role_key": "catalog_manager"}, headers=owner)

    assert client.put(f"{API}/tenants/{tid}/onboarding/profile", json=PROFILE, headers=staff).status_code == 403
    assert client.post(f"{API}/tenants/{tid}/publish", headers=staff).status_code == 403
    assert client.get(f"{API}/tenants/{tid}/onboarding", headers=outsider).status_code == 404
    assert client.post(f"{API}/tenants/{tid}/publish", headers=outsider).status_code == 404


def test_suspended_store_cannot_be_reached_even_if_published(client, db_session_factory):
    owner = signup(client, "owner@example.com")
    root = make_superadmin(client, db_session_factory)
    tid = _ready_store(client, owner)
    client.post(f"{API}/tenants/{tid}/publish", headers=owner)
    assert client.get(f"{API}/storefront/products", headers=HOST).status_code == 200
    client.patch(f"{API}/admin/tenants/{tid}/status", json={"status": "suspended"}, headers=root)
    assert client.get(f"{API}/storefront/products", headers=HOST).status_code == 404


def test_choose_trial_plan_at_signup(client):
    h = signup(client, "o@example.com")
    r = client.post(f"{API}/tenants", json={"name": "Farm", "slug": "farm", "plan_code": "growth"}, headers=h)
    assert r.status_code == 201
    sub = client.get(f"{API}/tenants/{r.json()['id']}/subscription", headers=h).json()
    assert sub["plan_code"] == "growth" and sub["status"] == "trialing"


def test_paid_plan_without_trial_is_refused_and_creates_no_tenant(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    client.post(
        f"{API}/admin/plans",
        json={"code": "pro", "name": "Pro", "price_monthly_minor": 500000, "price_annual_minor": 5000000, "trial_days": 0},
        headers=root,
    )
    h = signup(client, "o@example.com")
    r = client.post(f"{API}/tenants", json={"name": "Farm", "slug": "farm", "plan_code": "pro"}, headers=h)
    assert r.status_code == 422
    assert client.get(f"{API}/tenants", headers=h).json() == []
    assert client.post(f"{API}/tenants", json={"name": "Farm", "slug": "farm", "plan_code": "nope"}, headers=h).status_code == 422
