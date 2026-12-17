import Link from "next/link";
import { notFound } from "next/navigation";
import { headers } from "next/headers";
import { apiCall } from "@/lib/api";

type Content = { title: string; intro: string; sections: { heading: string; body: string; bullets: string[] }[]; cta?: { label: string; href: string } };

export default async function ShopPage({ params }: { params: Promise<{ slug: string; key: string }> }) {
  const { slug, key } = await params;
  const host = (await headers()).get("host") ?? "";
  const r = await apiCall<Content>(`/storefront/pages/${encodeURIComponent(key)}`, { headers: { "X-Storefront-Host": host } });
  if (!r.ok) notFound();
  const c = r.data;
  return (
    <main style={{ maxWidth: 760, margin: "0 auto", padding: "1.5rem 1.25rem 4rem" }}>
      <p><Link href={`/storefront/${slug}`}>← Back to the shop</Link></p>
      <h1>{c.title}</h1>
      {c.intro ? <p>{c.intro}</p> : null}
      {c.sections.map((s, i) => (
        <section key={i}>
          {s.heading ? <h2>{s.heading}</h2> : null}
          {s.body ? <p style={{ whiteSpace: "pre-line" }}>{s.body}</p> : null}
          {s.bullets.length > 0 ? <ul>{s.bullets.map((b, j) => <li key={j}>{b}</li>)}</ul> : null}
        </section>
      ))}
      {c.cta ? <p><Link href={c.cta.href}>{c.cta.label}</Link></p> : null}
    </main>
  );
}
