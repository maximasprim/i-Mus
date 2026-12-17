import type { Metadata } from "next";
import Link from "next/link";
import { apiCall, formatMoney } from "@/lib/api";
import { siteUi } from "@/content/site-ui";
import { getLang } from "@/lib/lang";

export async function generateMetadata(): Promise<Metadata> {
  const lang = await getLang();
  return { title: siteUi(lang).pricing.metaTitle, description: lang === "sw" ? "Linganisha vifurushi. Bei na mipaka vinatoka moja kwa moja kwenye vifurushi vya sasa vya jukwaa." : "Compare plans. Prices and limits come straight from the platform's current plans." };
}

type Plan = { code: string; name: string; currency: string; price_monthly_minor: number; price_annual_minor: number; trial_days: number; limits: Record<string, number | null>; features: Record<string, boolean> };


// Plans are read live, so this page can never disagree with what billing charges.
export default async function Pricing() {
  const t = siteUi(await getLang()).pricing;
  const unlimited = (v: number | null | undefined) => (v === null || v === undefined ? t.unlimited : v.toLocaleString("en-KE"));
  const r = await apiCall<Plan[]>("/plans");
  const plans = r.ok ? r.data : [];
  return (
    <>
      <section className="section">
        <div className="wrap fade">
          <h1 style={{ fontSize: "clamp(1.8rem,4vw,2.6rem)", margin: "0 0 .75rem" }}>{t.title}</h1>
          <p className="lead">{t.lead}</p>
        </div>
      </section>
      <section className="wrap" style={{ paddingBottom: "3rem" }}>
        {plans.length === 0 ? <p role="status">{t.unavailable} <Link href="/contact">{t.contactUs}</Link>.</p> : (
          <div className="grid">
            {plans.map((p) => (
              <div key={p.code} className="card fade">
                <h2>{p.name}</h2>
                <p style={{ fontSize: "1.8rem", margin: ".25rem 0" }}>{p.price_monthly_minor === 0 ? t.free : `${formatMoney(p.price_monthly_minor, p.currency)} ${t.perMonth}`}</p>
                {p.price_annual_minor > 0 ? <p style={{ color: "var(--muted)", margin: 0 }}>{t.or} {formatMoney(p.price_annual_minor, p.currency)} {t.aYear}</p> : null}
                {p.trial_days > 0 ? <p>{t.trial(p.trial_days)}</p> : null}
                <ul className="tick">
                  <li>{unlimited(p.limits.max_products)} {t.products}</li>
                  <li>{unlimited(p.limits.max_staff)} {t.staff(p.limits.max_staff)}</li>
                  <li>{unlimited(p.limits.ai_requests_per_month)} {t.ai}</li>
                  {p.features.custom_domain ? <li>{t.domain}</li> : null}
                  {p.features.marketplace ? <li>{t.marketplace}</li> : null}
                </ul>
                <Link className="btn" href="/register">{p.price_monthly_minor === 0 ? t.startFree : t.choose(p.name)}</Link>
              </div>
            ))}
          </div>
        )}
        <p style={{ color: "var(--muted)" }}>{t.foot} <Link href="/contact">{t.talkToUs}</Link>.</p>
      </section>
    </>
  );
}
