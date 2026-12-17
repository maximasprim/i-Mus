"""Automatic seller payouts by M-Pesa B2C, against a fake Daraja. Written, not run."""
import uuid

import pytest

from app.core.config import get_settings
from app.main import app
from app.marketplace.models import PayoutDisbursement, Vendor
from app.payments.daraja import DarajaError, get_daraja
from app.tenancy.models import Tenant
from tests.conftest import API, SECRET, make_product
from tests.test_marketplace import _period, _seed_sale, approved_vendor, checkout, market


class FakeB2C:
    def __init__(self):
        self.configured = True
        self.b2c_configured = True
        self.calls: list[dict] = []
        self.error: DarajaError | None = None

    def b2c_pay(self, **kw):
        if self.error:
            raise self.error
        self.calls.append(kw)
        return {"conversation_id": f"AG_{len(self.calls)}"}


@pytest.fixture()
def b2c(client, monkeypatch):
    fake = FakeB2C()
    app.dependency_overrides[get_daraja] = lambda: fake
    patched = get_settings().model_copy(update={"mpesa_callback_secret": SECRET, "mpesa_callback_base_url": "https://api.test"})
    monkeypatch.setattr("app.marketplace.b2c.get_settings", lambda: patched)
    yield fake


def owed_payout(client, factory, slug="mall"):
    owner, tid = market(client, factory, slug=slug)
    vid = approved_vendor(client, owner, tid, shop=slug)
    with factory() as db:
        v = db.get(Vendor, uuid.UUID(vid))
        v.contact_phone = "0712345678"
        t = db.get(Tenant, uuid.UUID(tid))
        t.settings = {**(t.settings or {}), "b2c_enabled": True}
        db.commit()
    make_product(client, owner, tid, "tomatoes", status="published", vendor_id=vid, price_minor=10000)
    assert checkout(client, slug=slug).status_code == 201
    oid = client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"][0]["id"]
    _seed_sale(factory, tid, oid, 10000, days_ago=3)
    _seed_sale(factory, tid, oid, -2000, days_ago=2, kind="refund")
    pid = client.post(f"{API}/tenants/{tid}/vendors/payouts", json={"vendor_id": vid, **_period()}, headers=owner).json()["id"]
    return owner, tid, pid


def url(tid, pid, tail="send-mpesa"):
    return f"{API}/tenants/{tid}/vendors/payouts/{pid}/{tail}"


def result_body(oid, code=0, amount=72, receipt="SJK4H2L9QX"):
    params = [{"Key": "TransactionAmount", "Value": amount}, {"Key": "TransactionReceipt", "Value": receipt}] if code == 0 else []
    return {"Result": {"ResultCode": code, "ResultDesc": "x", "OriginatorConversationID": oid, "ConversationID": "c", "ResultParameters": {"ResultParameter": params}}}


def cb_secret(tid):
    from app.payments.callback_auth import tenant_secret
    return tenant_secret(SECRET + ":b2c", uuid.UUID(tid))


def only_disbursement(factory):
    with factory() as db:
        return db.query(PayoutDisbursement).one()


def test_send_then_success_callback_marks_paid(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory)
    r = client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner)
    assert r.status_code == 202, r.text
    assert b2c.calls[0]["amount_kes"] == 72 and b2c.calls[0]["phone"] == "254712345678"
    d = only_disbursement(db_session_factory)
    cb = f"{API}/payments/mpesa/b2c/result/{tid}/{cb_secret(tid)}"
    assert client.post(cb, json=result_body(d.originator_id)).status_code == 200
    got = client.get(f"{API}/tenants/{tid}/vendors/payouts", headers=owner).json()["payouts"][0]
    assert got["status"] == "paid" and got["reference"] == "SJK4H2L9QX"
    # a repeated callback changes nothing
    assert client.post(cb, json=result_body(d.originator_id, code=2001)).status_code == 200
    assert only_disbursement(db_session_factory).status == "succeeded"


def test_wrong_confirmation_and_second_send_are_refused(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory, slug="mall3")
    assert client.post(url(tid, pid), json={"confirm_net_minor": 100}, headers=owner).status_code == 422
    assert not b2c.calls
    assert client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner).status_code == 202
    assert client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner).status_code == 422
    assert len(b2c.calls) == 1
    # while a payment is in progress the payout cannot be cancelled or marked paid by hand
    assert client.post(url(tid, pid, "cancel"), headers=owner).status_code == 409
    assert client.post(url(tid, pid, "paid"), json={"reference": "SJK4H2L9QX"}, headers=owner).status_code == 409


def test_refusal_from_safaricom_allows_a_retry(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory, slug="mall4")
    b2c.error = DarajaError("Invalid initiator", definite=True)
    assert client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner).status_code == 502
    b2c.error = None
    assert client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner).status_code == 202


def test_unclear_outcome_blocks_retry_until_settled_by_hand(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory, slug="mall5")
    b2c.error = DarajaError("timeout", definite=False)
    assert client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner).status_code == 202
    d = only_disbursement(db_session_factory)
    assert d.status == "unknown"
    b2c.error = None
    assert client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner).status_code == 422
    r = client.post(f"{API}/tenants/{tid}/vendors/disbursements/{d.id}/resolve", json={"outcome": "paid", "reference": "SJK4H2L9QX"}, headers=owner)
    assert r.status_code == 200 and r.json()["status"] == "succeeded"
    assert client.get(f"{API}/tenants/{tid}/vendors/payouts", headers=owner).json()["payouts"][0]["status"] == "paid"


def test_mismatched_result_goes_to_review_not_paid(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory, slug="mall6")
    client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner)
    d = only_disbursement(db_session_factory)
    client.post(f"{API}/payments/mpesa/b2c/result/{tid}/{cb_secret(tid)}", json=result_body(d.originator_id, amount=99))
    assert only_disbursement(db_session_factory).status == "needs_review"
    assert client.get(f"{API}/tenants/{tid}/vendors/payouts", headers=owner).json()["payouts"][0]["status"] == "pending"


def test_callbacks_need_the_secret(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory, slug="mall7")
    assert client.post(f"{API}/payments/mpesa/b2c/result/{tid}/wrong", json={}).status_code == 404
    assert client.post(f"{API}/payments/mpesa/b2c/timeout/{tid}/wrong", json={}).status_code == 404


def test_timeout_callback_marks_unknown(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory, slug="mall8")
    client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner)
    d = only_disbursement(db_session_factory)
    assert client.post(f"{API}/payments/mpesa/b2c/timeout/{tid}/{cb_secret(tid)}", json=result_body(d.originator_id)).status_code == 200
    assert only_disbursement(db_session_factory).status == "unknown"


def test_shop_must_be_switched_on(client, db_session_factory, b2c):
    owner, tid, pid = owed_payout(client, db_session_factory, slug="mall9")
    with db_session_factory() as db:
        t = db.get(Tenant, uuid.UUID(tid))
        t.settings = {**t.settings, "b2c_enabled": False}
        db.commit()
    assert client.post(url(tid, pid), json={"confirm_net_minor": 7200}, headers=owner).status_code == 409
    assert not b2c.calls
