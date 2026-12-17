"""Multi-factor sign-in and sign-in rate limits through the API. Written, not run."""
import pytest

from app.iam import mfa, totp
from tests.conftest import API, signup

PASSWORD = "correct-horse-battery"


@pytest.fixture()
def clock(monkeypatch):
    t = {"now": 1_800_000_000.0}
    monkeypatch.setattr(mfa, "now", lambda: t["now"])
    return t


def login(client, email, password=PASSWORD, otp=None):
    body = {"email": email, "password": password, **({"otp": otp} if otp else {})}
    return client.post(f"{API}/auth/login", json=body)


def turn_on(client, clock, email="a@example.com"):
    h = signup(client, email)
    setup = client.post(f"{API}/auth/mfa/setup", json={"password": PASSWORD}, headers=h)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    r = client.post(f"{API}/auth/mfa/enable", json={"code": totp.totp(secret, clock["now"])}, headers=h)
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


def test_login_without_mfa_is_unchanged(client):
    signup(client, "a@example.com")
    assert login(client, "a@example.com").status_code == 200


def test_setup_is_inactive_until_a_code_proves_it(client, clock):
    h = signup(client, "a@example.com")
    s = client.post(f"{API}/auth/mfa/setup", json={"password": PASSWORD}, headers=h).json()
    assert s["otpauth_uri"].startswith("otpauth://totp/")
    assert login(client, "a@example.com").status_code == 200  # not on yet
    assert client.post(f"{API}/auth/mfa/enable", json={"code": "000000"}, headers=h).status_code == 422
    assert client.get(f"{API}/auth/me", headers=h).json()["mfa_enabled"] is False


def test_setup_needs_the_password(client, clock):
    h = signup(client, "a@example.com")
    assert client.post(f"{API}/auth/mfa/setup", json={"password": "wrong-password-1"}, headers=h).status_code == 403


def test_with_mfa_the_password_alone_is_not_enough(client, clock):
    secret, _ = turn_on(client, clock)
    r = login(client, "a@example.com")
    assert r.status_code == 401 and "mfa_required" in r.text
    clock["now"] += 30  # the enrolment code's step is used up; the next one is fresh
    ok = login(client, "a@example.com", otp=totp.totp(secret, clock["now"]))
    assert ok.status_code == 200 and ok.json()["access_token"]
    assert login(client, "a@example.com", otp="123456").status_code == 401


def test_wrong_password_never_reveals_that_mfa_is_on(client, clock):
    turn_on(client, clock)
    r = login(client, "a@example.com", password="wrong-password-1")
    assert r.status_code == 401 and "mfa_required" not in r.text


def test_a_code_cannot_be_replayed(client, clock):
    secret, _ = turn_on(client, clock)
    clock["now"] += 30
    code = totp.totp(secret, clock["now"])
    assert login(client, "a@example.com", otp=code).status_code == 200
    assert login(client, "a@example.com", otp=code).status_code == 401


def test_recovery_codes_work_once(client, clock):
    _, codes = turn_on(client, clock)
    assert login(client, "a@example.com", otp=codes[0]).status_code == 200
    assert login(client, "a@example.com", otp=codes[0]).status_code == 401
    assert login(client, "a@example.com", otp=codes[1].lower()).status_code == 200


def test_enabling_signs_out_other_sessions(client, clock):
    h = signup(client, "a@example.com")
    secret = client.post(f"{API}/auth/mfa/setup", json={"password": PASSWORD}, headers=h).json()["secret"]
    client.post(f"{API}/auth/mfa/enable", json={"code": totp.totp(secret, clock["now"])}, headers=h)
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401


def test_turning_it_off_needs_password_and_a_code(client, clock):
    secret, codes = turn_on(client, clock)
    clock["now"] += 30
    h = {"Authorization": f"Bearer {login(client, 'a@example.com', otp=totp.totp(secret, clock['now'])).json()['access_token']}"}
    assert client.post(f"{API}/auth/mfa/disable", json={"password": "wrong-password-1", "code": codes[0]}, headers=h).status_code == 403
    assert client.post(f"{API}/auth/mfa/disable", json={"password": PASSWORD, "code": "000000"}, headers=h).status_code == 403
    assert client.post(f"{API}/auth/mfa/disable", json={"password": PASSWORD, "code": codes[0]}, headers=h).json() == {"enabled": False}
    assert login(client, "a@example.com").status_code == 200


def test_repeated_wrong_codes_are_throttled(client, clock):
    turn_on(client, clock)
    codes = [login(client, "a@example.com", otp=f"{i:06d}").status_code for i in range(7)]
    assert 429 in codes and codes[0] == 401


def test_password_guessing_is_throttled(client):
    signup(client, "a@example.com")
    codes = [login(client, "a@example.com", password=f"wrong-password-{i}").status_code for i in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


# ---------- platform staff must use authenticator sign-in (when enforced) ----------

def test_staff_without_mfa_are_refused_when_enforced(client, db_session_factory, monkeypatch):
    from app.core.config import get_settings
    from tests.conftest import make_platform_user
    h = make_platform_user(client, db_session_factory, "security_auditor", "aud@example.com")
    assert client.get(f"{API}/admin/audit", headers=h).status_code == 200  # not enforced by default outside production
    monkeypatch.setattr(get_settings(), "require_staff_mfa", True)
    r = client.get(f"{API}/admin/audit", headers=h)
    assert r.status_code == 403 and "authenticator" in r.json()["error"]["detail"]


def test_staff_with_mfa_pass_when_enforced(client, db_session_factory, monkeypatch, clock):
    from app.core.config import get_settings
    from app.iam.models import User
    secret, _ = turn_on(client, clock, "staff@example.com")
    with db_session_factory() as db:
        db.query(User).filter(User.email == "staff@example.com").one().platform_role = "security_auditor"
        db.commit()
    monkeypatch.setattr(get_settings(), "require_staff_mfa", True)
    r = login(client, "staff@example.com", otp=totp.totp(secret, clock["now"] + 30))
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get(f"{API}/admin/audit", headers=h).status_code != 403


def test_default_is_on_in_production_only():
    from app.core.config import Settings
    assert Settings(environment="development").staff_mfa_required is False
    assert Settings(environment="production", jwt_secret="x" * 40, secrets_key="y" * 40, ai_provider="none").staff_mfa_required is True
    assert Settings(environment="development", require_staff_mfa=True).staff_mfa_required is True
