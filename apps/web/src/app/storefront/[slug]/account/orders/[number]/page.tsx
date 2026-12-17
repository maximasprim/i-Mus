import { Parcels } from "@/components/parcels";
import Link from "next/link";
import { notFound } from "next/navigation";
import { formatMoney } from "@/lib/api";
import { asShopper, requireShopper, type ShopperOrder } from "@/lib/shopper";
import { accountText, orderStatus } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { card, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function MyOrder({ params }: { params: Promise<{ number: string }> }) {
  const { number } = await params;
  const n = Number(number);
  if (!Number.isInteger(n) || n < 1) notFound();
  const lang = await getLang();
  const t = accountText(lang);
  await requireShopper();
  const r = await asShopper<ShopperOrder>(`/storefront/account/orders/${n}`);
  if (!r.ok) notFound();
  const o = r.data;
  const money = (m: number) => formatMoney(m, o.currency);
  return (
    <main style={page}>
      <p><Link href="/account">{t.backToAccount}</Link></p>
      <h1>{t.order(o.number)}</h1>
      <p>{orderStatus(lang)[o.status] ?? o.status} · {t.placed} {new Date(o.placed_at).toLocaleDateString(lang === "sw" ? "sw-KE" : "en-KE")}</p>
      <Parcels parcels={o.shipments} lang={lang} />
      <section aria-labelledby="items-h" style={card}>
        <h2 id="items-h">{t.items}</h2>
        <ul>{o.items.map((i, k) => <li key={k}>{i.name} × {i.quantity} · {money(i.line_total_minor)}</li>)}</ul>
        <p>{o.discount_minor > 0 ? `− ${money(o.discount_minor)} · ` : ""}{o.delivery_fee_minor > 0 ? `+ ${money(o.delivery_fee_minor)} · ` : ""}<strong>{t.total}: {money(o.total_minor)}</strong></p>
      </section>
    </main>
  );
}
