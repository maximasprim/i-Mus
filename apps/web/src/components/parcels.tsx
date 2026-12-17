import { card } from "@/lib/ui";
import type { Lang } from "@/lib/lang";

export type Parcel = { id: string; carrier: string; tracking_number: string | null; tracking_url: string | null; status: string; shipped_at: string; delivered_at: string | null };

const T = {
  en: { h: "Delivery", shipped: "On its way", delivered: "Delivered", returned: "Returned", number: "Tracking number", track: "Track this parcel", parcel: (n: number, of: number) => `Parcel ${n} of ${of}`, sent: "Sent" },
  sw: { h: "Usafirishaji", shipped: "Iko njiani", delivered: "Imefikishwa", returned: "Imerudishwa", number: "Namba ya ufuatiliaji", track: "Fuatilia kifurushi", parcel: (n: number, of: number) => `Kifurushi ${n} kati ya ${of}`, sent: "Kilitumwa" },
} as const;

/** Shows the parcels sent for an order. Renders nothing before anything has shipped. */
export function Parcels({ parcels, lang }: { parcels?: Parcel[]; lang: Lang }) {
  if (!parcels || parcels.length === 0) return null;
  const t = T[lang === "sw" ? "sw" : "en"];
  const label: Record<string, string> = { shipped: t.shipped, delivered: t.delivered, returned: t.returned };
  const locale = lang === "sw" ? "sw-KE" : "en-KE";
  return (
    <section aria-labelledby="parcels-h" style={card}>
      <h2 id="parcels-h">{t.h}</h2>
      {parcels.map((p, n) => (
        <div key={p.id} style={{ marginBottom: ".6rem" }}>
          <strong>{parcels.length > 1 ? `${t.parcel(n + 1, parcels.length)}: ` : ""}{p.carrier}</strong> · {label[p.status] ?? p.status}
          <div>{t.sent} {new Date(p.shipped_at).toLocaleDateString(locale)}{p.delivered_at ? ` · ${t.delivered} ${new Date(p.delivered_at).toLocaleDateString(locale)}` : ""}</div>
          {p.tracking_number ? <div>{t.number}: {p.tracking_number}</div> : null}
          {p.tracking_url ? <div><a href={p.tracking_url} target="_blank" rel="noopener noreferrer">{t.track}</a></div> : null}
        </div>
      ))}
    </section>
  );
}
