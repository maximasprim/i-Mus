"""Pure rules for the platform operations summary shown to superadmins. Input is aggregate counts per shop (no customer
data, no message text, no emails); output is plain findings. Deterministic and read-only: no AI, and nothing here acts on a shop."""

import statistics
from datetime import datetime, timedelta

STUCK_DAYS = 7
TRIAL_WINDOW_DAYS = 7
QUOTA_NEAR = 0.8
USAGE_SPIKE_FACTOR, USAGE_SPIKE_MIN_CALLS, USAGE_SPIKE_MIN_SHOPS = 5, 50, 3
AI_ERROR_RATE, AI_ERROR_MIN_CALLS = 0.3, 10
LIST_CAP = 10


def _ref(t: dict) -> dict:
    return {"id": t["id"], "slug": t["slug"], "name": t["name"]}


def _finding(fid: str, category: str, severity: str, title: str, detail: str, tenants: list[dict] | None = None, extra: dict | None = None) -> dict:
    return {"id": fid, "category": category, "severity": severity, "title": title, "detail": detail,
            "tenants": [_ref(t) for t in (tenants or [])[:LIST_CAP]], **(extra or {})}


def onboarding(tenants: list[dict], now: datetime) -> list[dict]:
    """Shops that signed up but never went live, grouped by the step they are on."""
    stuck = [t for t in tenants if t["status"] in ("pending", "active") and not t["published"] and now - t["created_at"] >= timedelta(days=STUCK_DAYS)]
    if not stuck:
        return []
    by_step: dict[str, int] = {}
    for t in stuck:
        by_step[t["onboarding_step"]] = by_step.get(t["onboarding_step"], 0) + 1
    worst = max(by_step, key=lambda s: (by_step[s], s))
    stuck.sort(key=lambda t: t["created_at"])
    return [_finding(
        "onboarding_stuck", "onboarding", "attention", f"{len(stuck)} shop(s) have not gone live after {STUCK_DAYS}+ days",
        f"Most are stuck on the '{worst}' step ({by_step[worst]}).", stuck, {"by_step": dict(sorted(by_step.items()))},
    )]


def churn(tenants: list[dict], now: datetime) -> list[dict]:
    out = []
    past_due = [t for t in tenants if t["sub_status"] == "past_due"]
    if past_due:
        out.append(_finding("past_due", "churn", "attention", f"{len(past_due)} subscription(s) are past due", "Payment for the plan is overdue.", past_due))
    ending = [t for t in tenants if t["sub_status"] == "trialing" and t["trial_ends_at"] and timedelta(0) <= t["trial_ends_at"] - now <= timedelta(days=TRIAL_WINDOW_DAYS)]
    weak = [t for t in ending if t["products"] == 0 or t["orders_30d"] == 0]
    if ending:
        out.append(_finding(
            "trial_ending", "churn", "attention" if weak else "info", f"{len(ending)} trial(s) end within {TRIAL_WINDOW_DAYS} days",
            f"{len(weak)} of them have no products or no orders yet, so they are unlikely to convert without help.", weak or ending,
        ))
    quiet = [t for t in tenants if t["sub_status"] == "active" and t["paid"] and t["published"] and t["orders_30d"] == 0]
    if quiet:
        out.append(_finding("paying_but_quiet", "churn", "attention", f"{len(quiet)} paying shop(s) had no orders in 30 days", "A shop that earns nothing is likely to cancel.", quiet))
    return out


