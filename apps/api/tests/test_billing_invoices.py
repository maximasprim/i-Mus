"""Tenant approval, subscription invoices paid by M-Pesa, trial expiry and reminders. Written without being able to run them."""
from datetime import timedelta

import pytest

from app.billing import invoicing
from app.billing.models import Invoice, Subscription
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.ratelimit import limiter
from app.notifications.models import EmailOutbox
from app.payments.callback_auth import tenant_secret
from tests.conftest import API, SECRET, make_platform_user, make_product, make_superadmin, set_plan, signup
from tests.test_onboarding import PROFILE


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


def shop(client, slug="farm", email="owner@example.com", plan_code=None):
    owner = signup(client, email)
    body = {"name": slug.title(), "slug": slug, **({"plan_code": plan_code} if plan_code else {})}
    r = client.post(f"{API}/tenants", json=body, headers=owner)
    assert r.status_code == 201, r.text
    return owner, r.json()["id"]


def invoice(client, owner, tid, plan="growth", cycle="monthly"):
    return client.post(f"{API}/tenants/{tid}/billing/invoices", json={"plan_code": plan, "cycle": cycle}, headers=owner)


def pay(client, owner, tid, iid, phone="0712345678"):
    return client.post(f"{API}/tenants/{tid}/billing/invoices/{iid}/pay", json={"phone": phone}, headers=owner)


def cb(client, checkout_id="ws_CO_1", code=0, amount=2500, receipt="INV1234567", secret=None):
    secret = secret if secret is not None else tenant_secret(SECRET, "platform-billing")
    stk = {"MerchantRequestID": "m-1", "CheckoutRequestID": checkout_id, "ResultCode": code, "ResultDesc": "done"}
    if code == 0:
        stk["CallbackMetadata"] = {"Item": [{"Name": "Amount", "Value": amount}, {"Name": "MpesaReceiptNumber", "Value": receipt}]}
    return client.post(f"{API}/billing/mpesa/callback/{secret}", json={"Body": {"stkCallback": stk}})


def sub_of(client, owner, tid):
    return client.get(f"{API}/tenants/{tid}/subscription", headers=owner).json()


def paid_growth(client, daraja):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    assert pay(client, owner, tid, iid).status_code == 202
    assert cb(client).status_code == 200
    return owner, tid, iid


# ---------- invoices ----------

def test_invoice_amount_comes_from_the_plan(client):
    owner, tid = shop(client)
    r = invoice(client, owner, tid)
    assert r.status_code == 201 and r.json()["amount_minor"] == 250000 and r.json()["status"] == "open"
    assert invoice(client, owner, tid, cycle="annual").json()["amount_minor"] == 2500000


def test_invoice_refusals(client):
    owner, tid = shop(client)
    assert invoice(client, owner, tid, plan="starter").status_code == 422  # free
    assert invoice(client, owner, tid, plan="nonsense").status_code == 422
    assert client.post(f"{API}/tenants/{tid}/billing/invoices", json={"plan_code": "growth", "cycle": "weekly"}, headers=owner).status_code == 422
    assert client.post(f"{API}/tenants/{tid}/billing/invoices", json={"plan_code": "growth", "amount_minor": 1}, headers=owner).status_code == 422


def test_a_new_choice_replaces_the_unpaid_invoice(client):
    owner, tid = shop(client)
    first = invoice(client, owner, tid).json()["id"]
    second = invoice(client, owner, tid, plan="scale").json()
    listed = {i["id"]: i["status"] for i in client.get(f"{API}/tenants/{tid}/billing/invoices", headers=owner).json()}
    assert listed[first] == "void" and listed[second["id"]] == "open"


