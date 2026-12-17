"""One place that decides how log lines look, so the API, the worker and the migrations all print the same readable lines."""

import logging
import sys

from app.core.config import get_settings

_MARK = "_commerce_log_handler"
_NOISY = ("httpx", "httpcore", "watchfiles", "multipart", "asyncio")


def setup_logging(level: str | None = None) -> None:
    """Safe to call more than once. Level comes from LOG_LEVEL (default INFO); LOG_SQL=true also prints every SQL statement."""
    settings = get_settings()
    lvl = getattr(logging, (level or settings.log_level).upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(lvl)
    if not any(getattr(h, _MARK, False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S"))
        setattr(handler, _MARK, True)
        root.addHandler(handler)
    for name in _NOISY:
        logging.getLogger(name).setLevel(max(lvl, logging.WARNING))
    logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO if settings.log_sql else logging.WARNING)