def ai_spend(tenants: list[dict]) -> list[dict]:
    total = sum(t["ai_cost_micros"] for t in tenants)
    spenders = sorted((t for t in tenants if t["ai_cost_micros"] > 0), key=lambda t: (-t["ai_cost_micros"], t["slug"]))
    out = []
    if spenders:
        top = ", ".join(f"{t['name']} (${t['ai_cost_micros'] / 1_000_000:.2f})" for t in spenders[:5])
        out.append(_finding("ai_spend", "ai_spend", "info", f"AI spend this month is about ${total / 1_000_000:.2f}", f"Largest: {top}. Estimated from token counts and the prices you configured.", spenders, {"total_usd": round(total / 1_000_000, 2)}))
    near = [t for t in tenants if t["ai_limit"] is not None and t["ai_limit"] > 0 and t["ai_counted"] / t["ai_limit"] >= QUOTA_NEAR]
    if near:
        out.append(_finding("ai_near_quota", "ai_spend", "info", f"{len(near)} shop(s) have used 80% or more of their AI allowance", "They will be told to wait or upgrade when it runs out.", near))
    return out


def usage_anomalies(tenants: list[dict]) -> list[dict]:
    out = []
    active = [t for t in tenants if t["ai_calls"] > 0]
    if len(active) >= USAGE_SPIKE_MIN_SHOPS:
        med = statistics.median(t["ai_calls"] for t in active)
        spikes = [t for t in active if t["ai_calls"] >= USAGE_SPIKE_MIN_CALLS and t["ai_calls"] >= USAGE_SPIKE_FACTOR * med]
        if spikes:
            out.append(_finding("ai_spike", "usage", "attention", f"{len(spikes)} shop(s) use AI far more than usual", f"At least {USAGE_SPIKE_FACTOR}x the typical shop ({int(med)} calls). Could be a busy shop or abuse of a public assistant.", spikes))
    failing = [t for t in tenants if t["ai_calls"] >= AI_ERROR_MIN_CALLS and t["ai_errors"] / t["ai_calls"] >= AI_ERROR_RATE]
    if failing:
        out.append(_finding("ai_failures", "usage", "attention", f"{len(failing)} shop(s) have many failing AI calls", "30% or more of their calls this month failed. Check the provider and the shop's prompts.", failing))
    return out


def integrations(global_counts: dict, tenants: list[dict]) -> list[dict]:
    out = []
    if global_counts["email_failed"] > 0:
        out.append(_finding("email_failed", "integrations", "attention", f"{global_counts['email_failed']} email(s) failed permanently", "Check the email provider settings and the last error in the outbox."))
    if global_counts["email_stuck"] > 0:
        out.append(_finding("email_stuck", "integrations", "attention", f"{global_counts['email_stuck']} email(s) have waited over an hour", "The worker may be down or the provider slow."))
    if global_counts["invoices_review"] > 0:
        out.append(_finding("invoices_review", "integrations", "attention", f"{global_counts['invoices_review']} subscription payment(s) need review", "A payment could not be matched automatically."))
    review = [t for t in tenants if t["payments_review"] > 0]
    if review:
        out.append(_finding("payments_review", "integrations", "attention", f"{sum(t['payments_review'] for t in review)} shop payment(s) need review across {len(review)} shop(s)", "M-Pesa results that could not be confirmed. The shop must check them; reconcile against Daraja.", review))
    if global_counts["domains_unverified"] > 0:
        out.append(_finding("domains_unverified", "integrations", "info", f"{global_counts['domains_unverified']} custom domain(s) unverified for over a week", "The shop may need help with its DNS record."))
    return out


def summarise(tenants: list[dict], global_counts: dict, now: datetime) -> dict:
    findings = onboarding(tenants, now) + churn(tenants, now) + usage_anomalies(tenants) + integrations(global_counts, tenants) + ai_spend(tenants)
    order = {"attention": 0, "info": 1}
    findings.sort(key=lambda f: (order[f["severity"]], f["category"], f["id"]))
    attention = sum(1 for f in findings if f["severity"] == "attention")
    headline = "Nothing needs attention." if attention == 0 else f"{attention} thing(s) need attention."
    return {
        "headline": headline, "attention": attention, "findings": findings,
        "shops": {"total": len(tenants), "active": sum(1 for t in tenants if t["status"] == "active"), "suspended": sum(1 for t in tenants if t["status"] == "suspended"),
                  "published": sum(1 for t in tenants if t["published"])},
    }
