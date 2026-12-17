"""Password reset, email verification, session invalidation and the email outbox. Written without being able to run them."""
import re
from datetime import timedelta

import pytest

from app.core.db import utcnow
from app.core.ratelimit import limiter
from app.iam.models import AuthToken
from app.notifications import service as outbox
from app.notifications.models import EmailOutbox
from app.notifications.providers import EmailError
from tests.conftest import API, signup

PW = "correct-horse-battery"


class FakeEmail:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.fail = False

    def send(self, to, subject, body):
        if self.fail:
            raise EmailError("smtp down")
        self.sent.append((to, subject, body))


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


def queued(factory, to: str | None = None) -> list[EmailOutbox]:
    with factory() as db:
        rows = db.query(EmailOutbox).order_by(EmailOutbox.created_at).all()
    return [r for r in rows if to is None or r.to_email == to]


def deliver(factory, provider=None, now=None):
    provider = provider or FakeEmail()
    with factory() as db:
        result = outbox.deliver_due(db, provider, now=now)
        db.commit()
    return provider, result


def token_from(provider: FakeEmail, to: str) -> str:
    bodies = [b for (t, _s, b) in provider.sent if t == to]
    assert bodies, "no email for " + to
    return re.search(r"token=([A-Za-z0-9_\-]+)", bodies[-1]).group(1)


def login(client, email, password=PW):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


# ---------- email verification ----------

def test_registration_queues_a_verification_email(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    rows = queued(db_session_factory, "wanjiku@example.com")
    assert len(rows) == 1 and rows[0].status == "queued"
    assert "token=" in rows[0].body


def test_verifying_email_works_once(client, db_session_factory):
    h = signup(client, "wanjiku@example.com")
    assert client.get(f"{API}/auth/me", headers=h).json()["email_verified"] is False
    provider, _ = deliver(db_session_factory)
    token = token_from(provider, "wanjiku@example.com")
    assert client.post(f"{API}/auth/verify-email", json={"token": token}).status_code == 200
    assert client.get(f"{API}/auth/me", headers=h).json()["email_verified"] is True
    assert client.post(f"{API}/auth/verify-email", json={"token": token}).status_code == 400


def test_unknown_verification_token_is_refused(client):
    assert client.post(f"{API}/auth/verify-email", json={"token": "x" * 43}).status_code == 400


def test_resend_replaces_the_old_link(client, db_session_factory):
    h = signup(client, "wanjiku@example.com")
    provider, _ = deliver(db_session_factory)
    old = token_from(provider, "wanjiku@example.com")
    assert client.post(f"{API}/auth/resend-verification", headers=h).status_code == 202
    provider2, _ = deliver(db_session_factory)
    new = token_from(provider2, "wanjiku@example.com")
    assert old != new
    assert client.post(f"{API}/auth/verify-email", json={"token": old}).status_code == 400
    assert client.post(f"{API}/auth/verify-email", json={"token": new}).status_code == 200


def test_resend_does_nothing_once_verified(client, db_session_factory):
    h = signup(client, "wanjiku@example.com")
    provider, _ = deliver(db_session_factory)
    client.post(f"{API}/auth/verify-email", json={"token": token_from(provider, "wanjiku@example.com")})
    before = len(queued(db_session_factory))
    assert client.post(f"{API}/auth/resend-verification", headers=h).status_code == 202
    assert len(queued(db_session_factory)) == before


# ---------- password reset ----------

def test_forgot_password_looks_the_same_for_unknown_addresses(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    known = client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku@example.com"})
    unknown = client.post(f"{API}/auth/forgot-password", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert queued(db_session_factory, "nobody@example.com") == []


def test_reset_changes_the_password_and_ends_old_sessions(client, db_session_factory):
    old_session = signup(client, "wanjiku@example.com")
    assert client.get(f"{API}/auth/me", headers=old_session).status_code == 200
    client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku@example.com"})
    provider, _ = deliver(db_session_factory)
    token = token_from(provider, "wanjiku@example.com")

    r = client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "a-brand-new-passphrase"})
    assert r.status_code == 200, r.text
    assert login(client, "wanjiku@example.com").status_code == 401
    new = login(client, "wanjiku@example.com", "a-brand-new-passphrase")
    assert new.status_code == 200
    assert client.get(f"{API}/auth/me", headers=old_session).status_code == 401  # signed out everywhere
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {new.json()['access_token']}"}).status_code == 200


def test_reset_link_works_only_once(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku@example.com"})
    provider, _ = deliver(db_session_factory)
    token = [t for t in [token_from(provider, "wanjiku@example.com")]][0]
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "a-brand-new-passphrase"}).status_code == 200
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "another-new-passphrase"}).status_code == 400


