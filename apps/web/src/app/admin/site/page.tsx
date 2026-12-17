import Link from "next/link";
import { resetSiteContent, saveSiteContent } from "@/app/actions";
import { DEFAULTS, KEYS, type PageContent, type PageKey } from "@/content/site";
import { DEFAULTS_SW } from "@/content/site.sw";
import { apiCall } from "@/lib/api";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

// Edits the public website's pages as structured text. Only superadmin can save (the API enforces it).
export default async function SiteAdmin({ searchParams }: { searchParams: Promise<{ key?: string; error?: string; saved?: string }> }) {
  const { key, error, saved } = await searchParams;
  const raw = key ?? "";
  const sw = raw.startsWith("sw_");
  const base = (sw ? raw.slice(3) : raw) as string;
  const chosen: PageKey = (KEYS as readonly string[]).includes(base) ? (base as PageKey) : "home";
  const storeKey = sw ? `sw_${chosen}` : chosen;
  const edited = await apiCall<{ page: PageContent | null }>(`/site/content/${storeKey}`);
  const isEdited = edited.ok && edited.data.page !== null;
  const current = isEdited ? (edited.data as { page: PageContent }).page : (sw ? DEFAULTS_SW : DEFAULTS)[chosen];
  const { notice: _notice, ...editable } = current;
  return (
    <main style={page}>
      <h1>Website content</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <p>Choose a page, edit its text, and save. Plain text only (tags are removed). Buttons may link inside the site or to https:// addresses.</p>
      <p>Language: <Link href={`/admin/site?key=${chosen}`} style={!sw ? { fontWeight: 700 } : undefined}>English</Link> · <Link href={`/admin/site?key=sw_${chosen}`} style={sw ? { fontWeight: 700 } : undefined}>Kiswahili</Link></p>
      <p>{KEYS.map((k) => <span key={k}><Link href={`/admin/site?key=${sw ? "sw_" : ""}${k}`} style={k === chosen ? { fontWeight: 700 } : undefined}>{k}</Link>{" · "}</span>)}</p>
      <p style={{ color: "#555" }}>{isEdited ? "This page has been edited." : "This page shows the built-in text. Saving replaces it."}</p>
      <form action={saveSiteContent} style={card}>
        <input type="hidden" name="key" value={storeKey} />
        <label htmlFor="json">Page content (JSON: title, intro, sections [heading, body, bullets], optional cta [label, href])</label>
        <textarea id="json" name="json" rows={22} defaultValue={JSON.stringify(editable, null, 2)} style={{ ...field, fontFamily: "monospace" }} />
        <button type="submit" style={button}>Save page</button>
      </form>
      {isEdited ? (
        <form action={resetSiteContent}>
          <input type="hidden" name="key" value={storeKey} />
          <button type="submit" style={buttonQuiet}>Go back to the built-in text</button>
        </form>
      ) : null}
      <p style={{ color: "#555" }}>Terms, privacy and cookie pages ship as placeholders. Have a lawyer review the real wording before launch.</p>
    </main>
  );
}
