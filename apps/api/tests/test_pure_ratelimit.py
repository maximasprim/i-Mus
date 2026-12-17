import unittest

from app.core.ratelimit import FixedWindowLimiter, Limiter, RedisWindowLimiter


class FakeRedis:
    """Just enough of redis-py: set(nx, ex), incr, scan_iter, delete. Expiry is checked against a fake clock."""

    def __init__(self):
        self.data, self.expires, self.now = {}, {}, 0.0

    def _live(self, k):
        if k in self.expires and self.now >= self.expires[k]:
            self.data.pop(k, None)
            self.expires.pop(k, None)
        return k in self.data

    def set(self, k, v, ex=None, nx=False):
        if nx and self._live(k):
            return None
        self.data[k] = v
        if ex:
            self.expires[k] = self.now + ex
        return True

    def incr(self, k):
        self._live(k)
        self.data[k] = int(self.data.get(k, 0)) + 1
        return self.data[k]

    def scan_iter(self, pattern):
        return [k for k in list(self.data) if k.startswith(pattern.rstrip("*"))]

    def delete(self, k):
        self.data.pop(k, None)
        self.expires.pop(k, None)


class Broken:
    def set(self, *a, **k): raise ConnectionError("down")
    incr = set
    scan_iter = set
    delete = set


class Local(unittest.TestCase):
    def test_window(self):
        l = FixedWindowLimiter()
        self.assertEqual([l.allow("k", 2, 60, now=0) for _ in range(3)], [True, True, False])
        self.assertTrue(l.allow("k", 2, 60, now=61))


class Shared(unittest.TestCase):
    def test_limit_and_expiry(self):
        r = FakeRedis()
        l = RedisWindowLimiter(r)
        self.assertEqual([l.allow("k", 3, 60) for _ in range(4)], [True, True, True, False])
        r.now = 61
        self.assertTrue(l.allow("k", 3, 60))

    def test_two_instances_share_one_count(self):
        r = FakeRedis()
        a, b = RedisWindowLimiter(r), RedisWindowLimiter(r)
        self.assertEqual([a.allow("k", 2, 60), b.allow("k", 2, 60), a.allow("k", 2, 60)], [True, True, False])

    def test_counter_always_has_an_expiry(self):
        r = FakeRedis()
        RedisWindowLimiter(r).allow("k", 5, 60)
        self.assertIn("rl:k", r.expires)

    def test_reset(self):
        r = FakeRedis()
        l = RedisWindowLimiter(r)
        l.allow("k", 1, 60)
        l.reset()
        self.assertTrue(l.allow("k", 1, 60))


class Facade(unittest.TestCase):
    def test_uses_shared_backend_when_installed(self):
        f = Limiter()
        f.use(RedisWindowLimiter(FakeRedis()))
        self.assertEqual([f.allow("k", 1, 60), f.allow("k", 1, 60)], [True, False])

    def test_redis_outage_falls_back_to_local_counters_not_an_error(self):
        f = Limiter()
        f.use(RedisWindowLimiter(Broken()))
        self.assertEqual([f.allow("k", 1, 60, now=0), f.allow("k", 1, 60, now=1)], [True, False])
        f.reset()  # must not raise either

    def test_no_backend_is_plain_local(self):
        f = Limiter()
        f.use(None)
        self.assertEqual([f.allow("k", 1, 60), f.allow("k", 1, 60)], [True, False])


if __name__ == "__main__":
    unittest.main()
