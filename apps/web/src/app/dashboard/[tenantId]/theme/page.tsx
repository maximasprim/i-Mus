import Link from "next/link";
import { notFound } from "next/navigation";
import { removeLogo, saveTheme, setShopperAssistant, uploadLogo } from "@/app/actions";
import { type Theme } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Payload = { has_logo?: boolean; theme: Theme; presets: string[]; grid_columns: number[] };
const PRESET_HELP: Record<string, string> = {
  classic: "Clean and neutral", modern: "Light grey background, sharp sans-serif", earthy: "Warm paper tone with a serif font",
};

export default async function ThemePage({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<Payload>(`/tenants/${tenantId}/storefront/theme`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const { theme, presets, grid_columns, has_logo } = r.data;
  const assistant = await authed<{ enabled: boolean; ai_available: boolean }>(`/tenants/${tenantId}/storefront/assistant`);
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Storefront look</h1>
      <p>Choose a look, an accent colour and a few lines of text. Shoppers see the change straight away. You cannot add custom code, which keeps checkout safe.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <section style={card}>
        <h2 style={{ fontSize: "1.1rem" }}>Logo</h2>
        {has_logo ? <p><img src={`/dashboard/${tenantId}/theme/logo`} alt="Your current logo" style={{ maxHeight: 80, maxWidth: "100%" }} /></p> : <p>No logo yet. Shoppers see your shop name as text.</p>}
        <form action={uploadLogo} encType="multipart/form-data">
          <input type="hidden" name="tenant_id" value={tenantId} />
          <label htmlFor="logo">Upload a logo (PNG, JPEG, WebP or GIF, at most 1 MB)</label>
          <input id="logo" name="logo" type="file" accept="image/png,image/jpeg,image/webp,image/gif" required style={field} />
          <button type="submit" style={button}>{has_logo ? "Replace logo" : "Upload logo"}</button>
        </form>
        {has_logo ? (
          <form action={removeLogo} style={{ marginTop: ".5rem" }}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <button type="submit" style={button}>Remove logo</button>
          </form>
        ) : null}
      </section>
      <form action={saveTheme} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="preset">Look</label>
        <select id="preset" name="preset" defaultValue={theme.preset} style={field}>
          {presets.map((p) => <option key={p} value={p}>{p} — {PRESET_HELP[p] ?? ""}</option>)}
        </select>
        <label htmlFor="accent">Accent colour (buttons and the announcement bar; must be dark enough for white text)</label>
        <input id="accent" name="accent" type="color" defaultValue={theme.accent} style={{ ...field, height: "3rem", padding: ".2rem" }} />
        <label htmlFor="grid_columns">Products per row</label>
        <select id="grid_columns" name="grid_columns" defaultValue={String(theme.grid_columns)} style={field}>
          {grid_columns.map((g) => <option key={g} value={g}>{g}</option>)}
        </select>
        <label htmlFor="title">Shop name shown at the top</label>
        <input id="title" name="title" maxLength={60} defaultValue={theme.title} style={field} />
        <label htmlFor="tagline">Tagline</label>
        <input id="tagline" name="tagline" maxLength={140} defaultValue={theme.tagline} style={field} />
        <label htmlFor="announcement">Announcement bar (leave empty for none)</label>
        <input id="announcement" name="announcement" maxLength={200} defaultValue={theme.announcement} style={field} />
        <label htmlFor="footer">Footer text</label>
        <input id="footer" name="footer" maxLength={300} defaultValue={theme.footer} style={field} />
        <button type="submit" style={button}>Save look</button>
      </form>
      {assistant.ok ? (
        <form action={setShopperAssistant} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <h2>Shopping assistant</h2>
          <p>Lets shoppers describe what they want in their own words and shows matching products from your catalogue, with your prices and stock. It cannot invent products, and each question counts against your monthly AI allowance.</p>
          {!assistant.data.ai_available ? <p role="note">AI is not switched on for the platform yet, so shoppers will not see it.</p> : null}
          <p>Currently: <strong>{assistant.data.enabled ? "on" : "off"}</strong></p>
          <button type="submit" name="enabled" value={assistant.data.enabled ? "false" : "true"} style={button}>{assistant.data.enabled ? "Turn off" : "Turn on"}</button>
        </form>
      ) : null}
    </main>
  );
}
