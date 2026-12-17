import Link from "next/link";
import { notFound } from "next/navigation";
import { deleteSupportArticle, saveSupportArticle, setSupportAssistant, setSupportRequestStatus } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Articles = { items: { id: string; title: string; body: string; published: boolean }[]; max: number };
type Settings = { enabled: boolean; ai_available: boolean };
type Requests = { items: { id: string; name: string; contact: string; message: string; reason: string | null; created_at: string }[] };

export default async function Support({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const [arts, settings, reqs] = await Promise.all([
    authed<Articles>(`/tenants/${tenantId}/support/articles`), authed<Settings>(`/tenants/${tenantId}/support/settings`), authed<Requests>(`/tenants/${tenantId}/support/requests`),
  ]);
  // Support staff can handle requests without being allowed to edit the approved articles, so only give up when neither is readable.
  if (!arts.ok && !reqs.ok) {
    if (arts.status === 404 || arts.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{arts.message}</div></main>;
  }
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Customer help</h1>
      <p>Write the answers you approve: delivery times, returns, payment, opening hours. The shop&apos;s help box answers shoppers using only these articles. Questions it cannot answer, and sensitive ones (payment problems, complaints, safety, order problems), are sent to you as requests below.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      {settings.ok ? (
        <form action={setSupportAssistant} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <h2>Help box on your shop</h2>
          {!settings.data.ai_available ? <p role="note">AI is not switched on for the platform yet. Shoppers will still see the box and can send you a request.</p> : null}
          <p>Currently: <strong>{settings.data.enabled ? "on" : "off"}</strong>. Each answered question uses your monthly AI allowance.</p>
          <button type="submit" name="enabled" value={settings.data.enabled ? "false" : "true"} style={button}>{settings.data.enabled ? "Turn off" : "Turn on"}</button>
        </form>
      ) : null}

      <h2>Requests from shoppers</h2>
      {!reqs.ok || reqs.data.items.length === 0 ? <p>No open requests.</p> : reqs.data.items.map((r) => (
        <form key={r.id} action={setSupportRequestStatus} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <input type="hidden" name="request_id" value={r.id} />
          <input type="hidden" name="status" value="resolved" />
          <p><strong>{r.name}</strong> · {r.contact} · {new Date(r.created_at).toLocaleString("en-KE", { timeZone: "Africa/Nairobi" })}{r.reason ? ` · ${r.reason}` : ""}</p>
          <p style={{ whiteSpace: "pre-wrap" }}>{r.message}</p>
          <button type="submit" style={buttonQuiet}>Mark resolved</button>
        </form>
      ))}

      {arts.ok ? (<>
      <h2>Approved articles ({arts.data.items.length} of {arts.data.max})</h2>
      {arts.data.items.map((a) => (
        <div key={a.id} style={card}>
          <form action={saveSupportArticle}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="article_id" value={a.id} />
            <label htmlFor={`t-${a.id}`}>Title</label>
            <input id={`t-${a.id}`} name="title" defaultValue={a.title} maxLength={120} required style={field} />
            <label htmlFor={`b-${a.id}`}>Answer</label>
            <textarea id={`b-${a.id}`} name="body" defaultValue={a.body} rows={4} maxLength={4000} required style={field} />
            <label><input type="checkbox" name="published" defaultChecked={a.published} /> Use this to answer shoppers</label>
            <p><button type="submit" style={button}>Save</button></p>
          </form>
          <form action={deleteSupportArticle}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="article_id" value={a.id} />
            <button type="submit" style={buttonQuiet}>Delete</button>
          </form>
        </div>
      ))}
      <form action={saveSupportArticle} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <h3>Add an article</h3>
        <label htmlFor="new-title">Title (what a shopper would ask about, e.g. Delivery times)</label>
        <input id="new-title" name="title" maxLength={120} required style={field} />
        <label htmlFor="new-body">Answer (only say things that are true; the assistant repeats this and nothing else)</label>
        <textarea id="new-body" name="body" rows={4} maxLength={4000} required style={field} />
        <label><input type="checkbox" name="published" defaultChecked /> Use this to answer shoppers</label>
        <p><button type="submit" style={button}>Add article</button></p>
      </form>
      </>) : null}
    </main>
  );
}
