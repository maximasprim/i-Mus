import Link from "next/link";
import { notFound } from "next/navigation";
import { attachAttribute, createAttribute, createCategory, deleteAttribute, deleteCategory, renameCategory } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Category = { id: string; name: string; slug: string; parent_id: string | null };
type Attribute = {
  id: string; code: string; label: string; data_type: string; options: string[] | null;
  unit: string | null; is_required: boolean; is_filterable: boolean;
};

const TYPE_LABELS: Record<string, string> = { text: "Text", number: "Number", boolean: "Yes / no", date: "Date", select: "Choice from a list" };

export default async function CatalogSetup({
  params,
  searchParams,
}: {
  params: Promise<{ tenantId: string }>;
  searchParams: Promise<{ error?: string; saved?: string }>;
}) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;

  const [cats, attrs] = await Promise.all([
    authed<Category[]>(`/tenants/${tenantId}/categories`),
    authed<Attribute[]>(`/tenants/${tenantId}/attributes`),
  ]);
  for (const r of [cats, attrs]) {
    if (!r.ok && (r.status === 404 || r.status === 422)) notFound();
  }
  if (!cats.ok || !attrs.ok) {
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>{!cats.ok ? cats.message : !attrs.ok ? attrs.message : ""}</div>
      </main>
    );
  }

  // Which attributes each category carries (one small request per category).
  const attached = await Promise.all(
    cats.data.map(async (c) => {
      const r = await authed<Attribute[]>(`/tenants/${tenantId}/categories/${c.id}/attributes`);
      return [c.id, r.ok ? r.data : []] as const;
    }),
  );
  const byCategory = new Map(attached);
  const nameOf = new Map(cats.data.map((c) => [c.id, c.name]));

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Categories and attributes</h1>
      <p>
        Attributes are the extra details a product carries, such as grade and harvest date for produce or size and colour for shoes.
        Create them here, attach them to a category, and the product form will ask for them.
      </p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <h2>Categories</h2>
      {cats.data.length === 0 ? <p>No categories yet.</p> : null}
      {cats.data.map((c) => {
        const list = byCategory.get(c.id) ?? [];
        return (
          <div key={c.id} style={card}>
            <strong>{c.name}</strong> <span style={{ color: "#555" }}>({c.slug}){c.parent_id ? ` · inside ${nameOf.get(c.parent_id) ?? "another category"}` : ""}</span>
            <div style={{ marginTop: ".4rem" }}>
              {list.length === 0 ? "No attributes attached yet." : list.map((a) => `${a.label}${a.is_required ? " *" : ""}`).join(", ")}
            </div>
            <form action={renameCategory} style={{ marginTop: ".5rem", display: "flex", gap: ".5rem", flexWrap: "wrap" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="category_id" value={c.id} />
              <input name="name" defaultValue={c.name} required maxLength={120} aria-label={`New name for ${c.name}`} style={{ ...field, width: "auto", marginBottom: 0 }} />
              <button type="submit" style={buttonQuiet}>Rename</button>
            </form>
            <form action={deleteCategory} style={{ marginTop: ".4rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="category_id" value={c.id} />
              <button type="submit" style={buttonQuiet} aria-label={`Delete ${c.name}`}>Delete (only if empty)</button>
            </form>
          </div>
        );
      })}
      {cats.data.some((c) => (byCategory.get(c.id) ?? []).some((a) => a.is_required)) ? (
        <p style={{ color: "#555" }}>* required before a product can be published</p>
      ) : null}

      <form action={createCategory} style={card}>
        <h3 style={{ marginTop: 0 }}>Add a category</h3>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="cat-name">Name</label>
        <input id="cat-name" name="name" required maxLength={120} style={field} />
        <label htmlFor="cat-slug">URL name (letters, numbers, hyphens)</label>
        <input id="cat-slug" name="slug" required pattern="[a-z0-9]+(-[a-z0-9]+)*" maxLength={120} style={field} />
        <label htmlFor="cat-parent">Inside category (optional)</label>
        <select id="cat-parent" name="parent_id" defaultValue="" style={field}>
          <option value="">None (top level)</option>
          {cats.data.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <button type="submit" style={button}>Add category</button>
      </form>

      <h2>Attributes</h2>
      {attrs.data.length === 0 ? <p>No attributes yet.</p> : null}
      {attrs.data.map((a) => (
        <div key={a.id} style={card}>
          <strong>{a.label}</strong> <span style={{ color: "#555" }}>({a.code})</span>
          <div>
            {TYPE_LABELS[a.data_type] ?? a.data_type}
            {a.unit ? ` in ${a.unit}` : ""}
            {a.options ? ` — ${a.options.join(", ")}` : ""}
            {a.is_required ? " · required" : ""}
            {a.is_filterable ? " · shoppers can filter by it" : ""}
          </div>
          <form action={deleteAttribute} style={{ marginTop: ".4rem" }}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="attribute_id" value={a.id} />
            <button type="submit" style={buttonQuiet} aria-label={`Delete ${a.label}`}>Delete (only if not attached)</button>
          </form>
        </div>
      ))}

      <form action={createAttribute} style={card}>
        <h3 style={{ marginTop: 0 }}>Add an attribute</h3>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="at-label">Label shown to people</label>
        <input id="at-label" name="label" required maxLength={120} placeholder="e.g. Harvest date" style={field} />
        <label htmlFor="at-code">Code (lowercase, letters, numbers and underscores)</label>
        <input id="at-code" name="code" required pattern="[a-z][a-z0-9_]{0,58}" placeholder="e.g. harvest_date" style={field} />
        <label htmlFor="at-type">Type</label>
        <select id="at-type" name="data_type" defaultValue="text" style={field}>
          {Object.entries(TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <label htmlFor="at-options">Choices, separated by commas (only for “Choice from a list”)</label>
        <input id="at-options" name="options" placeholder="A, B, C" style={field} />
        <label htmlFor="at-unit">Unit (optional)</label>
        <input id="at-unit" name="unit" maxLength={20} placeholder="e.g. kg, GB, %" style={field} />
        <p>
          <label><input type="checkbox" name="is_required" /> Required before a product is published</label>
          <br />
          <label><input type="checkbox" name="is_filterable" /> Let shoppers filter by it</label>
        </p>
        <button type="submit" style={button}>Add attribute</button>
      </form>

      {cats.data.length > 0 && attrs.data.length > 0 ? (
        <form action={attachAttribute} style={card}>
          <h3 style={{ marginTop: 0 }}>Attach an attribute to a category</h3>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <label htmlFor="att-cat">Category</label>
          <select id="att-cat" name="category_id" required style={field}>
            {cats.data.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <label htmlFor="att-attr">Attribute</label>
          <select id="att-attr" name="attribute_id" required style={field}>
            {attrs.data.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </select>
          <button type="submit" style={button}>Attach</button>
        </form>
      ) : null}
    </main>
  );
}
