import Link from "next/link";
import { notFound } from "next/navigation";
import { archiveProduct, createProduct } from "@/app/actions";
import { formatMoney, type ProductPage } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type AdminProduct = ProductPage["items"][number] & { sku: string | null; status: string };
type AdminProductPage = Omit<ProductPage, "items"> & { items: AdminProduct[] };
type Category = { id: string; name: string };
type Attribute = {
  code: string; label: string; data_type: string; options: string[] | null; unit: string | null; is_required: boolean;
};

const PAGE_SIZE = 25;

function AttributeInput({ a }: { a: Attribute }) {
  const id = `attr_${a.code}`;
  const label = `${a.label}${a.unit ? ` (${a.unit})` : ""}${a.is_required ? " *" : ""}`;
  if (a.data_type === "boolean") {
    return (
      <p>
        <label><input type="checkbox" name={id} /> {a.label}</label>
      </p>
    );
  }
  return (
    <>
      <label htmlFor={id}>{label}</label>
      {a.data_type === "select" ? (
        <select id={id} name={id} defaultValue="" style={field}>
          <option value="">Choose…</option>
          {(a.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input
          id={id}
          name={id}
          type={a.data_type === "date" ? "date" : "text"}
          inputMode={a.data_type === "number" ? "decimal" : undefined}
          maxLength={2000}
          style={field}
        />
      )}
    </>
  );
}

export default async function Products({
  params,
  searchParams,
}: {
  params: Promise<{ tenantId: string }>;
  searchParams: Promise<{ error?: string; saved?: string; offset?: string; category?: string }>;
}) {
  const { tenantId } = await params;
  const { error, saved, offset, category } = await searchParams;
  const start = Math.max(0, Number.parseInt(offset ?? "0", 10) || 0);

  const [list, cats] = await Promise.all([
    authed<AdminProductPage>(`/tenants/${tenantId}/products?limit=${PAGE_SIZE}&offset=${start}`),
    authed<Category[]>(`/tenants/${tenantId}/categories`),
  ]);
  if (!list.ok) {
    if (list.status === 404 || list.status === 422) notFound();
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>{list.message}</div>
      </main>
    );
  }
  const { items, total } = list.data;
  const categories = cats.ok ? cats.data : [];

  // Attribute fields for the chosen category. A category id the API rejects simply shows no extra fields.
  const chosen = category && categories.some((c) => c.id === category) ? category : "";
  const attrResult = chosen ? await authed<Attribute[]>(`/tenants/${tenantId}/categories/${chosen}/attributes`) : null;
  const attributes = attrResult && attrResult.ok ? attrResult.data : [];

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Products</h1>
      <p><Link href={`/dashboard/${tenantId}/products/import`}>Import or export products (CSV)</Link></p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      {items.length === 0 ? <p>No products yet. Add your first one below.</p> : null}
      {items.map((p) => (
        <div key={p.id} style={{ ...card, display: "flex", justifyContent: "space-between", gap: "1rem", alignItems: "center" }}>
          <div>
            <strong>{p.name}</strong> <span style={{ color: "#555" }}>({p.slug})</span>
            <div>
              {formatMoney(p.price_minor, p.currency)} · {p.status}
              {p.sku ? ` · SKU ${p.sku}` : ""}
            </div>
            {Object.keys(p.attributes).length > 0 ? (
              <div style={{ color: "#555", fontSize: ".9rem" }}>
                {Object.entries(p.attributes).map(([k, v]) => `${k.replace(/_/g, " ")}: ${String(v)}`).join(" · ")}
              </div>
            ) : null}
          </div>
          <Link href={`/dashboard/${tenantId}/products/${p.id}`}>Edit</Link>
          {p.status !== "archived" ? (
            <form action={archiveProduct}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="product_id" value={p.id} />
              <button type="submit" style={buttonQuiet} aria-label={`Archive ${p.name}`}>Archive</button>
            </form>
          ) : null}
        </div>
      ))}

      {total > PAGE_SIZE ? (
        <p>
          {start > 0 ? <Link href={`?offset=${Math.max(0, start - PAGE_SIZE)}`}>← Previous</Link> : null}
          {start > 0 && start + PAGE_SIZE < total ? " · " : null}
          {start + PAGE_SIZE < total ? <Link href={`?offset=${start + PAGE_SIZE}`}>Next →</Link> : null}
          {` (${start + 1}–${Math.min(start + PAGE_SIZE, total)} of ${total})`}
        </p>
      ) : null}

      <h2>Add a product</h2>
      <form method="get" style={card}>
        <label htmlFor="category">Step 1: choose a category</label>
        <select id="category" name="category" defaultValue={chosen} style={field}>
          <option value="">No category</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <button type="submit" style={buttonQuiet}>Show this category’s fields</button>
        {categories.length === 0 ? (
          <p style={{ color: "#555" }}>
            You have no categories yet. <Link href={`/dashboard/${tenantId}/catalog`}>Create categories and attributes</Link> first to capture details like size or grade.
          </p>
        ) : null}
      </form>

      <form action={createProduct} style={card}>
        <p style={{ marginTop: 0 }}><strong>Step 2: fill in the details</strong></p>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="category_id" value={chosen} />
        <label htmlFor="name">Name</label>
        <input id="name" name="name" required maxLength={200} style={field} />
        <label htmlFor="slug">URL name (letters, numbers, hyphens)</label>
        <input id="slug" name="slug" required pattern="[a-z0-9]+(-[a-z0-9]+)*" maxLength={120} style={field} />
        <label htmlFor="price">Price</label>
        <input id="price" name="price" inputMode="decimal" required placeholder="1,250.50" style={field} />
        <label htmlFor="sku">SKU (optional)</label>
        <input id="sku" name="sku" maxLength={80} style={field} />
        <label htmlFor="description">Description</label>
        <textarea id="description" name="description" rows={4} maxLength={20000} style={field} />

        {attributes.length > 0 ? <h3>Details for this category</h3> : null}
        {attributes.map((a) => <AttributeInput key={a.code} a={a} />)}

        <label htmlFor="status">Status</label>
        <select id="status" name="status" defaultValue="draft" style={field}>
          <option value="draft">Draft (not visible to shoppers)</option>
          <option value="published">Published (required details must be filled in)</option>
        </select>
        <button type="submit" style={button}>Add product</button>
      </form>
    </main>
  );
}
