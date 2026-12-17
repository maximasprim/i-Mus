"""M-Pesa STK Push flow against a fake Daraja client. Written without being able to run them.

Real Safaricom behaviour (callback shape, timing, sandbox quirks) is only confirmed once someone runs the
sandbox with real credentials; these tests pin OUR handling of the documented shapes."""
import uuid

from app.payments.callback_auth import tenant_secret
from tests.conftest import API, SECRET
from tests.test_orders_inventory import checkout, first_order, host, store


def place(client, factory, **store_kw):
    owner, tid, _ = store(client, factory, stock=None, **store_kw)
    placed = checkout(client).json()
    return owner, tid, placed, {**host("farm"), "X-Order-Token": placed["tracking_token"]}


def pay(client, placed, headers, **body):
    return client.post(f"{API}/storefront/orders/{placed['order_number']}/pay", json=body, headers=headers)


def cb(client, tid, checkout_id="ws_CO_1", code=0, amount=150, receipt="QGR7ABC123", secret=None):
    secret = secret if secret is not None else tenant_secret(SECRET, tid)
    stk = {"MerchantRequestID": "m-1", "CheckoutRequestID": checkout_id, "ResultCode": code, "ResultDesc": "done"}
    if code == 0:
        stk["CallbackMetadata"] = {"Item": [
            {"Name": "Amount", "Value": amount}, {"Name": "MpesaReceiptNumber", "Value": receipt}, {"Name": "PhoneNumber", "Value": 254712345678},
        ]}
    return client.post(f"{API}/payments/mpesa/callback/{tid}/{secret}", json={"Body": {"stkCallback": stk}})


def status_of(client, owner, tid):
    return first_order(client, owner, tid)["status"]


def attempts(client, owner, tid):
    oid = first_order(client, owner, tid)["id"]
    return client.get(f"{API}/tenants/{tid}/orders/{oid}/payments", headers=owner).json()


