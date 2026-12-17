"""Phone verification through the API, and the Africa's Talking provider. Written, not run."""
import pytest

from app.iam import routes
from app.notifications import sms
from tests.conftest import API, signup


class Outbox:
    def __init__(self):
        self.sent = []

    def send(self, to, message):
        self.sent.append((to, message))

    @property
    def code(self):
        return self.sent[-1][1].split("code is ")[1][:6]


@pytest.fixture()
def outbox(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(routes, "get_sms_provider", lambda: box)
    return box


def start(client, h, phone="0712345678"):
    return client.post(f"{API}/auth/phone/start", json={"phone": phone}, headers=h)


def verify(client, h, code):
    return client.post(f"{API}/auth/phone/verify", json={"code": code}, headers=h)


def test_full_flow_confirms_the_number(client, outbox):
    h = signup(client, "p1@example.com")
    assert client.get(f"{API}/auth/me", headers=h).json()["phone_verified"] is False
    assert start(client, h).status_code == 202
    assert outbox.sent[0][0] == "254712345678"
    r = verify(client, h, outbox.code)
    assert r.status_code == 200, r.text
    me = client.get(f"{API}/auth/me", headers=h).json()
    assert me["phone_verified"] is True and me["phone"] == "25471****678"


def test_bad_number_is_refused_before_sending(client, outbox):
    h = signup(client, "p2@example.com")
    assert start(client, h, "12345").status_code == 422
    assert outbox.sent == []


def test_wrong_code_then_lock_after_five_tries(client, outbox):
    h = signup(client, "p3@example.com")
    start(client, h)
    wrong = "000000" if outbox.code != "000000" else "111111"
    for _ in range(5):
        assert verify(client, h, wrong).status_code == 422
    r = verify(client, h, outbox.code)  # even the right code is refused once locked
    assert r.status_code == 422 and "Too many" in r.json()["error"]["detail"]


def test_second_code_within_a_minute_is_refused(client, outbox):
    h = signup(client, "p4@example.com")
    assert start(client, h).status_code == 202
    assert start(client, h).status_code == 429
    assert len(outbox.sent) == 1


def test_verify_without_asking_first(client, outbox):
    h = signup(client, "p5@example.com")
    assert verify(client, h, "123456").status_code == 422


def test_code_for_one_number_does_not_confirm_another(client, outbox, db_session_factory):
    from app.iam.models import User
    h = signup(client, "p6@example.com")
    start(client, h)
    code = outbox.code
    with db_session_factory() as db:
        u = db.query(User).filter(User.email == "p6@example.com").one()
        u.phone_pending = "254799999999"
        db.commit()
    assert verify(client, h, code).status_code == 422


def test_send_failure_is_reported_and_leaves_nothing_pending(client, monkeypatch):
    class Broken:
        def send(self, to, message):
            raise sms.SmsError("down")
    monkeypatch.setattr(routes, "get_sms_provider", lambda: Broken())
    h = signup(client, "p7@example.com")
    assert start(client, h).status_code == 502
    assert verify(client, h, "123456").status_code == 422
    monkeypatch.setattr(routes, "get_sms_provider", lambda: Outbox())
    assert start(client, h).status_code == 202  # no one-minute wait after a send that never happened


def test_one_number_cannot_be_flooded_from_many_accounts(client, outbox):
    codes = 0
    for i in range(5):
        h = signup(client, f"flood{i}@example.com")
        codes += start(client, h, "0799000111").status_code == 202
    assert codes == 3


def test_requires_sign_in(client):
    assert client.post(f"{API}/auth/phone/start", json={"phone": "0712345678"}).status_code == 401


# ---------- Africa's Talking provider (network call faked) ----------

class FakeResponse:
    def __init__(self, status=201, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body


def ok_body(status="Success"):
    return {"SMSMessageData": {"Recipients": [{"status": status, "number": "+254712345678"}]}}


def test_africastalking_sends_form_data_with_plus_number(monkeypatch):
    import httpx
    seen = {}

    def fake_post(url, data=None, headers=None, timeout=None):
        seen.update(url=url, data=data, headers=headers)
        return FakeResponse(201, ok_body())
    monkeypatch.setattr(httpx, "post", fake_post)
    sms.AfricasTalkingSms("myapp", "KEY", "SHOP").send("254712345678", "hi")
    assert seen["url"] == sms.AfricasTalkingSms.URL
    assert seen["data"] == {"username": "myapp", "to": "+254712345678", "message": "hi", "from": "SHOP"}
    assert seen["headers"]["apiKey"] == "KEY"


def test_africastalking_sandbox_url_and_failures(monkeypatch):
    import httpx
    urls = []
    replies = iter([FakeResponse(201, ok_body()), FakeResponse(401, None), FakeResponse(201, ok_body("InvalidPhoneNumber")), FakeResponse(201, {"x": 1})])
    monkeypatch.setattr(httpx, "post", lambda url, **kw: (urls.append(url), next(replies))[1])
    p = sms.AfricasTalkingSms("sandbox", "KEY")
    p.send("254712345678", "hi")
    assert urls[0] == sms.AfricasTalkingSms.SANDBOX_URL
    for _ in range(3):
        with pytest.raises(sms.SmsError):
            p.send("254712345678", "hi")
