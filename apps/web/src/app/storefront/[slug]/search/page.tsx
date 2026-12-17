import { headers } from "next/headers";
import Link from "next/link";
import Stars from "@/components/stars";
import { fetchShopCategories, fetchShopFilters, fetchShopRatings, formatMoney, searchStorefront, type Product, type ShopCategory } from "@/lib/api";
import { accountText, shopText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";

export const dynamic = "force-dynamic";
const PAGE = 24;
const SORT_KEYS = ["relevance", "newest", "price_asc", "price_desc", "name", "popular", "rating"] as const;
type Raw = Record<string, string | string[] | undefined>;

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";
const many = (v: string | string[] | undefined) => (Array.isArray(v) ? v : v ? [v] : []);
// Shoppers type prices in shillings; the API counts cents. Anything that is not a plain non-negative number is ignored.
const toMinor = (v: string) => (/^\d{1,9}(\.\d{1,2})?$/.test(v.trim()) ? String(Math.round(parseFloat(v) * 100)) : "");

function depthOf(c: ShopCategory, all: ShopCategory[]): number {
  let d = 0;
  for (let cur = c, guard = 0; cur.parent_id && guard < 10; guard++) {
    const parent = all.find((x) => x.id === cur.parent_id);
    if (!parent) break;
    d++;
    cur = parent;
  }
  return d;
}

function ordered(all: ShopCategory[]): ShopCategory[] {
  const out: ShopCategory[] = [];
  const walk = (parent: string | null, guard: number) => {
    if (guard > 10) return;
    for (const c of all.filter((x) => x.parent_id === parent)) {
      out.push(c);
      walk(c.id, guard + 1);
    }
  };
  walk(null, 0);
  return out.length >= all.length ? out : all;
}

export default async function SearchPage({ searchParams }: { searchParams: Promise<Raw> }) {
  const sp = await searchParams;
  const host = (await headers()).get("host") ?? "";
  const lang = await getLang();
  const t = shopText(lang);
  const a = accountText(lang);
  const q = one(sp.q).slice(0, 100);
  const category = one(sp.category).slice(0, 120);
  const minShown = one(sp.min_price), maxShown = one(sp.max_price);
  const inStock = one(sp.in_stock) === "on" || one(sp.in_stock) === "true";
  const minRating = ["3", "4"].includes(one(sp.min_rating)) ? one(sp.min_rating) : "";
  const sortRaw = one(sp.sort);
  const sort = (SORT_KEYS as readonly string[]).includes(sortRaw) ? sortRaw : "";
  const attr = many(sp.attr).filter((a) => a.includes(":")).slice(0, 5);
  const pageNo = Math.max(1, Math.min(500, parseInt(one(sp.page), 10) || 1));

  const [cats, filters, result] = await Promise.all([
    fetchShopCategories(host),
    fetchShopFilters(host, category || undefined),
    searchStorefront(host, { q, category, min_price: toMinor(minShown), max_price: toMinor(maxShown), in_stock: inStock, min_rating: minRating, sort, attr, limit: PAGE, offset: (pageNo - 1) * PAGE }),
  ]);

  const keep = (over: Record<string, string>) => {
    const qs = new URLSearchParams();
    const base: Record<string, string> = { q, category, min_price: minShown, max_price: maxShown, min_rating: minRating, sort, ...(inStock ? { in_stock: "on" } : {}), ...over };
    for (const [k, v] of Object.entries(base)) if (v) qs.set(k, v);
    for (const a of attr) qs.append("attr", a);
    const text = qs.toString();
    return `/search${text ? `?${text}` : ""}`;
  };
  const page = result.ok ? result.page : null;
  const ratings = page ? await fetchShopRatings(host, page.items.map((p) => p.slug)) : {};
  const pages = page ? Math.max(1, Math.ceil(page.total / PAGE)) : 1;
  const sortLabel: Record<string, string> = { relevance: t.sortRelevance, newest: t.sortNewest, price_asc: t.sortPriceAsc, price_desc: t.sortPriceDesc, name: t.sortName, popular: t.sortPopular, rating: a.sortRating };
  const sortOptions = q ? SORT_KEYS : SORT_KEYS.filter((k) => k !== "relevance");
  const priceOf = (p: Product) => formatMoney((p.variants ?? []).length > 0 ? Math.min(...p.variants!.map((v) => v.price_minor)) : p.price_minor, p.currency);
  const filtered = Boolean(category || minShown || maxShown || inStock || minRating || attr.length > 0);

  return (
    <main style={{ maxWidth: 1100, margin: "0 auto", padding: "1.5rem 1.25rem 4rem" }}>
      <p><Link href="/">{t.allProducts}</Link></p>
      <h1>{q ? t.resultsFor(q) : category ? (cats.find((c) => c.slug === category)?.name ?? t.searchShop) : t.searchShop}</h1>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "1.5rem", alignItems: "flex-start" }}>
        <form method="get" action="/search" aria-label={t.filters} style={{ display: "grid", gap: ".75rem", flex: "1 1 220px", maxWidth: 320 }}>
          <label>{t.search}
            <input type="search" name="q" defaultValue={q} maxLength={100} style={{ display: "block", width: "100%", padding: ".4rem" }} />
          </label>
          <label>{t.categories}
            <select name="category" defaultValue={category} style={{ display: "block", width: "100%", padding: ".4rem" }}>
              <option value="">{t.allCategories}</option>
              {ordered(cats).map((c) => <option key={c.id} value={c.slug}>{"— ".repeat(depthOf(c, cats))}{c.name} ({c.count})</option>)}
            </select>
          </label>
          <fieldset style={{ border: "1px solid #ddd", borderRadius: 6 }}>
            <legend>{t.price}{filters.price ? ` (${formatMoney(filters.price.min, "KES")} – ${formatMoney(filters.price.max, "KES")})` : ""}</legend>
            <label>{t.minPrice}<input type="text" inputMode="decimal" name="min_price" defaultValue={minShown} style={{ display: "block", width: "100%", padding: ".4rem" }} /></label>
            <label>{t.maxPrice}<input type="text" inputMode="decimal" name="max_price" defaultValue={maxShown} style={{ display: "block", width: "100%", padding: ".4rem" }} /></label>
          </fieldset>
          {filters.attributes.map((a) => (
            <label key={a.code}>{a.label}
              <select name="attr" defaultValue={attr.find((x) => x.startsWith(`${a.code}:`)) ?? ""} style={{ display: "block", width: "100%", padding: ".4rem" }}>
                <option value="">—</option>
                {a.values.map((v) => <option key={v.value} value={`${a.code}:${v.value.toLowerCase()}`}>{v.value} ({v.count})</option>)}
              </select>
            </label>
          ))}
          <label>{a.minRating}
            <select name="min_rating" defaultValue={minRating} style={{ display: "block", width: "100%", padding: ".4rem" }}>
              <option value="">{a.anyRating}</option>
              <option value="4">{a.stars4}</option>
              <option value="3">{a.stars3}</option>
            </select>
          </label>
          <label><input type="checkbox" name="in_stock" defaultChecked={inStock} /> {t.inStockOnly}</label>
          <label>{t.sortBy}
            <select name="sort" defaultValue={sort} style={{ display: "block", width: "100%", padding: ".4rem" }}>
              <option value="">{q ? t.sortRelevance : t.sortNewest}</option>
              {sortOptions.filter((k) => k !== "relevance" && k !== "newest").map((k) => <option key={k} value={k}>{sortLabel[k]}</option>)}
            </select>
          </label>
          <div style={{ display: "flex", gap: ".75rem", alignItems: "center" }}>
            <button type="submit" style={{ padding: ".45rem .9rem" }}>{t.apply}</button>
            {q || filtered ? <Link href="/search">{t.clear}</Link> : null}
          </div>
        </form>

        <section aria-live="polite" style={{ flex: "3 1 480px", minWidth: 0 }}>
          {!result.ok ? <p role="alert">{result.message}</p> : null}
          {page ? (
            <>
              <p style={{ color: "#555" }}>{t.searchResults(page.total)}</p>
              {page.total === 0 && page.did_you_mean ? <p>{t.didYouMean} <Link href={keep({ q: page.did_you_mean, page: "" })}><strong>{page.did_you_mean}</strong></Link>?</p> : null}
              {page.items.length === 0 ? <p>{t.noResults}</p> : (
                <ul style={{ display: "grid", gap: "1rem", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", padding: 0, listStyle: "none" }}>
                  {page.items.map((p) => (
                    <li key={p.id} style={{ border: "1px solid #ddd", borderRadius: 8, padding: "1rem" }}>
                      {p.images[0] ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={`/media/${p.images[0].id}`} alt={p.images[0].alt_text || p.name} loading="lazy" style={{ width: "100%", height: 140, objectFit: "cover", borderRadius: 6, marginBottom: ".5rem" }} />
                      ) : null}
                      <h2 style={{ fontSize: "1rem", margin: "0 0 .25rem" }}><Link href={`/products/${p.slug}`} style={{ color: "inherit" }}>{p.name}</Link></h2>
                      {ratings[p.slug] ? <p style={{ margin: "0 0 .2rem" }}><Stars value={ratings[p.slug]!.average} label={a.outOf5(ratings[p.slug]!.average)} /> <small>({ratings[p.slug]!.count})</small></p> : null}
                      <p style={{ margin: 0 }}>{(p.variants ?? []).length > 0 && new Set(p.variants!.map((v) => v.price_minor)).size > 1 ? t.from : ""}{priceOf(p)}{p.compare_at_price_minor && (p.variants ?? []).length === 0 ? <> <s style={{ color: "#777" }} aria-label={`${a.wasPrice} ${formatMoney(p.compare_at_price_minor, p.currency)}`}>{formatMoney(p.compare_at_price_minor, p.currency)}</s></> : null}</p>
                    </li>
                  ))}
                </ul>
              )}
              {pages > 1 ? (
                <nav aria-label={t.pageOf(pageNo, pages)} style={{ display: "flex", gap: "1rem", alignItems: "center", marginTop: "1.25rem" }}>
                  {pageNo > 1 ? <Link href={keep({ page: String(pageNo - 1) })}>{t.prev}</Link> : null}
                  <span>{t.pageOf(pageNo, pages)}</span>
                  {pageNo < pages ? <Link href={keep({ page: String(pageNo + 1) })}>{t.next}</Link> : null}
                </nav>
              ) : null}
            </>
          ) : null}
        </section>
      </div>
    </main>
  );
}
