import Link from "next/link";
import { redeemPoints } from "@/app/storefront/account-actions";
import { formatMoney } from "@/lib/api";
import { getLang } from "@/lib/lang";
import { asShopper, requireShopper } from "@/lib/shopper";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

type Data = {
  enabled: boolean; balance?: number; point_value_minor?: number; earn_pct?: number; min_redeem_points?: number;
  history?: { kind: string; points: number; note: string; at: string }[];
  codes?: { code: string; points: number; value_minor: number; usable: boolean; valid_until: string | null }[];
  referrals_enabled?: boolean;
  referral?: { code: string; link: string; referrer_points: number; referred_points: number; pending: number; rewarded: number };
};

const T = {
  en: {
    h: "Rewards", back: "← My account", off: "This shop does not have a rewards programme.", balance: "Your points", worth: (v: string) => `Each point is worth ${v} off.`,
    earn: (p: number) => `You earn points worth ${p}% of what you pay, once the order is paid. Points for a refunded order are taken back in the same share.`,
    redeemH: "Use your points", redeemHelp: (min: number) => `Turn points into a one-time discount code (at least ${min}). Enter it at checkout. If the order is cancelled the code works again.`,
    points: "Points", makeCode: "Make my code", codes: "Your codes", usable: "Ready to use", used: "Used or expired", until: "until", history: "Recent activity", none: "Nothing yet.", saved: "Your code is ready below.",
    refH: "Invite a friend", refBody: (a: number, b: number) => `When a friend joins with your link and pays for their first order, you get ${a} points and they get ${b}.`, link: "Your link", friends: (p: number, r: number) => `${r} friend(s) rewarded, ${p} waiting for a first order.`,
    kinds: { earn: "Order", redeem: "Code made", refund: "Refund", referral: "Referral", adjust: "Adjustment" } as Record<string, string>,
  },
  sw: {
    h: "Zawadi", back: "← Akaunti yangu", off: "Duka hili halina mpango wa zawadi.", balance: "Pointi zako", worth: (v: string) => `Kila pointi ina thamani ya punguzo la ${v}.`,
    earn: (p: number) => `Unapata pointi zenye thamani ya ${p}% ya unacholipa, agizo likishalipwa. Pointi za agizo lililorejeshewa pesa hupunguzwa kwa sehemu ileile.`,
    redeemH: "Tumia pointi zako", redeemHelp: (min: number) => `Geuza pointi kuwa msimbo wa punguzo wa mara moja (angalau ${min}). Uuweke wakati wa kulipa. Agizo likighairiwa, msimbo unafanya kazi tena.`,
    points: "Pointi", makeCode: "Tengeneza msimbo wangu", codes: "Misimbo yako", usable: "Tayari kutumika", used: "Imetumika au imeisha muda", until: "hadi", history: "Shughuli za hivi karibuni", none: "Hakuna bado.", saved: "Msimbo wako uko tayari hapa chini.",
    refH: "Mkaribishe rafiki", refBody: (a: number, b: number) => `Rafiki akijiunga kwa kiungo chako na kulipia agizo lake la kwanza, wewe unapata pointi ${a} na yeye pointi ${b}.`, link: "Kiungo chako", friends: (p: number, r: number) => `Marafiki ${r} wamepewa zawadi, ${p} wanasubiri agizo la kwanza.`,
    kinds: { earn: "Agizo", redeem: "Msimbo umetengenezwa", refund: "Marejesho", referral: "Mwaliko", adjust: "Marekebisho" } as Record<string, string>,
  },
} as const;

export default async function Rewards({ searchParams }: { searchParams: Promise<{ error?: string; saved?: string }> }) {
  const sp = await searchParams;
  await requireShopper();
  const lang = await getLang();
  const t = T[lang === "sw" ? "sw" : "en"];
  const r = await asShopper<Data>("/storefront/loyalty");
  const d = r.ok ? r.data : { enabled: false };
  const money = (n: number) => formatMoney(n, "KES");
  const locale = lang === "sw" ? "sw-KE" : "en-KE";
  return (
    <main style={page}>
      <p><Link href="/account">{t.back}</Link></p>
      <h1>{t.h}</h1>
      {sp.error ? <div role="alert" style={errorBox}>{sp.error}</div> : null}
      {sp.saved ? <div role="status" style={okBox}>{t.saved}</div> : null}
      {!d.enabled ? <p>{t.off}</p> : (
        <>
          <section aria-labelledby="bal" style={card}>
            <h2 id="bal">{t.balance}</h2>
            <p style={{ fontSize: "1.8rem", margin: 0 }}><strong>{d.balance}</strong></p>
            <p>{t.worth(money(d.point_value_minor ?? 100))}</p>
            <p style={{ color: "#555" }}>{t.earn(d.earn_pct ?? 0)}</p>
          </section>

          <section aria-labelledby="red" style={card}>
            <h2 id="red">{t.redeemH}</h2>
            <p>{t.redeemHelp(d.min_redeem_points ?? 1)}</p>
            <form action={redeemPoints}>
              <label htmlFor="points">{t.points}</label>
              <input id="points" name="points" type="number" inputMode="numeric" min={d.min_redeem_points ?? 1} max={Math.max(d.balance ?? 0, 1)} defaultValue={d.balance && d.balance >= (d.min_redeem_points ?? 1) ? d.balance : undefined} required style={{ ...field, width: "9rem" }} />
              <button type="submit" style={button}>{t.makeCode}</button>
            </form>
          </section>

          {d.codes && d.codes.length > 0 ? (
            <section aria-labelledby="codes" style={card}>
              <h2 id="codes">{t.codes}</h2>
              <ul>
                {d.codes.map((c) => (
                  <li key={c.code}><strong style={{ fontFamily: "monospace" }}>{c.code}</strong> · {money(c.value_minor)} · {c.usable ? t.usable : t.used}{c.usable && c.valid_until ? ` ${t.until} ${new Date(c.valid_until).toLocaleDateString(locale)}` : ""}</li>
                ))}
              </ul>
            </section>
          ) : null}

          {d.referral ? (
            <section aria-labelledby="ref" style={card}>
              <h2 id="ref">{t.refH}</h2>
              <p>{t.refBody(d.referral.referrer_points, d.referral.referred_points)}</p>
              <p>{t.link}: <input readOnly aria-label={t.link} value={d.referral.link} style={{ ...field, width: "100%" }} /></p>
              <p style={{ color: "#555" }}>{t.friends(d.referral.pending, d.referral.rewarded)}</p>
            </section>
          ) : null}

          <section aria-labelledby="hist" style={card}>
            <h2 id="hist">{t.history}</h2>
            {!d.history || d.history.length === 0 ? <p>{t.none}</p> : (
              <ul>{d.history.map((h, n) => <li key={n}>{new Date(h.at).toLocaleDateString(locale)} · {t.kinds[h.kind] ?? h.kind}{h.note ? ` (${h.note})` : ""}: <strong>{h.points > 0 ? "+" : ""}{h.points}</strong></li>)}</ul>
            )}
          </section>
        </>
      )}
    </main>
  );
}
