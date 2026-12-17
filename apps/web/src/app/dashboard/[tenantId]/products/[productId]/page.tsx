import Link from "next/link";
import { notFound } from "next/navigation";
import { adjustVariantStock, createVariant, deleteProductImage, deleteVariant, setVariantActive, updateProduct, uploadProductImage } from "@/app/actions";
import { type Product } from "@/lib/api";
import AiPanel from "./ai-panel";
import PhotoCheck from "./photo-check";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type AdminProduct = Product & { sku: string | null; status: string; category_id: string | null; vendor_id?: string | null; seo_title?: string | null; seo_description?: string | null; tags?: string[]; keywords?: string[] };
type VendorOpt = { id: string; name: string; status: string };
type Category = { id: string; name: string };
type Pricing = { cost_price_minor: number | null; margin_minor: number | null; margin_percent: number | null; markup_percent: number | null };
type StaffVariant = { id: string; label: string; sku: string | null; price_minor: number; is_active: boolean; available: number | null };
type Attribute = { code: string; label: string; data_type: string; options: string[] | null; unit: string | null; is_required: boolean };

function AttributeInput({ a, value }: { a: Attribute; value: string | number | boolean | null | undefined }) {
  const id = `attr_${a.code}`;
  const label = `${a.label}${a.unit ? ` (${a.unit})` : ""}${a.is_required ? " *" : ""}`;
  if (a.data_type === "boolean") {
    return <p><label><input type="checkbox" name={id} defaultChecked={value === true} /> {a.label}</label></p>;
  }
  return (
    <>
      <label htmlFor={id}>{label}</label>
      {a.data_type === "select" ? (
        <select id={id} name={id} defaultValue={value == null ? "" : String(value)} style={field}>
          <option value="">Choose…</option>
          {(a.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input id={id} name={id} type={a.data_type === "date" ? "date" : "text"} inputMode={a.data_type === "number" ? "decimal" : undefined}
          defaultValue={value == null ? "" : String(value)} maxLength={2000} style={field} />
      )}
    </>
  );
}

export default async function EditProduct({
  params, searchParams,
}: {
  params: Promise<{ tenantId: string; productId: string }>;
  searchParams: Promise<{ error?: string; saved?: string; category?: string }>;
}) {
  const { tenantId, productId } = await params;
  const { error, saved, category } = await searchParams;
  const [prod, cats, vars, pricing] = await Promise.all([
    authed<AdminProduct>(`/tenants/${tenantId}/products/${productId}`),
    authed<Category[]>(`/tenants/${tenantId}/categories`),
    authed<{ items: StaffVariant[] }>(`/tenants/${tenantId}/products/${productId}/variants`),
    authed<Pricing>(`/tenants/${tenantId}/products/${productId}/pricing`),
  ]);
  const cost = pricing.ok ? pricing.data : null; // only people who may edit the product see the cost
  const variants = vars.ok ? vars.data.items : [];
  if (!prod.ok) {
    if (prod.status === 404 || prod.status === 422) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{prod.message}</div></main>;
  }
  const p = prod.data;
  const categories = cats.ok ? cats.data : [];
  const chosen = category !== undefined ? (categories.some((c) => c.id === category) ? category : "") : (p.category_id ?? "");
  const vend = await authed<{ enabled: boolean; vendors: VendorOpt[] }>(`/tenants/${tenantId}/vendors`);
  const vendorChoices = vend.ok && vend.data.enabled ? vend.data.vendors.filter((v) => v.status === "approved" || v.id === p.vendor_id) : [];
  const attrs = chosen ? await authed<Attribute[]>(`/tenants/${tenantId}/categories/${chosen}/attributes`) : null;
  const attributes = attrs && attrs.ok ? attrs.data : [];
  const base = `/dashboard/${tenantId}/products/${productId}`;

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/products`}>← Products</Link></p>
      <h1>Edit {p.name}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <h2>Photos</h2>
      {p.images.length === 0 ? <p>No photos yet.</p> : null}
      <div style={{ display: "grid", gap: "1rem", gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))" }}>
        {p.images.map((i) => (
          <div key={i.id} style={card}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={`${base}/image/${i.id}`} alt={i.alt_text} style={{ width: "100%", height: 140, objectFit: "cover", borderRadius: 4 }} />
            <form action={deleteProductImage} style={{ marginTop: ".4rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="product_id" value={productId} />
              <input type="hidden" name="image_id" value={i.id} />
              <button type="submit" style={buttonQuiet} aria-label={`Remove photo ${i.alt_text || ""}`}>Remove</button>
            </form>
            <PhotoCheck tenantId={tenantId} productId={productId} imageId={i.id} />
          </div>
        ))}
      </div>
      <form action={uploadProductImage} encType="multipart/form-data" style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="product_id" value={productId} />
        <label htmlFor="photo">Add a photo (PNG, JPEG, WebP or GIF, up to 3 MB; the first one is the main photo)</label>
        <input id="photo" name="photo" type="file" accept="image/png,image/jpeg,image/webp,image/gif" required style={field} />
        <label htmlFor="alt">Describe the photo (for people using screen readers)</label>
        <input id="alt" name="alt" maxLength={200} style={field} />
        <button type="submit" style={button}>Upload photo</button>
      </form>

      <h2>Variants (size, colour…)</h2>
      <p>Add one row per buyable combination. Each has its own stock; leave the price empty to use the product price.</p>
      {variants.length === 0 ? <p>No variants: this product is sold as a single item.</p> : null}
      {variants.map((v) => {
        const hidden = (
          <>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="product_id" value={productId} />
            <input type="hidden" name="variant_id" value={v.id} />
          </>
        );
        return (
          <div key={v.id} style={{ ...card, opacity: v.is_active ? 1 : 0.6 }}>
            <strong>{v.label}</strong> · {(v.price_minor / 100).toFixed(2)}{v.sku ? ` · ${v.sku}` : ""}
            {" · "}{v.available === null ? "stock not tracked yet" : `${v.available} in stock`}{v.is_active ? "" : " · hidden from shoppers"}
            <div style={{ display: "flex", gap: ".5rem", flexWrap: "wrap", marginTop: ".5rem" }}>
              <form action={adjustVariantStock} style={{ display: "flex", gap: ".4rem" }}>
                {hidden}
                <input name="delta" type="number" step={1} required aria-label={`Change stock of ${v.label}`} placeholder="+10 / -2" style={{ width: "6rem", padding: ".4rem" }} />
                <input name="reason" maxLength={200} aria-label="Reason" placeholder="Reason (optional)" style={{ padding: ".4rem" }} />
                <button type="submit" style={buttonQuiet}>Update stock</button>
              </form>
              <form action={setVariantActive}>
                {hidden}
                <input type="hidden" name="active" value={v.is_active ? "0" : "1"} />
                <button type="submit" style={buttonQuiet}>{v.is_active ? "Hide" : "Show"}</button>
              </form>
              <form action={deleteVariant}>
                {hidden}
                <button type="submit" style={buttonQuiet}>Delete</button>
              </form>
            </div>
          </div>
        );
      })}
      <form action={createVariant} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="product_id" value={productId} />
        <p>Up to three options per product, e.g. Size = M and Colour = Red. Every variant must use the same option names.</p>
        {[1, 2, 3].map((i) => (
          <div key={i} style={{ display: "flex", gap: ".5rem" }}>
            <input name={`opt_name_${i}`} maxLength={40} placeholder={i === 1 ? "Size" : i === 2 ? "Colour" : "Option name"} aria-label={`Option ${i} name`} style={field} />
            <input name={`opt_value_${i}`} maxLength={60} placeholder={i === 1 ? "M" : i === 2 ? "Red" : "Value"} aria-label={`Option ${i} value`} style={field} />
          </div>
        ))}
        <label htmlFor="v_price">Price for this variant (optional)</label>
        <input id="v_price" name="price" inputMode="decimal" style={field} />
        <label htmlFor="v_sku">SKU (optional)</label>
        <input id="v_sku" name="sku" maxLength={80} style={field} />
        <button type="submit" style={button}>Add variant</button>
      </form>

      <AiPanel tenantId={tenantId} productId={productId} />

      <h2>Details</h2>
      <form method="get" style={card}>
        <label htmlFor="category">Category</label>
        <select id="category" name="category" defaultValue={chosen} style={field}>
          <option value="">No category</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <button type="submit" style={buttonQuiet}>Show this category’s fields</button>
      </form>

      <form action={updateProduct} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="product_id" value={productId} />
        <input type="hidden" name="category_id" value={chosen} />
        <label htmlFor="name">Name</label>
        <input id="name" name="name" required maxLength={200} defaultValue={p.name} style={field} />
        <label htmlFor="price">Price</label>
        <input id="price" name="price" inputMode="decimal" required defaultValue={(p.price_minor / 100).toFixed(2)} style={field} />
        <label htmlFor="compare_at_price">Old price (optional; shown struck through when higher than the price)</label>
        <input id="compare_at_price" name="compare_at_price" inputMode="decimal" defaultValue={p.compare_at_price_minor ? (p.compare_at_price_minor / 100).toFixed(2) : ""} style={field} />
        {cost ? (
          <>
            <label htmlFor="cost_price">Cost price (optional; only you can see this)</label>
            <input id="cost_price" name="cost_price" inputMode="decimal" defaultValue={cost.cost_price_minor !== null ? (cost.cost_price_minor / 100).toFixed(2) : ""} aria-describedby="margin-note" style={field} />
            <p id="margin-note" style={{ color: "#555", marginTop: 0 }}>
              {cost.margin_percent !== null && cost.margin_minor !== null ? `You keep ${(cost.margin_minor / 100).toFixed(2)} per sale: a ${cost.margin_percent}% margin${cost.markup_percent !== null ? ` (${cost.markup_percent}% markup)` : ""}, before delivery and other costs.` : "Add a cost price to see your margin."}
            </p>
          </>
        ) : null}
        <label htmlFor="sku">SKU (optional)</label>
        <input id="sku" name="sku" maxLength={80} defaultValue={p.sku ?? ""} style={field} />
        <label htmlFor="barcode">Barcode (optional; the number under the bars, or your own product code)</label>
        <input id="barcode" name="barcode" maxLength={40} defaultValue={p.barcode ?? ""} style={field} />
        <label htmlFor="brand">Brand (optional)</label>
        <input id="brand" name="brand" maxLength={120} defaultValue={p.brand ?? ""} style={field} />
        <label htmlFor="manufacturer">Manufacturer (optional)</label>
        <input id="manufacturer" name="manufacturer" maxLength={200} defaultValue={p.manufacturer ?? ""} style={field} />
        <fieldset style={{ border: "1px solid #d9d9d9", borderRadius: 6, margin: "0 0 1rem" }}>
          <legend>Weight and size (optional)</legend>
          <label htmlFor="weight_kg">Weight (kg)</label>
          <input id="weight_kg" name="weight_kg" inputMode="decimal" defaultValue={p.weight_grams ? String(p.weight_grams / 1000) : ""} style={field} />
          <label htmlFor="length_cm">Length (cm)</label>
          <input id="length_cm" name="length_cm" inputMode="decimal" defaultValue={p.length_mm ? String(p.length_mm / 10) : ""} style={field} />
          <label htmlFor="width_cm">Width (cm)</label>
          <input id="width_cm" name="width_cm" inputMode="decimal" defaultValue={p.width_mm ? String(p.width_mm / 10) : ""} style={field} />
          <label htmlFor="height_cm">Height (cm)</label>
          <input id="height_cm" name="height_cm" inputMode="decimal" defaultValue={p.height_mm ? String(p.height_mm / 10) : ""} style={field} />
        </fieldset>
        <label htmlFor="description">Description</label>
        <textarea id="description" name="description" rows={5} maxLength={20000} defaultValue={p.description} style={field} />
        <h3>Search engine text</h3>
        <label htmlFor="seo_title">Page title (up to 70 characters; empty uses the product name)</label>
        <input id="seo_title" name="seo_title" maxLength={70} defaultValue={p.seo_title ?? ""} style={field} />
        <label htmlFor="seo_description">Page description (up to 160 characters)</label>
        <textarea id="seo_description" name="seo_description" rows={2} maxLength={160} defaultValue={p.seo_description ?? ""} style={field} />
        <label htmlFor="tags">Tags (separate with commas)</label>
        <input id="tags" name="tags" defaultValue={(p.tags ?? []).join(", ")} style={field} />
        <label htmlFor="keywords">Keywords (separate with commas)</label>
        <input id="keywords" name="keywords" defaultValue={(p.keywords ?? []).join(", ")} style={field} />
        {attributes.length > 0 ? <h3>Details for this category</h3> : null}
        {attributes.map((a) => <AttributeInput key={a.code} a={a} value={p.attributes[a.code]} />)}
        {vendorChoices.length > 0 ? (
          <>
            <label htmlFor="vendor_id">Seller</label>
            <select id="vendor_id" name="vendor_id" defaultValue={p.vendor_id ?? ""} style={field}>
              <option value="">Our own product</option>
              {vendorChoices.map((v) => <option key={v.id} value={v.id}>{v.name}{v.status !== "approved" ? ` (${v.status})` : ""}</option>)}
            </select>
          </>
        ) : null}
        <label htmlFor="status">Status</label>
        <select id="status" name="status" defaultValue={p.status} style={field}>
          <option value="draft">Draft (not visible to shoppers)</option>
          <option value="published">Published (required details must be filled in)</option>
          <option value="archived">Archived</option>
        </select>
        <button type="submit" style={button}>Save changes</button>
      </form>
    </main>
  );
}