def test_only_owners_and_admins_manage_billing(client, db_session_factory):
    owner, tid = shop(client)
    set_plan(db_session_factory, tid, "growth")  # the free plan has room for the owner only
    acct = signup(client, "acct@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "acct@example.com", "role_key": "accountant"}, headers=owner)
    assert invoice(client, acct, tid).status_code == 403
    assert client.get(f"{API}/tenants/{tid}/billing/invoices", headers=acct).status_code == 200  # may read
    assert invoice(client, signup(client, "x@example.com"), tid).status_code == 404


def test_invoices_are_private_to_their_store(client):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    other, other_tid = shop(client, slug="shoes", email="other@example.com")
    assert pay(client, other, other_tid, iid).status_code == 404
    assert client.get(f"{API}/tenants/{other_tid}/billing/invoices", headers=other).json() == []


# ---------- paying ----------

def test_paying_activates_the_plan(client, daraja):
    owner, tid, iid = paid_growth(client, daraja)
    assert daraja.calls[0]["amount_kes"] == 2500 and daraja.calls[0]["callback_url"].endswith(f"/api/v1/billing/mpesa/callback/{tenant_secret(SECRET, 'platform-billing')}")
    s = sub_of(client, owner, tid)
    assert s["plan_code"] == "growth" and s["status"] == "active" and s["features"].get("custom_domain") is True
    assert s["trial_ends_at"] is None and s["current_period_end"] is not None
    inv = client.get(f"{API}/tenants/{tid}/billing/invoices", headers=owner).json()[0]
    assert inv["status"] == "paid" and inv["mpesa_receipt"] == "INV1234567"


def test_repeated_callback_changes_nothing(client, daraja):
    owner, tid, iid = paid_growth(client, daraja)
    end = sub_of(client, owner, tid)["current_period_end"]
    assert cb(client).status_code == 200
    assert sub_of(client, owner, tid)["current_period_end"] == end


def test_second_payment_adds_time(client, daraja):
    owner, tid, _ = paid_growth(client, daraja)
    first_end = sub_of(client, owner, tid)["current_period_end"]
    iid = invoice(client, owner, tid).json()["id"]
    pay(client, owner, tid, iid)
    cb(client, checkout_id="ws_CO_2", receipt="INV7654321")
    assert sub_of(client, owner, tid)["current_period_end"] > first_end


def test_failed_prompt_reopens_the_invoice(client, daraja):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    pay(client, owner, tid, iid)
    assert cb(client, code=1032).status_code == 200
    assert client.get(f"{API}/tenants/{tid}/billing/invoices", headers=owner).json()[0]["status"] == "open"
    assert pay(client, owner, tid, iid).status_code == 202  # try again
    assert sub_of(client, owner, tid)["plan_code"] == "starter"


def test_unfinished_payment_blocks_a_new_invoice(client, daraja):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    pay(client, owner, tid, iid)
    assert invoice(client, owner, tid).status_code == 409
    assert pay(client, owner, tid, iid).status_code == 409  # already pending


def test_wrong_amount_is_held_for_review_and_staff_settle_it(client, daraja, db_session_factory):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    pay(client, owner, tid, iid)
    cb(client, amount=2400)
    assert sub_of(client, owner, tid)["plan_code"] == "starter"
    assert client.get(f"{API}/tenants/{tid}/billing/invoices", headers=owner).json()[0]["status"] == "review"
    billing = make_platform_user(client, db_session_factory, "billing_admin", "bill@example.com")
    listed = client.get(f"{API}/admin/invoices", params={"status": "review"}, headers=billing).json()
    assert [i["id"] for i in listed] == [iid]
    assert client.post(f"{API}/admin/invoices/{iid}/resolve", json={"action": "confirm"}, headers=billing).status_code == 422
    r = client.post(f"{API}/admin/invoices/{iid}/resolve", json={"action": "confirm", "receipt": "stm0000001"}, headers=billing)
    assert r.status_code == 200 and r.json() == {"outcome": "confirmed", "status": "paid"}
    assert sub_of(client, owner, tid)["plan_code"] == "growth"
    assert client.post(f"{API}/admin/invoices/{iid}/resolve", json={"action": "reject"}, headers=billing).status_code == 409


def test_rejecting_a_held_invoice_reopens_it(client, daraja, db_session_factory):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    pay(client, owner, tid, iid)
    cb(client, amount=1)
    billing = make_superadmin(client, db_session_factory)
    assert client.post(f"{API}/admin/invoices/{iid}/resolve", json={"action": "reject"}, headers=billing).json()["status"] == "open"


def test_a_reused_receipt_is_held_not_trusted(client, daraja):
    a_owner, a_tid, _ = paid_growth(client, daraja)
    b_owner, b_tid = shop(client, slug="shoes", email="b@example.com")
    iid = invoice(client, b_owner, b_tid).json()["id"]
    pay(client, b_owner, b_tid, iid)
    cb(client, checkout_id="ws_CO_2", receipt="INV1234567")  # same code as the first payment
    assert sub_of(client, b_owner, b_tid)["plan_code"] == "starter"
    assert client.get(f"{API}/tenants/{b_tid}/billing/invoices", headers=b_owner).json()[0]["status"] == "review"


def test_callback_needs_the_secret(client, daraja):
    assert cb(client, secret="wrong").status_code == 404


def test_only_billing_staff_can_list_or_resolve_invoices(client, daraja, db_session_factory):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    assert client.get(f"{API}/admin/invoices", headers=owner).status_code == 403
    analyst = make_platform_user(client, db_session_factory, "platform_analyst", "an@example.com")
    assert client.post(f"{API}/admin/invoices/{iid}/resolve", json={"action": "reject"}, headers=analyst).status_code == 403


def test_worker_checks_prompts_that_never_got_a_callback(client, daraja, db_session_factory):
    owner, tid = shop(client)
    iid = invoice(client, owner, tid).json()["id"]
    pay(client, owner, tid, iid)
    later = utcnow() + timedelta(minutes=5)
    daraja.query_result = {"result_code": 1032, "result_desc": "Cancelled"}
    with db_session_factory() as db:
        assert invoicing.reconcile_pending(db, daraja, now=later) == {"reopened": 1, "review": 0, "waiting": 0}
        db.commit()
    pay(client, owner, tid, iid)
    daraja.query_result = {"result_code": 0, "result_desc": "Success"}
    with db_session_factory() as db:
        assert invoicing.reconcile_pending(db, daraja, now=utcnow() + timedelta(minutes=5))["review"] == 1
        db.commit()
    assert client.get(f"{API}/tenants/{tid}/billing/invoices", headers=owner).json()[0]["status"] == "review"


# ---------- trial expiry, grace, cancellation and reminders ----------

def lifecycle(factory, days: float):
    with factory() as db:
        out = invoicing.run_lifecycle(db, now=utcnow() + timedelta(days=days))
        db.commit()
    return out


def mails(factory, to="owner@example.com"):
    with factory() as db:
        return [m for m in db.query(EmailOutbox).order_by(EmailOutbox.created_at).all() if m.to_email == to and "Welcome" not in m.body and "confirm your email" not in m.body]


def test_trial_runs_out_into_grace_then_cancellation(client, db_session_factory):
    owner, tid = shop(client, plan_code="growth")
    assert sub_of(client, owner, tid)["status"] == "trialing"
    assert lifecycle(db_session_factory, 5)["past_due"] == 0
    assert sub_of(client, owner, tid)["status"] == "trialing"
    assert lifecycle(db_session_factory, 15)["past_due"] == 1
    assert sub_of(client, owner, tid)["status"] == "past_due"
    assert sub_of(client, owner, tid)["limits"]["max_products"] == 1000  # still works during grace
    assert lifecycle(db_session_factory, 22)["cancelled"] == 1
    s = sub_of(client, owner, tid)
    assert s["status"] == "cancelled" and s["limits"]["max_products"] == 0
    assert any("cancelled" in m.subject.lower() for m in mails(db_session_factory))


def test_paying_during_grace_restores_the_store(client, daraja, db_session_factory):
    owner, tid = shop(client, plan_code="growth")
    lifecycle(db_session_factory, 15)
    assert sub_of(client, owner, tid)["status"] == "past_due"
    iid = invoice(client, owner, tid).json()["id"]
    pay(client, owner, tid, iid)
    cb(client)
    assert sub_of(client, owner, tid)["status"] == "active"
    assert lifecycle(db_session_factory, 16)["past_due"] == 0


def test_each_reminder_is_sent_once(client, db_session_factory):
    owner, tid = shop(client, plan_code="growth")  # trial: 14 days
    assert lifecycle(db_session_factory, 3)["reminders"] == 0
    assert lifecycle(db_session_factory, 8)["reminders"] == 1  # 7 days before
    assert lifecycle(db_session_factory, 8)["reminders"] == 0  # same moment: nothing new
    assert lifecycle(db_session_factory, 11.5)["reminders"] == 1  # 3 days before
    subjects = [m.subject for m in mails(db_session_factory)]
    assert len(subjects) == 2 and "7 days" in subjects[0] and "3 days" in subjects[1]


def test_free_plans_get_no_reminders_and_never_lapse(client, db_session_factory):
    owner, tid = shop(client)
    out = lifecycle(db_session_factory, 400)
    assert out == {"past_due": 0, "cancelled": 0, "reminders": 0}
    assert sub_of(client, owner, tid)["status"] == "active"


def test_worker_pass_runs_the_billing_jobs(client, daraja, db_session_factory):
    from app.worker.jobs import run_once
    from tests.conftest import FakeDaraja

    shop(client, plan_code="growth")
    result = run_once(db_session_factory, FakeDaraja(), now=utcnow() + timedelta(days=15))
    assert result["subscriptions_changed"] == 1 and result["tenant_errors"] == 0
    with db_session_factory() as db:
        assert db.query(Subscription).filter(Subscription.status == "past_due").count() == 1
        assert db.query(Invoice).count() == 0


# ---------- approval ----------

@pytest.fixture()
def approval_required(monkeypatch):
    patched = get_settings().model_copy(update={"require_tenant_approval": True})
    monkeypatch.setattr("app.tenancy.routes.get_settings", lambda: patched)
    monkeypatch.setattr("app.tenancy.onboarding.get_settings", lambda: patched)


def ready(client, owner, tid):
    assert client.put(f"{API}/tenants/{tid}/onboarding/profile", json=PROFILE, headers=owner).status_code == 200
    make_product(client, owner, tid, slug="tomatoes", status="published")


def test_stores_are_approved_automatically_unless_approval_is_required(client):
    owner, tid = shop(client)
    done = {c["key"]: c["done"] for c in client.get(f"{API}/tenants/{tid}/onboarding", headers=owner).json()["checklist"]}
    assert done["approval"] is True


def test_publishing_waits_for_approval_when_required(client, approval_required, db_session_factory):
    owner, tid = shop(client)
    ready(client, owner, tid)
    r = client.post(f"{API}/tenants/{tid}/publish", headers=owner)
    assert r.status_code == 409 and r.json()["error"]["detail"]["missing"] == ["approval"]
    ops = make_platform_user(client, db_session_factory, "platform_ops", "ops@example.com")
    assert client.post(f"{API}/admin/tenants/{tid}/approve", headers=ops).json() == {"id": tid, "approved": True}
    assert client.post(f"{API}/tenants/{tid}/publish", headers=owner).status_code == 200
    assert client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": "farm.shop.test"}).status_code == 200


def test_revoking_approval_takes_the_store_offline(client, approval_required, db_session_factory):
    owner, tid = shop(client)
    ready(client, owner, tid)
    ops = make_platform_user(client, db_session_factory, "platform_ops", "ops@example.com")
    client.post(f"{API}/admin/tenants/{tid}/approve", headers=ops)
    client.post(f"{API}/tenants/{tid}/publish", headers=owner)
    assert client.post(f"{API}/admin/tenants/{tid}/revoke-approval", headers=ops).json()["approved"] is False
    assert client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": "farm.shop.test"}).status_code == 404
    assert client.post(f"{API}/tenants/{tid}/publish", headers=owner).status_code == 409


def test_only_platform_ops_can_approve(client, approval_required, db_session_factory):
    owner, tid = shop(client)
    assert client.post(f"{API}/admin/tenants/{tid}/approve", headers=owner).status_code == 403
    analyst = make_platform_user(client, db_session_factory, "platform_analyst", "an@example.com")
    assert client.post(f"{API}/admin/tenants/{tid}/approve", headers=analyst).status_code == 403
    assert client.post(f"{API}/admin/tenants/{'0' * 8}-0000-0000-0000-{'0' * 12}/approve", headers=make_superadmin(client, db_session_factory)).status_code == 404
