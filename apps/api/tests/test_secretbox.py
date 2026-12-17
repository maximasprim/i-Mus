"""Encrypted authenticator keys. Needs the `cryptography` package; written without being able to run it."""
from app.core import secretbox
from app.core.config import get_settings


def test_round_trip_and_not_plain(monkeypatch):
    monkeypatch.setattr(get_settings(), "secrets_key", "k" * 40)
    stored = secretbox.encrypt("JBSWY3DPEHPK3PXP")
    assert stored.startswith("enc1:") and "JBSWY3DP" not in stored
    assert secretbox.decrypt(stored) == "JBSWY3DPEHPK3PXP"


def test_plain_values_still_read_and_wrong_key_is_none(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "secrets_key", "")
    assert secretbox.encrypt("ABC") == "ABC" and secretbox.decrypt("ABC") == "ABC"
    monkeypatch.setattr(s, "secrets_key", "a" * 40)
    stored = secretbox.encrypt("ABC")
    monkeypatch.setattr(s, "secrets_key", "b" * 40)
    assert secretbox.decrypt(stored) is None
    monkeypatch.setattr(s, "secrets_key", "")
    assert secretbox.decrypt(stored) is None
