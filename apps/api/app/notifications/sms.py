"""Text messages. Used only for short, time-sensitive codes, so they are sent at once rather than through the email outbox."""
import logging
from typing import Protocol

from app.core.config import get_settings

log = logging.getLogger("sms")


class SmsError(Exception):
    pass


class SmsProvider(Protocol):
    def send(self, to: str, message: str) -> None: ...


class ConsoleSms:
    """Development only: writes the message to the log instead of sending it."""

    def send(self, to: str, message: str) -> None:
        log.info("SMS to=%s\n%s", to, message)


class AfricasTalkingSms:
    """Africa's Talking bulk SMS. `to` is 2547XXXXXXXX; the API wants +254... Any non-success reply is an SmsError."""

    URL = "https://api.africastalking.com/version1/messaging"
    SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"

    def __init__(self, username: str, api_key: str, sender_id: str = "") -> None:
        self.username, self.api_key, self.sender_id = username, api_key, sender_id

    def send(self, to: str, message: str) -> None:
        import httpx

        data = {"username": self.username, "to": f"+{to}", "message": message}
        if self.sender_id:
            data["from"] = self.sender_id
        try:
            r = httpx.post(self.SANDBOX_URL if self.username == "sandbox" else self.URL, data=data,
                           headers={"apiKey": self.api_key, "Accept": "application/json"}, timeout=15)
        except httpx.HTTPError as exc:
            raise SmsError(str(exc)[:250])
        if r.status_code >= 300:
            raise SmsError(f"Africa's Talking answered {r.status_code}")
        try:
            recipients = r.json()["SMSMessageData"]["Recipients"]
        except (ValueError, KeyError, TypeError):
            raise SmsError("Africa's Talking sent an unreadable answer")
        if not recipients or any(str(x.get("status", "")).lower() != "success" for x in recipients):
            raise SmsError("Africa's Talking did not accept the message")


def get_sms_provider() -> SmsProvider:
    s = get_settings()
    if s.sms_provider == "africastalking":
        return AfricasTalkingSms(s.at_username, s.at_api_key, s.at_sender_id)
    return ConsoleSms()
