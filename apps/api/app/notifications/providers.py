import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.config import get_settings

log = logging.getLogger("email")


class EmailError(Exception):
    pass


class EmailProvider(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class ConsoleProvider:
    """Development only: writes the message to the log instead of sending it."""

    def send(self, to: str, subject: str, body: str) -> None:
        log.info("EMAIL to=%s subject=%s\n%s", to, subject, body)


class SmtpProvider:
    def __init__(self, host: str, port: int, user: str, password: str, sender: str) -> None:
        self.host, self.port, self.user, self.password, self.sender = host, port, user, password, sender

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
                smtp.starttls()
                if self.user:
                    smtp.login(self.user, self.password)
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailError(str(exc)[:250])


class ResendProvider:
    """Sends through Resend's HTTPS API. Any 4xx/5xx or network error is an EmailError so the outbox retries with backoff."""

    URL = "https://api.resend.com/emails"

    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key, self.sender = api_key, sender

    def send(self, to: str, subject: str, body: str) -> None:
        import httpx

        try:
            r = httpx.post(self.URL, json={"from": self.sender, "to": [to], "subject": subject, "text": body},
                           headers={"Authorization": f"Bearer {self.api_key}"}, timeout=15)
        except httpx.HTTPError as exc:
            raise EmailError(str(exc)[:250])
        if r.status_code >= 300:
            raise EmailError(f"Resend answered {r.status_code}")


def get_email_provider() -> EmailProvider:
    s = get_settings()
    if s.email_provider == "resend":
        return ResendProvider(s.resend_api_key, s.email_from)
    if s.email_provider == "smtp":
        return SmtpProvider(s.smtp_host, s.smtp_port, s.smtp_user, s.smtp_password, s.email_from)
    return ConsoleProvider()
