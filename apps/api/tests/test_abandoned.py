"""Payment reminders for unpaid orders. Written without a database to run them on."""
from datetime import timedelta

from app.core.db import utcnow
from app.notifications.models import EmailOutbox
from app.worker.jobs import run_once
from tests.conftest import API, signup
from tests.test_orders_inventory import first_order, host, store

A = "/abandoned"


def order(client, email="jane@example.com"):
    r = client.post(f"{API}/storefront/checkout", headers=host("farm"), json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "Jane", "customer_phone": "0712345678", "customer_email": email, "delivery": {"method": "pickup"}})
    assert r.status_code == 201, r.text
    return r.json()


def reminders(factory):
    with factory() as db:
        return db.query(EmailOutbox).filter(EmailOutbox.subject.like("%waiting for payment%")).all()


def later(minutes):
    return utcnow() + timedelta(minutes=minutes)


def test_off_by_default_and_nothing_is_sent(client, db_session_factory, daraja):
    owner, tid, _ = store(client, db_session_factory)
    order(client)
    assert client.get(f"{API}/tenants/{tid}{A}", headers=owner).json()["settings"]["enabled"] is False
    assert run_once(db_session_factory, daraja, now=later(60))["abandoned_reminders"] == 0
    assert reminders(db_session_factory) == []


def test_reminder_goes_out_once_inside_the_window(client, db_session_factory, daraja):
    owner, tid, _ = store(client, db_session_factory)
    assert client.put(f"{API}/tenants/{tid}{A}/settings", json={"enabled": True, "delay_minutes": 30}, headers=owner).status_code == 200
    order(client)
    assert run_once(db_session_factory, daraja, now=later(10))["abandoned_reminders"] == 0   # still paying
    assert run_once(db_session_factory, daraja, now=later(45))["abandoned_reminders"] == 1
    assert run_once(db_session_factory, daraja, now=later(50))["abandoned_reminders"] == 0   # once only
    mails = reminders(db_session_factory)
    assert len(mails) == 1 and mails[0].to_email == "jane@example.com" and "waiting for payment" in mails[0].subject.lower()  # the body is blanked once sent, so check the subject


def test_no_reminder_without_email_after_expiry_or_once_paid(client, db_session_factory, daraja):
    owner, tid, _ = store(client, db_session_factory, stock=5)
    client.put(f"{API}/tenants/{tid}{A}/settings", json={"enabled": True, "delay_minutes": 30}, headers=owner)
    r = client.post(f"{API}/storefront/checkout", headers=host("farm"), json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "No Mail", "customer_phone": "0722000111", "delivery": {"method": "pickup"}})
    assert r.status_code == 201
    assert run_once(db_session_factory, daraja, now=later(45))["abandoned_reminders"] == 0
    order(client)
    assert run_once(db_session_factory, daraja, now=later(500))["abandoned_reminders"] == 0   # expired first, so nothing to remind about
    assert reminders(db_session_factory) == []


def test_waiting_list_for_staff_and_its_permissions(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    order(client)
    r = client.get(f"{API}/tenants/{tid}{A}", headers=owner)
    assert r.status_code == 200 and r.json()["orders"] == []   # too fresh to count as abandoned
    outsider = signup(client, "outsider@example.com")
    assert client.get(f"{API}/tenants/{tid}{A}", headers=outsider).status_code in (403, 404)
    assert client.put(f"{API}/tenants/{tid}{A}/settings", json={"enabled": True, "delay_minutes": 30}, headers=outsider).status_code in (403, 404)


def test_settings_are_validated_and_saved(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    for body in ({"enabled": True, "delay_minutes": 1}, {"enabled": True, "delay_minutes": 100000}, {"enabled": "yes"}, {"enabled": True, "extra": 1}):
        assert client.put(f"{API}/tenants/{tid}{A}/settings", json=body, headers=owner).status_code == 422, body
    ok = client.put(f"{API}/tenants/{tid}{A}/settings", json={"enabled": True, "delay_minutes": 45}, headers=owner)
    assert ok.status_code == 200 and ok.json()["delay_minutes"] == 45
    assert client.get(f"{API}/tenants/{tid}{A}", headers=owner).json()["settings"]["enabled"] is True