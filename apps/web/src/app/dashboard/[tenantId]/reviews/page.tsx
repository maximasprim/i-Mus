import Link from "next/link";
import { notFound } from "next/navigation";
import { decideReview, replyToReview, saveReviewSettings } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type R = { id: string; rating: number; title: string; body: string; author: string; status: string; product_name: string; product_slug: string; created_at: string; seller_reply: string | null };
type Data = { counts: Record<string, number>; auto_publish: boolean; reviews: R[] };
const TABS = ["pending", "published", "rejected"] as const;
const stars = (n: number) => "★".repeat(n) + "☆".repeat(5 - n);

export default async function Reviews({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ status?: string; error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const sp = await searchParams;
  const status = (TABS as readonly string[]).includes(sp.status ?? "") ? (sp.status as string) : "pending";
  const r = await authed<Data>(`/tenants/${tenantId}/reviews?status=${status}`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Reviews</h1>
      <p>Only shoppers who bought a product can review it. Nothing shows in your shop until you approve it, unless you turn on automatic publishing.</p>
      {sp.error ? <div role="alert" style={errorBox}>{sp.error}</div> : null}
      {sp.saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <form action={saveReviewSettings} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label><input type="checkbox" name="auto_publish" defaultChecked={d.auto_publish} /> Publish new reviews straight away (you can still hide one afterwards)</label>{" "}
        <button type="submit" style={button}>Save</button>
      </form>
      <nav aria-label="Review status" style={{ display: "flex", gap: "1rem", margin: "1rem 0" }}>
        {TABS.map((t) => (
          <Link key={t} href={`/dashboard/${tenantId}/reviews?status=${t}`} aria-current={t === status ? "page" : undefined} style={{ fontWeight: t === status ? 700 : 400 }}>
            {t[0]?.toUpperCase()}{t.slice(1)} ({d.counts[t] ?? 0})
          </Link>
        ))}
      </nav>
      {d.reviews.length === 0 ? <p>No {status} reviews.</p> : d.reviews.map((v) => (
        <section key={v.id} style={card}>
          <h2 style={{ fontSize: "1.05rem" }}><span aria-label={`${v.rating} out of 5 stars`}>{stars(v.rating)}</span> {v.title || "(no title)"}</h2>
          <p style={{ color: "#555", margin: 0 }}>{v.product_name} · {v.author} · verified purchase · {new Date(v.created_at).toLocaleDateString("en-KE")}</p>
          <p style={{ whiteSpace: "pre-line" }}>{v.body}</p>
          {v.seller_reply ? <p style={{ color: "#555" }}>Your reply: {v.seller_reply}</p> : null}
          <div style={{ display: "flex", gap: ".5rem", flexWrap: "wrap" }}>
            {v.status !== "published" ? (
              <form action={decideReview}>
                <input type="hidden" name="tenant_id" value={tenantId} /><input type="hidden" name="review_id" value={v.id} /><input type="hidden" name="status" value={status} /><input type="hidden" name="action" value="publish" />
                <button type="submit" style={button}>Publish</button>
              </form>
            ) : null}
            {v.status !== "rejected" ? (
              <form action={decideReview}>
                <input type="hidden" name="tenant_id" value={tenantId} /><input type="hidden" name="review_id" value={v.id} /><input type="hidden" name="status" value={status} /><input type="hidden" name="action" value="reject" />
                <button type="submit" style={buttonQuiet}>{v.status === "published" ? "Hide" : "Reject"}</button>
              </form>
            ) : null}
          </div>
          {v.status === "published" ? (
            <form action={replyToReview} style={{ marginTop: ".75rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} /><input type="hidden" name="review_id" value={v.id} /><input type="hidden" name="status" value={status} />
              <label htmlFor={`reply-${v.id}`}>Public reply (leave empty to remove)</label>
              <textarea id={`reply-${v.id}`} name="reply" rows={2} maxLength={1000} defaultValue={v.seller_reply ?? ""} style={field} />
              <button type="submit" style={buttonQuiet}>Save reply</button>
            </form>
          ) : null}
        </section>
      ))}
    </main>
  );
}
