"""Background jobs: expiring unpaid orders and reconciling M-Pesa prompts whose callback never came.
Time is simulated by passing `now` into the job rather than waiting. Written without being able to run them."""
from datetime import timedelta

from app.core.db import utcnow
from app.payments.daraja import DarajaError
from app.worker.jobs import run_once
from tests.conftest import API
from tests.test_orders_inventory import checkout, first_order, store
from tests.test_payments import attempts, pay, place, status_of


def later(minutes: int):
    return utcnow() + timedelta(minutes=minutes)


def test_failed_prompt_found_by_status_check_reopens_the_order(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    daraja.query_result = {"result_code": 1032, "result_desc": "Request cancelled by user"}
    out = run_once(db_session_factory, daraja, now=later(5))
    assert out["payments_failed"] == 1
    assert status_of(client, owner, tid) == "pending_payment"
    assert attempts(client, owner, tid)[0]["status"] == "failed"


def test_reported_success_is_held_for_a_person_not_marked_paid(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    daraja.query_result = {"result_code": 0, "result_desc": "The service request is processed successfully."}
    out = run_once(db_session_factory, daraja, now=later(5))
    assert out["payments_needs_review"] == 1
    assert status_of(client, owner, tid) == "payment_processing"
    assert attempts(client, owner, tid)[0]["status"] == "needs_review"


def test_recent_prompts_are_not_queried(client, db_session_factory, daraja):
    _, _, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    run_once(db_session_factory, daraja, now=later(1))
    assert daraja.queries == []


def test_still_processing_waits_then_is_flagged(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    run_once(db_session_factory, daraja, now=later(5))
    assert attempts(client, owner, tid)[0]["status"] == "pending"
    run_once(db_session_factory, daraja, now=later(40))
    assert attempts(client, owner, tid)[0]["status"] == "needs_review"
    assert status_of(client, owner, tid) == "payment_processing"  # never auto-cancelled while money may have moved


def test_unreachable_mpesa_does_not_change_anything_early(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    daraja.query_exc = DarajaError("down")
    run_once(db_session_factory, daraja, now=later(5))
    assert attempts(client, owner, tid)[0]["status"] == "pending"


def test_unpaid_orders_expire_and_release_stock(client, db_session_factory, daraja):
    owner, tid, _ = store(client, db_session_factory, stock=2)
    checkout(client, qty=2)
    assert run_once(db_session_factory, daraja, now=later(60))["orders_expired"] == 0  # inside the hold time
    assert run_once(db_session_factory, daraja, now=later(180))["orders_expired"] == 1
    assert first_order(client, owner, tid)["status"] == "cancelled"
    assert client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]["available"] == 2


def test_an_order_awaiting_mpesa_is_never_expired(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    run_once(db_session_factory, daraja, now=later(300))
    assert status_of(client, owner, tid) == "payment_processing"


def test_expiry_still_runs_when_payments_are_not_configured(client, db_session_factory, daraja):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    checkout(client)
    daraja.configured = False
    run_once(db_session_factory, daraja, now=later(180))
    assert daraja.queries == []
    assert first_order(client, owner, tid)["status"] == "cancelled"


def test_one_tenants_failure_does_not_block_another(client, db_session_factory, daraja):
    # tenant "farm" has a prompt waiting; tenant "shoes" has an expired unpaid order
    owner_a, tid_a, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    owner_b, tid_b, _ = store(client, db_session_factory, slug="shoes", stock=None)
    checkout(client, "shoes")
    daraja.query_exc = RuntimeError("unexpected")
    out = run_once(db_session_factory, daraja, now=later(180))
    assert out["tenant_errors"] == 1
    assert first_order(client, owner_b, tid_b)["status"] == "cancelled"
