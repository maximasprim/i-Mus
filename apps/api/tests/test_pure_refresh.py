import unittest
from datetime import datetime, timedelta, timezone

from app.iam import refresh_rules as r

NOW = datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)


def judge(**kw):
    base = dict(now=NOW, expires_at=NOW + timedelta(days=1), used_at=None, revoked_at=None, row_version=0, user_version=0, user_active=True)
    base.update(kw)
    return r.judge(**base)


class TestRefreshRules(unittest.TestCase):
    def test_fresh_token_is_ok(self):
        self.assertEqual(judge(), "ok")

    def test_expired(self):
        self.assertEqual(judge(expires_at=NOW - timedelta(seconds=1)), "expired")
        self.assertEqual(judge(expires_at=NOW), "expired")

    def test_used_token_outside_grace_ends_the_family(self):
        self.assertEqual(judge(used_at=NOW - timedelta(minutes=5)), "reuse")

    def test_used_token_inside_grace_is_refused_but_not_an_attack(self):
        self.assertEqual(judge(used_at=NOW - timedelta(seconds=3)), "grace")

    def test_revoked_wins_over_everything(self):
        self.assertEqual(judge(revoked_at=NOW, used_at=NOW - timedelta(days=1), user_active=False), "revoked")

    def test_stale_after_password_reset(self):
        self.assertEqual(judge(row_version=0, user_version=1), "stale")

    def test_inactive_user(self):
        self.assertEqual(judge(user_active=False), "inactive")

    def test_naive_datetimes_from_sqlite(self):
        naive = NOW.replace(tzinfo=None)
        self.assertEqual(judge(expires_at=naive + timedelta(days=1), used_at=naive - timedelta(minutes=5)), "reuse")

    def test_expiry_is_idle_ttl_but_capped_by_family_lifetime(self):
        self.assertEqual(r.next_expiry(NOW, NOW), NOW + r.IDLE_TTL)
        old = NOW - r.FAMILY_TTL + timedelta(days=2)
        self.assertEqual(r.next_expiry(NOW, old), old + r.FAMILY_TTL)


class TestDevices(unittest.TestCase):
    def test_labels(self):
        cases = {
            "Mozilla/5.0 (Linux; Android 14; SM-A546B) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36": "Chrome on Android",
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Version/17.5 Mobile/15E148 Safari/604.1": "Safari on iOS",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36 Edg/126.0": "Edge on Windows",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7; rv:127.0) Gecko/20100101 Firefox/127.0": "Firefox on macOS",
            "curl/8.5.0": "Script or app", "": "Unknown device", None: "Unknown device", "weird": "Browser",
        }
        for ua, want in cases.items():
            self.assertEqual(r.device_label(ua), want, ua)

    def row(self, fam, **kw):
        base = dict(family_id=fam, user_agent="curl/8", ip="1.2.3.4", family_started_at=NOW - timedelta(days=3), created_at=NOW - timedelta(hours=1),
                    expires_at=NOW + timedelta(days=5), revoked_at=None)
        base.update(kw)
        return base

    def test_view_hides_ended_and_expired_and_marks_current(self):
        rows = [self.row("a"), self.row("b", revoked_at=NOW), self.row("c", expires_at=NOW - timedelta(seconds=1)), self.row("d", created_at=NOW - timedelta(minutes=5))]
        v = r.sessions_view(rows, now=NOW, current_family="d")
        self.assertEqual([x["id"] for x in v], ["d", "a"])  # newest activity first
        self.assertTrue(v[0]["current"] and not v[1]["current"])

    def test_naive_dates(self):
        n = NOW.replace(tzinfo=None)
        v = r.sessions_view([self.row("a", family_started_at=n, created_at=n, expires_at=n + timedelta(days=1))], now=NOW)
        self.assertEqual(len(v), 1)


if __name__ == "__main__":
    unittest.main()
