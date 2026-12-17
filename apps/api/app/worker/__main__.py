"""Run with:  python -m app.worker          (loop)
              python -m app.worker --once   (single pass, for cron or debugging)

One process is enough to start. Several can run side by side: the jobs skip rows another worker holds."""
import logging
import sys
import time

from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.db import get_engine, utcnow
from app.core.logs import setup_logging
from app.payments.daraja import get_daraja
from app.worker import alerts
from app.worker.jobs import run_once


def main() -> None:
    setup_logging()
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    settings = get_settings()
    interval = settings.worker_interval_seconds
    last_alert = None
    log = logging.getLogger("worker")
    while True:
        result, crashed = {}, None
        try:
            result = run_once(factory, get_daraja())
            log.info("pass complete: %s", result)
        except Exception as exc:  # a pass must never end the process; the next pass tries again
            crashed = f"{type(exc).__name__}: {exc}"
            log.exception("worker pass crashed")
        found = alerts.problems(result)
        now = utcnow()
        if settings.ops_alert_email and alerts.should_alert(found, last_alert, now, crashed=bool(crashed)):
            if alerts.send(settings.ops_alert_email, found, crashed=crashed):
                last_alert = now
        if "--once" in sys.argv:
            return
        time.sleep(interval)


if __name__ == "__main__":
    main()
