import Link from "next/link";
import { removeReview, submitReview } from "@/app/storefront/account-actions";
import Stars from "@/components/stars";
import { accountText } from "@/lib/shop-text";
import type { Lang } from "@/lib/lang";
import { button, buttonQuiet, card, errorBox, field, okBox } from "@/lib/ui";

export type ReviewItem = { id: string; rating: number; title: string; body: string; author: string; verified: boolean; created_at: string; seller_reply: string | null };
export type ReviewData = {
  summary: { count: number; average: number | null; distribution: Record<string, number> };
  items: ReviewItem[]; sort: string;
  mine: (ReviewItem & { status: string }) | null; can_review: boolean;
};

export default function ProductReviews({ slug, data, lang, signedIn, error, saved }: { slug: string; data: ReviewData; lang: Lang; signedIn: boolean; error?: string; saved?: boolean }) {
  const t = accountText(lang);
  const { summary } = data;
  const base = `/products/${slug}`;
  return (
    <section id="reviews" aria-labelledby="reviews-h" style={{ marginTop: "2.5rem" }}>
      <h2 id="reviews-h">{t.reviews}</h2>
      {summary.count > 0 && summary.average !== null ? (
        <div>
          <p style={{ fontSize: "1.2rem", margin: 0 }}><Stars value={summary.average} label={t.outOf5(summary.average)} /> <strong>{summary.average.toFixed(1)}</strong> · {t.ratingsCount(summary.count)}</p>
          <ul style={{ listStyle: "none", padding: 0, color: "#555" }}>
            {[5, 4, 3, 2, 1].map((n) => <li key={n}>{t.star(n)}: {summary.distribution[String(n)] ?? 0}</li>)}
          </ul>
          <p>
            {(["newest", "highest", "lowest"] as const).map((s, i) => (
              <span key={s}>{i > 0 ? " · " : ""}{data.sort === s ? <strong>{s === "newest" ? t.sortNewestFirst : s === "highest" ? t.sortHighest : t.sortLowest}</strong>
                : <Link href={`${base}?review_sort=${s}#reviews`}>{s === "newest" ? t.sortNewestFirst : s === "highest" ? t.sortHighest : t.sortLowest}</Link>}</span>
            ))}
          </p>
        </div>
      ) : <p>{t.noReviews}</p>}

      <ul style={{ listStyle: "none", padding: 0 }}>
        {data.items.map((r) => (
          <li key={r.id} style={{ borderTop: "1px solid #ddd", padding: ".9rem 0" }}>
            <Stars value={r.rating} label={t.outOf5(r.rating)} /> <strong>{r.title}</strong>
            <p style={{ color: "#555", margin: ".2rem 0" }}>{r.author}{r.verified ? ` · ${t.verified}` : ""} · {new Date(r.created_at).toLocaleDateString(lang === "sw" ? "sw-KE" : "en-KE")}</p>
            {r.body ? <p style={{ whiteSpace: "pre-line", margin: ".3rem 0" }}>{r.body}</p> : null}
            {r.seller_reply ? <p style={{ background: "#f6f6f6", padding: ".5rem .75rem", borderRadius: 6 }}><strong>{t.sellerReply}:</strong> {r.seller_reply}</p> : null}
          </li>
        ))}
      </ul>

      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>{t.saved}</div> : null}
      {data.mine?.status === "pending" ? <p>{t.reviewPending}</p> : null}
      {data.mine?.status === "rejected" ? <p>{t.reviewRejected}</p> : null}
      {!signedIn ? <p><Link href={`/account/login?next=${encodeURIComponent(base)}`}>{t.signInToReview}</Link></p> : data.can_review ? (
        <form action={submitReview} style={card}>
          <h3>{data.mine ? t.yourReview : t.writeReview}</h3>
          <input type="hidden" name="slug" value={slug} />
          <fieldset style={{ border: 0, padding: 0, margin: "0 0 .75rem" }}>
            <legend>{t.rating}</legend>
            {[5, 4, 3, 2, 1].map((n) => (
              <label key={n} style={{ marginRight: ".9rem" }}><input type="radio" name="rating" value={n} required defaultChecked={data.mine?.rating === n} /> {t.star(n)}</label>
            ))}
          </fieldset>
          <label htmlFor="rv-title">{t.reviewTitle}</label>
          <input id="rv-title" name="title" maxLength={100} defaultValue={data.mine?.title ?? ""} style={field} />
          <label htmlFor="rv-body">{t.reviewBody}</label>
          <textarea id="rv-body" name="body" rows={4} maxLength={2000} defaultValue={data.mine?.body ?? ""} style={field} />
          <button type="submit" style={button}>{t.submitReview}</button>
        </form>
      ) : <p style={{ color: "#555" }}>{t.reviewOnlyBuyers}</p>}
      {data.mine ? (
        <form action={removeReview}>
          <input type="hidden" name="slug" value={slug} />
          <button type="submit" style={buttonQuiet}>{t.deleteReview}</button>
        </form>
      ) : null}
    </section>
  );
}
