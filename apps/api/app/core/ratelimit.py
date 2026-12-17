import logging
import threading
import time

log = logging.getLogger("ratelimit")


class FixedWindowLimiter:
    """In-process limiter. Correct for one API instance; with several instances each keeps its own
    counts, so move this to Redis before scaling out (noted in docs/status.md)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, tuple[float, int]] = {}

    def allow(self, key: str, limit: int, window_seconds: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            if len(self._hits) > 10_000:  # drop expired windows so memory stays bounded
                self._hits = {k: v for k, v in self._hits.items() if now - v[0] < window_seconds}
            start, count = self._hits.get(key, (now, 0))
            if now - start >= window_seconds:
                start, count = now, 0
            if count >= limit:
                self._hits[key] = (start, count)
                return False
            self._hits[key] = (start, count + 1)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisWindowLimiter:
    """Fixed window counters in Redis so every API instance shares them. The key is created with its expiry first
    (SET NX EX) and only then incremented, so a crash between the two can never leave a counter that never expires."""

    def __init__(self, client, prefix: str = "rl:") -> None:
        self._r = client
        self._prefix = prefix

    def allow(self, key: str, limit: int, window_seconds: int, now: float | None = None) -> bool:
        k = self._prefix + key
        self._r.set(k, 0, ex=window_seconds, nx=True)
        return int(self._r.incr(k)) <= limit

    def reset(self) -> None:
        for k in list(self._r.scan_iter(self._prefix + "*")):
            self._r.delete(k)


class Limiter:
    """What the rest of the app imports. Uses Redis when REDIS_URL is set; if Redis is missing or down it falls back to
    the per-instance counters (and says so once in the log) rather than refusing every request or allowing everything."""

    def __init__(self) -> None:
        self._local = FixedWindowLimiter()
        self._shared = None
        self._tried = False
        self._warned = False

    def _backend(self):
        if not self._tried:
            self._tried = True
            from app.core.config import get_settings

            url = get_settings().redis_url
            if url:
                try:
                    import redis  # imported here so the app still starts where the package is not installed

                    self._shared = RedisWindowLimiter(redis.Redis.from_url(url, socket_timeout=0.25, socket_connect_timeout=0.25))
                except Exception:  # noqa: BLE001
                    log.warning("Redis rate limiting unavailable; using per-instance counters")
        return self._shared

    def use(self, shared) -> None:
        """For tests: install a shared backend directly."""
        self._shared, self._tried = shared, True

    def allow(self, key: str, limit: int, window_seconds: int, now: float | None = None) -> bool:
        shared = self._backend()
        if shared is not None:
            try:
                return shared.allow(key, limit, window_seconds)
            except Exception:  # noqa: BLE001
                if not self._warned:
                    self._warned = True
                    log.warning("Redis rate limiter failed; falling back to per-instance counters")
        return self._local.allow(key, limit, window_seconds, now)

    def reset(self) -> None:
        self._local.reset()
        if self._shared is not None:
            try:
                self._shared.reset()
            except Exception:  # noqa: BLE001
                pass


limiter = Limiter()
