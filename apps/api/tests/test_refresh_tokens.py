"""Refresh tokens through the API. Written, not run."""
from datetime import timedelta

from app.core.db import utcnow
from tests.conftest import API


def register(client, email="rt@example.com"):
    client.post(f"{API}/auth/register", json={"email": email, "password": "Correct-Horse-9", "full_name": "R T"})
    return client.post(f"{API}/auth/login", json={"email": email, "password": "Correct-Horse-9"}).json()


def renew(client, token):
    return client.post(f"{API}/auth/refresh", json={"refresh_token": token})


def test_login_returns_a_refresh_token_and_it_renews_the_session(client):
    t = register(client)
    assert t["refresh_token"]
    r = renew(client, t["refresh_token"])
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["refresh_token"] != t["refresh_token"]
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"})
    assert me.status_code == 200


def test_each_refresh_token_works_once_and_reuse_ends_the_family(client, monkeypatch):
    t = register(client)
    first = renew(client, t["refresh_token"]).json()
    # Use the old token again after the grace period: it was copied, so the newer token must die too.
    import app.iam.refresh_service as svc
    real = svc.utcnow
    monkeypatch.setattr(svc, "utcnow", lambda: real() + timedelta(minutes=5))
    assert renew(client, t["refresh_token"]).status_code == 401
    assert renew(client, first["refresh_token"]).status_code == 401


def test_logout_ends_the_sign_in(client):
    t = register(client)
    assert client.post(f"{API}/auth/logout", json={"refresh_token": t["refresh_token"]}).status_code == 204
    assert renew(client, t["refresh_token"]).status_code == 401


def test_unknown_token_is_refused_and_logout_with_it_still_succeeds(client):
    assert renew(client, "x" * 40).status_code == 401
    assert client.post(f"{API}/auth/logout", json={"refresh_token": "x" * 40}).status_code == 204


def test_password_reset_ends_refresh_tokens(client, db_session_factory):
    from app.iam.models import User
    from sqlalchemy import select
    t = register(client, "reset@example.com")
    with db_session_factory() as db:
        u = db.scalar(select(User).where(User.email == "reset@example.com"))
        u.token_version += 1
        db.commit()
    assert renew(client, t["refresh_token"]).status_code == 401


def test_expired_token_is_refused(client, db_session_factory):
    from app.iam.models import RefreshToken
    t = register(client, "old@example.com")
    with db_session_factory() as db:
        for row in db.query(RefreshToken).all():
            row.expires_at = utcnow() - timedelta(days=1)
        db.commit()
    assert renew(client, t["refresh_token"]).status_code == 401


def test_same_token_used_twice_at_once_is_a_retry_not_a_sign_out(client):
    t = register(client, "grace@example.com")
    assert renew(client, t["refresh_token"]).status_code == 200
    again = renew(client, t["refresh_token"])  # inside the 10-second allowance: two tabs
    assert again.status_code == 409


def sessions(client, h, refresh=None):
    return client.post(f"{API}/auth/sessions", json={"refresh_token": refresh}, headers=h)


def test_device_list_and_remote_sign_out(client):
    t = register(client, "dev@example.com")
    h = {"Authorization": f"Bearer {t['access_token']}"}
    other = client.post(f"{API}/auth/login", json={"email": "dev@example.com", "password": "Correct-Horse-9"}, headers={"X-Client-User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/126.0 Mobile Safari/537.36"}).json()
    listed = sessions(client, h, t["refresh_token"]).json()["sessions"]
    assert len(listed) == 2
    assert sum(1 for s in listed if s["current"]) == 1
    phone = next(s for s in listed if s["device"] == "Chrome on Android")
    assert client.post(f"{API}/auth/sessions/revoke", json={"family_id": phone["id"]}, headers=h).status_code == 200
    assert renew(client, other["refresh_token"]).status_code == 401
    assert renew(client, t["refresh_token"]).status_code == 200
    assert len(sessions(client, h).json()["sessions"]) == 1


def test_revoke_others_keeps_this_one(client):
    t = register(client, "dev2@example.com")
    h = {"Authorization": f"Bearer {t['access_token']}"}
    second = client.post(f"{API}/auth/login", json={"email": "dev2@example.com", "password": "Correct-Horse-9"}).json()
    r = client.post(f"{API}/auth/sessions/revoke-others", json={"refresh_token": t["refresh_token"]}, headers=h)
    assert r.status_code == 200 and r.json()["count"] == 1
    assert renew(client, second["refresh_token"]).status_code == 401
    assert renew(client, t["refresh_token"]).status_code == 200


def test_cannot_end_someone_elses_session(client):
    a = register(client, "a1@example.com")
    b = register(client, "b1@example.com")
    hb = {"Authorization": f"Bearer {b['access_token']}"}
    fam = sessions(client, {"Authorization": f"Bearer {a['access_token']}"}).json()["sessions"][0]["id"]
    assert client.post(f"{API}/auth/sessions/revoke", json={"family_id": fam}, headers=hb).status_code == 404
    assert renew(client, a["refresh_token"]).status_code == 200
