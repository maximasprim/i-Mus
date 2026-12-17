import unittest
from datetime import datetime, timedelta, timezone

from app.ops import rules as r

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)


def shop(i=1, **kw):
    base = {"id": f"id{i}", "slug": f"shop{i}", "name": f"Shop {i}", "status": "active", "created_at": NOW - timedelta(days=60), "published": True, "onboarding_step": "review",
            "sub_status": "active", "trial_ends_at": None, "paid": True, "products": 5, "orders_30d": 10, "payments_review": 0,
            "ai_calls": 0, "ai_errors": 0, "ai_counted": 0, "ai_cost_micros": 0, "ai_limit": 300}
    base.update(kw)
    return base


GLOBAL = {"email_failed": 0, "email_stuck": 0, "invoices_review": 0, "domains_unverified": 0}


class Rules(unittest.TestCase):
    def test_quiet_platform(self):
        s = r.summarise([shop(1), shop(2)], GLOBAL, NOW)
        self.assertEqual(s["attention"], 0)
        self.assertEqual(s["headline"], "Nothing needs attention.")

    def test_onboarding_bottleneck(self):
        t = [shop(i, published=False, onboarding_step="products", created_at=NOW - timedelta(days=10 + i)) for i in range(3)]
        t.append(shop(9, published=False, onboarding_step="plan", created_at=NOW - timedelta(days=20)))
        t.append(shop(10, published=False, created_at=NOW - timedelta(days=2)))  # too new to be stuck
        f = r.onboarding(t, NOW)[0]
        self.assertEqual(f["by_step"], {"plan": 1, "products": 3})
        self.assertIn("'products'", f["detail"])
        self.assertEqual(f["tenants"][0]["slug"], "shop9")  # oldest first

    def test_churn_signals(self):
        t = [shop(1, sub_status="past_due"), shop(2, sub_status="trialing", trial_ends_at=NOW + timedelta(days=3), orders_30d=0),
             shop(3, orders_30d=0), shop(4, sub_status="trialing", trial_ends_at=NOW + timedelta(days=30))]
        ids = {f["id"] for f in r.churn(t, NOW)}
        self.assertEqual(ids, {"past_due", "trial_ending", "paying_but_quiet"})

    def test_unpaid_plan_is_not_a_churn_risk_for_being_quiet(self):
        self.assertEqual(r.churn([shop(1, paid=False, orders_30d=0)], NOW), [])

    def test_ai_spend_and_quota(self):
        t = [shop(1, ai_cost_micros=2_500_000, ai_counted=250), shop(2, ai_cost_micros=500_000, ai_counted=10)]
        ids = {f["id"]: f for f in r.ai_spend(t)}
        self.assertEqual(ids["ai_spend"]["total_usd"], 3.0)
        self.assertEqual([x["slug"] for x in ids["ai_near_quota"]["tenants"]], ["shop1"])

    def test_unlimited_plan_never_near_quota(self):
        self.assertEqual([f["id"] for f in r.ai_spend([shop(1, ai_limit=None, ai_counted=9999)])], [])

    def test_usage_spike_needs_enough_shops_and_calls(self):
        t = [shop(1, ai_calls=400), shop(2, ai_calls=20), shop(3, ai_calls=30), shop(4, ai_calls=25)]
        self.assertEqual([f["id"] for f in r.usage_anomalies(t)], ["ai_spike"])
        self.assertEqual(r.usage_anomalies(t[:2]), [])

    def test_failing_ai(self):
        t = [shop(1, ai_calls=20, ai_errors=10), shop(2, ai_calls=5, ai_errors=5)]
        self.assertEqual([x["slug"] for x in r.usage_anomalies(t)[0]["tenants"]], ["shop1"])

    def test_integrations(self):
        g = {**GLOBAL, "email_failed": 2, "invoices_review": 1}
        ids = {f["id"] for f in r.integrations(g, [shop(1, payments_review=3)])}
        self.assertEqual(ids, {"email_failed", "invoices_review", "payments_review"})

    def test_lists_are_capped_and_hold_no_personal_data(self):
        t = [shop(i, sub_status="past_due") for i in range(30)]
        f = r.churn(t, NOW)[0]
        self.assertEqual(len(f["tenants"]), r.LIST_CAP)
        self.assertEqual(set(f["tenants"][0]), {"id", "slug", "name"})

    def test_attention_sorted_before_info(self):
        t = [shop(1, sub_status="past_due", ai_cost_micros=1_000_000)]
        sev = [f["severity"] for f in r.summarise(t, GLOBAL, NOW)["findings"]]
        self.assertEqual(sev, sorted(sev, key=lambda s: {"attention": 0, "info": 1}[s]))


if __name__ == "__main__":
    unittest.main()
