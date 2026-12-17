import Link from "next/link";
import { notFound } from "next/navigation";
import { authed } from "@/lib/session";
import { errorBox, page } from "@/lib/ui";
import MarketingBox from "./marketing-box";

type Kinds = { kinds: { kind: string; label: string; needs_products: number }[] };
type Products = { items: { id: string; name: string }[] };

export default async function Marketing({ params }: { params: Promise<{ tenantId: string }> }) {
  const { tenantId } = await params;
  const [k, p] = await Promise.all([authed<Kinds>(`/tenants/${tenantId}/ai/marketing/kinds`), authed<Products>(`/tenants/${tenantId}/products?limit=100`)]);
  if (!k.ok) {
    if (k.status === 404 || k.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{k.message}</div></main>;
  }
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Marketing drafts</h1>
      <p>Get draft campaign ideas, captions, emails, messages and bundles. Nothing is sent or published from here. You read each draft, change it and post it yourself. Drafts can only mention an offer, price or promise that you gave or that is in your catalogue.</p>
      <MarketingBox tenantId={tenantId} kinds={k.data.kinds} products={p.ok ? p.data.items.map((x) => ({ id: x.id, name: x.name })) : []} />
    </main>
  );
}