def test_pay_sends_prompt_and_marks_order_processing(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    r = pay(client, placed, h)
    assert r.status_code == 202, r.text
    call = daraja.calls[0]
    assert call["amount_kes"] == 150 and call["phone"] == "254712345678"
    assert call["callback_url"] == f"https://api.test/api/v1/payments/mpesa/callback/{tid}/{tenant_secret(SECRET, tid)}"
    assert status_of(client, owner, tid) == "payment_processing"
    assert [a["status"] for a in attempts(client, owner, tid)] == ["pending"]


def test_pay_can_use_a_different_phone(client, db_session_factory, daraja):
    _, _, placed, h = place(client, db_session_factory)
    pay(client, placed, h, phone="0799000111")
    assert daraja.calls[0]["phone"] == "254799000111"


def test_pay_needs_the_order_token(client, db_session_factory, daraja):
    _, _, placed, h = place(client, db_session_factory)
    assert pay(client, placed, host("farm")).status_code == 404
    assert pay(client, placed, {**host("farm"), "X-Order-Token": "nope"}).status_code == 404
    assert daraja.calls == []


def test_unconfigured_payments_do_nothing(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    daraja.configured = False
    assert pay(client, placed, h).status_code == 503
    assert status_of(client, owner, tid) == "pending_payment"


def test_daraja_failure_leaves_order_untouched(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    daraja.fail = True
    assert pay(client, placed, h).status_code == 502
    assert status_of(client, owner, tid) == "pending_payment"
    assert attempts(client, owner, tid) == []


def test_second_prompt_while_one_is_open_is_refused(client, db_session_factory, daraja):
    _, _, placed, h = place(client, db_session_factory)
    assert pay(client, placed, h).status_code == 202
    assert pay(client, placed, h).status_code == 409
    assert len(daraja.calls) == 1


def test_order_total_must_be_whole_shillings(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory, tax_rate_bps=100)  # 1% of 150.00 = 1.50
    assert placed["total_minor"] % 100 != 0
    assert pay(client, placed, h).status_code == 422
    assert daraja.calls == []


def test_successful_callback_marks_order_paid(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    assert cb(client, tid).json() == {"ResultCode": 0, "ResultDesc": "Accepted"}
    assert status_of(client, owner, tid) == "paid"
    a = attempts(client, owner, tid)[0]
    assert (a["status"], a["mpesa_receipt"]) == ("succeeded", "QGR7ABC123")
    tracked = client.get(f"{API}/storefront/orders/{placed['order_number']}", headers=h).json()
    assert tracked["status"] == "paid"


def test_repeated_callback_is_harmless(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    cb(client, tid)
    assert cb(client, tid).status_code == 200
    assert status_of(client, owner, tid) == "paid"
    oid = first_order(client, owner, tid)["id"]
    history = client.get(f"{API}/tenants/{tid}/orders/{oid}", headers=owner).json()["history"]
    assert [x["to"] for x in history].count("paid") == 1


def test_failed_payment_reopens_the_order_for_another_try(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    cb(client, tid, code=1032)  # shopper cancelled the prompt
    assert status_of(client, owner, tid) == "pending_payment"
    assert attempts(client, owner, tid)[0]["status"] == "failed"
    assert pay(client, placed, h).status_code == 202
    assert cb(client, tid, checkout_id="ws_CO_2", receipt="QGR7XYZ999").status_code == 200
    assert status_of(client, owner, tid) == "paid"


def test_amount_mismatch_is_held_for_review_not_paid(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    cb(client, tid, amount=10)
    assert status_of(client, owner, tid) == "payment_processing"
    a = attempts(client, owner, tid)[0]
    assert a["status"] == "needs_review" and a["mpesa_receipt"] is None


def test_reused_receipt_number_is_held_for_review(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    cb(client, tid, receipt="DUPLICAT01")
    # a second order tries to claim the same M-Pesa receipt
    placed2 = checkout(client, phone="0722000000").json()
    h2 = {**host("farm"), "X-Order-Token": placed2["tracking_token"]}
    pay(client, placed2, h2)
    cb(client, tid, checkout_id="ws_CO_2", receipt="DUPLICAT01")
    statuses = {o["number"]: o["status"] for o in client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"]}
    assert statuses == {1: "paid", 2: "payment_processing"}


def test_wrong_secret_is_refused_and_changes_nothing(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    assert cb(client, tid, secret="wrong").status_code == 404
    assert status_of(client, owner, tid) == "payment_processing"


def test_unknown_checkout_id_is_acknowledged_and_ignored(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    assert cb(client, tid, checkout_id="ws_CO_nope").status_code == 200
    assert status_of(client, owner, tid) == "payment_processing"


def test_callback_cannot_touch_another_tenants_attempt(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    other = uuid.uuid4()  # right secret, wrong tenant in the path
    assert cb(client, other).status_code == 200
    assert status_of(client, owner, tid) == "payment_processing"


def test_malformed_callback_body_is_ignored(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    r = client.post(f"{API}/payments/mpesa/callback/{tid}/{tenant_secret(SECRET, tid)}", json={"Body": {}})
    assert r.status_code == 200
    assert status_of(client, owner, tid) == "payment_processing"


def test_payment_after_cancellation_is_flagged_not_reopened(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    oid = first_order(client, owner, tid)["id"]
    client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "cancelled"}, headers=owner)
    cb(client, tid)
    assert status_of(client, owner, tid) == "cancelled"
    assert attempts(client, owner, tid)[0]["status"] == "succeeded"  # money arrived; a person must refund


def test_paid_order_continues_through_fulfilment_but_cannot_be_cancelled(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    cb(client, tid)
    oid = first_order(client, owner, tid)["id"]
    url = f"{API}/tenants/{tid}/orders/{oid}/transition"
    assert client.post(url, json={"to": "cancelled"}, headers=owner).status_code == 422
    assert client.post(url, json={"to": "confirmed"}, headers=owner).status_code == 200


def test_payments_list_is_tenant_scoped(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    oid = first_order(client, owner, tid)["id"]
    from tests.conftest import make_tenant, signup

    other = signup(client, "intruder@example.com")
    other_tid = make_tenant(client, other, "shoes")
    assert client.get(f"{API}/tenants/{tid}/orders/{oid}/payments", headers=other).status_code == 404
    assert client.get(f"{API}/tenants/{other_tid}/orders/{oid}/payments", headers=other).json() == []


def test_another_shops_secret_does_not_work(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    other_secret = tenant_secret(SECRET, "00000000-0000-0000-0000-000000000001")
    assert cb(client, tid, secret=other_secret).status_code == 404
    assert cb(client, tid, secret=SECRET).status_code == 404  # the master secret itself is not a valid URL secret
    assert status_of(client, owner, tid) == "payment_processing"


def test_callback_refused_from_an_address_not_on_the_allowlist(client, db_session_factory, daraja, monkeypatch):
    from app.core.config import get_settings

    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    patched = get_settings().model_copy(update={"mpesa_callback_secret": SECRET, "mpesa_callback_allowed_ips": "196.201.214.0/24"})
    monkeypatch.setattr("app.payments.routes.get_settings", lambda: patched)
    assert cb(client, tid).status_code == 404
    assert status_of(client, owner, tid) == "payment_processing"