def test_expired_reset_link_is_refused(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku@example.com"})
    provider, _ = deliver(db_session_factory)
    token = token_from(provider, "wanjiku@example.com")
    with db_session_factory() as db:
        row = db.query(AuthToken).filter(AuthToken.purpose == "password_reset").one()
        row.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "a-brand-new-passphrase"}).status_code == 400
    assert login(client, "wanjiku@example.com").status_code == 200  # password unchanged


def test_weak_new_password_does_not_burn_the_link(client, db_session_factory):
    signup(client, "wanjiku4@example.com")
    client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku4@example.com"})
    provider, _ = deliver(db_session_factory)
    token = token_from(provider, "wanjiku4@example.com")
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "my-wanjiku4-pass"}).status_code == 422
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "short"}).status_code == 422
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "a-brand-new-passphrase"}).status_code == 200


def test_a_new_reset_request_cancels_the_previous_link(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku@example.com"})
    first, _ = deliver(db_session_factory)
    old = token_from(first, "wanjiku@example.com")
    client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku@example.com"})
    second, _ = deliver(db_session_factory)
    new = token_from(second, "wanjiku@example.com")
    assert client.post(f"{API}/auth/reset-password", json={"token": old, "new_password": "a-brand-new-passphrase"}).status_code == 400
    assert client.post(f"{API}/auth/reset-password", json={"token": new, "new_password": "a-brand-new-passphrase"}).status_code == 200


def test_a_verification_link_cannot_reset_a_password(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    provider, _ = deliver(db_session_factory)
    token = token_from(provider, "wanjiku@example.com")
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "a-brand-new-passphrase"}).status_code == 400


def test_only_hashes_are_stored(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    provider, _ = deliver(db_session_factory)
    token = token_from(provider, "wanjiku@example.com")
    with db_session_factory() as db:
        assert all(token not in (r.token_hash or "") for r in db.query(AuthToken).all())


def test_forgot_password_is_rate_limited_per_address(client):
    signup(client, "wanjiku@example.com")
    codes = [client.post(f"{API}/auth/forgot-password", json={"email": "wanjiku@example.com"}).status_code for _ in range(5)]
    assert codes[:3] == [202, 202, 202] and codes[3] == 429


def test_registration_refuses_weak_passwords(client):
    r = client.post(f"{API}/auth/register", json={"email": "wanjiku4@example.com", "password": "my-wanjiku4-pass", "full_name": "W"})
    assert r.status_code == 422


# ---------- the outbox ----------

def test_sent_mail_loses_its_body(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    provider, result = deliver(db_session_factory)
    assert result["sent"] == 1 and len(provider.sent) == 1
    row = queued(db_session_factory)[0]
    assert row.status == "sent" and row.body == "" and row.sent_at is not None


def test_failed_delivery_is_retried_with_backoff_then_given_up(client, db_session_factory):
    signup(client, "wanjiku@example.com")
    provider = FakeEmail()
    provider.fail = True
    now = utcnow()
    _, r1 = deliver(db_session_factory, provider, now=now)
    assert r1["retry"] == 1
    row = queued(db_session_factory)[0]
    assert row.attempts == 1 and row.status == "queued" and row.last_error == "smtp down"
    _, r2 = deliver(db_session_factory, provider, now=now)  # not due yet
    assert r2 == {"sent": 0, "retry": 0, "failed": 0}
    t = now
    for _ in range(outbox.MAX_ATTEMPTS):
        t += timedelta(hours=7)
        deliver(db_session_factory, provider, now=t)
    assert queued(db_session_factory)[0].status == "failed"
    provider.fail = False
    assert deliver(db_session_factory, provider, now=t + timedelta(days=1))[1]["sent"] == 0  # failed mail is not retried forever


def test_backoff_grows_and_is_capped():
    assert [outbox.backoff(n) for n in (1, 2, 3)] == [timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=4)]
    assert outbox.backoff(30) == timedelta(minutes=360)


def test_worker_delivers_the_outbox(client, db_session_factory):
    from app.worker.jobs import run_once
    from tests.conftest import FakeDaraja

    signup(client, "wanjiku@example.com")
    provider = FakeEmail()
    result = run_once(db_session_factory, FakeDaraja(), email=provider)
    assert result["emails_sent"] == 1 and provider.sent[0][0] == "wanjiku@example.com"
