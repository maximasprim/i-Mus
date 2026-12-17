"""Telling a person when the background worker is struggling. Pure decisions plus one small sender.
The worker's results otherwise only go to the log, which nobody reads until something is already wrong."""
import logging
from datetime import datetime, timedelta

log = logging.getLogger("worker")

COOLDOWN = timedelta(hours=1)  # at most one alert email an hour, however long the trouble lasts
PROBLEM_KEYS = ("tenant_errors", "payments_needs_review", "invoices_review")


def problems(totals: dict) -> dict[str, int]:
    """The counts in a worker pass that mean a human should look."""
    return {k: int(totals.get(k, 0)) for k in PROBLEM_KEYS if int(totals.get(k, 0)) > 0}


def should_alert(found: dict[str, int], last_sent: datetime | None, now: datetime, *, crashed: bool = False) -> bool:
    if not found and not crashed:
        return False
    return last_sent is None or now - last_sent >= COOLDOWN


def message(found: dict[str, int], *, crashed: str | None = None) -> tuple[str, str]:
    lines = []
    if crashed:
        lines.append(f"The background worker pass failed completely: {crashed[:300]}")
    labels = {
        "tenant_errors": "jobs that raised an error (details are in the worker log)",
        "payments_needs_review": "M-Pesa payments held for a person to review",
        "invoices_review": "subscription invoices held for a person to review",
    }
    lines += [f"- {n} {labels[k]}" for k, n in found.items()]
    body = "\n".join(lines) + "\n\nThis message is sent at most once an hour while the trouble lasts. See docs/operations.md for what to check."
    return "Worker needs attention", body


def send(to: str, found: dict[str, int], *, crashed: str | None = None) -> bool:
    """Sends the alert straight through the email provider (not the outbox, which may be part of the problem). Never raises."""
    from app.notifications.providers import get_email_provider

    subject, body = message(found, crashed=crashed)
    try:
        get_email_provider().send(to, subject, body)
        return True
    except Exception:
        log.exception("could not send the worker alert email")
        return False
