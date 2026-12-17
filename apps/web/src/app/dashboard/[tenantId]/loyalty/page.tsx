import Link from "next/link";
import { notFound } from "next/navigation";
import { adjustLoyaltyPoints, saveLoyaltySettings } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Data = {
  settings: { enabled: boolean; earn_pct: number; min_redeem_points: number; referrals_enabled: boolean; referrer_points: number; referred_points: number; referrer_monthly_cap: number };
  point_value_minor: number;
  summary: { members_with_points: number; points_outstanding: number; liability_minor: number; points_earned: number; points_redeemed: number; points_taken_back: number; referral_points_given: number; manual_adjustments: number; referrals: { pending: number; rewarded: number; capped: number } };
};

export default async function Loyalty({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const sp = await searchParams;
  const r = await authed<Data>(`/tenants/${tenantId}/loyalty`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const { settings: s, summary: m } = r.data;
  const num = (id: string, label: string, value: number, min: number, max: number, hint?: string) => (
    <>
      <label htmlFor={id}>{label}</label>
      <input id={id} name={id} type="number" min={min} max={max} defaultValue={value} required style={{ ...field, width: "9rem" }} />
      {hint ? <p style={{ color: "#555", marginTop: 0 }}>{hint}</p> : null}
    </>
  );
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Rewards and referrals</h1>
      <p>Signed-in shoppers earn points on paid orders. One point is worth {formatMoney(r.data.point_value_minor, "KES")} off. Shoppers turn points into a one-time discount code. Guests who check out without an account earn nothing.</p>
      {sp.error ? <div role="alert" style={errorBox}>{sp.error}</div> : null}
      {sp.saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <h2>Where it stands</h2>
      <div style={card}>
        <p>Points outstanding: <strong>{m.points_outstanding}</strong> (a promise of up to <strong>{formatMoney(m.liability_minor, "KES")}</strong> in discounts) across {m.members_with_points} shoppers.</p>
        <p>Earned {m.points_earned} · redeemed {m.points_redeemed} · taken back for refunds {m.points_taken_back} · from referrals {m.referral_points_given} · adjusted by hand {m.manual_adjustments}</p>
        <p>Referrals: {m.referrals.rewarded} rewarded, {m.referrals.pending} waiting for a first order, {m.referrals.capped} over the monthly limit.</p>
      </div>

      <h2>Settings</h2>
      <form action={saveLoyaltySettings} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label><input type="checkbox" name="enabled" defaultChecked={s.enabled} /> Rewards programme on</label>
        {num("earn_pct", "Points earned, as % of what the shopper pays for goods (1 to 20)", s.earn_pct, 1, 20, "Worked out after discounts and without delivery, rounded down to whole points.")}
        {num("min_redeem_points", "Smallest number of points that can be redeemed", s.min_redeem_points, 1, 100000)}
        <label><input type="checkbox" name="referrals_enabled" defaultChecked={s.referrals_enabled} /> Referrals on (needs rewards on)</label>
        {num("referrer_points", "Points for the shopper who invited a friend", s.referrer_points, 0, 10000)}
        {num("referred_points", "Welcome points for the friend", s.referred_points, 0, 10000)}
        {num("referrer_monthly_cap", "Most referral rewards one shopper can get in 30 days", s.referrer_monthly_cap, 1, 100, "The friend still gets their welcome points after this limit.")}
        <p style={{ color: "#555" }}>Points do not expire. Turning the programme off stops new points and new codes; codes already made keep working until they run out (90 days).</p>
        <button type="submit" style={button}>Save</button>
      </form>

      <h2>Add or remove points by hand</h2>
      <form action={adjustLoyaltyPoints} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="email">Shopper's email</label>
        <input id="email" name="email" type="email" required style={field} />
        <label htmlFor="points">Points (use a minus sign to remove)</label>
        <input id="points" name="points" type="number" required style={{ ...field, width: "9rem" }} />
        <label htmlFor="note">Reason (kept in the record)</label>
        <input id="note" name="note" required minLength={3} maxLength={200} style={field} />
        <button type="submit" style={button}>Apply</button>
      </form>
    </main>
  );
}
