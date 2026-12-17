import Link from "next/link";
import TableScroll from "@/components/table-scroll";
import { notFound } from "next/navigation";
import { authed } from "@/lib/session";
import { card, errorBox, page } from "@/lib/ui";

type Row = { id: string; name: string; price_minor: number; cost_price_minor: number; currency: string; margin_minor: number; margin_percent: number };
const money = (m: number, c: string) => `${c} ${(m / 100).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export default async function Margins({ params }: { params: Promise<{ tenantId: string }> }) {
  const { tenantId } = await params;
  const r = await authed<{ products: Row[]; without_cost: number }>(`/tenants/${tenantId}/margins`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const { products, without_cost: missing } = r.data;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Margins</h1>
      <p>What you keep on each sale of a published product, before delivery, payment fees and other costs. Thinnest first. Set a cost price on a product&apos;s edit page.</p>
      {missing > 0 ? <div style={card}>{missing} published {missing === 1 ? "product has" : "products have"} no cost price yet, so {missing === 1 ? "it is" : "they are"} not listed.</div> : null}
      {products.length === 0 ? <p>No products with a cost price.</p> : (
        <TableScroll label="Margins by product"><table style={{ borderCollapse: "collapse", width: "100%" }}>
          <caption style={{ textAlign: "left", paddingBottom: ".5rem" }}>Products by margin, lowest first</caption>
          <thead><tr>{["Product", "Price", "Cost", "You keep", "Margin"].map((h) => <th key={h} scope="col" style={{ textAlign: "left", borderBottom: "2px solid #ccc", padding: ".4rem" }}>{h}</th>)}</tr></thead>
          <tbody>
            {products.map((p) => (
              <tr key={p.id} style={{ background: p.margin_percent < 10 ? "#fef2f2" : undefined }}>
                <th scope="row" style={{ textAlign: "left", padding: ".4rem", fontWeight: 400 }}><Link href={`/dashboard/${tenantId}/products/${p.id}`}>{p.name}</Link></th>
                <td style={{ padding: ".4rem" }}>{money(p.price_minor, p.currency)}</td>
                <td style={{ padding: ".4rem" }}>{money(p.cost_price_minor, p.currency)}</td>
                <td style={{ padding: ".4rem" }}>{money(p.margin_minor, p.currency)}</td>
                <td style={{ padding: ".4rem" }}>{p.margin_percent}%{p.margin_percent < 10 ? " (low)" : ""}</td>
              </tr>
            ))}
          </tbody>
        </table></TableScroll>
      )}
    </main>
  );
}
