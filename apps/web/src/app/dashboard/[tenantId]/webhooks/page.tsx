import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";
import { createWebhook, deleteWebhook, retryWebhookDelivery, rotateWebhookSecret, setWebhookActive, testWebhook } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Endpoint = { id: string; url: string; events: string[]; is_active: boolean; failed_in_a_row: number; disabled_reason: string | null; secret_hint: string };
type Delivery = { id: string; event: string; status: string; attempts: number; last_status_code: number | null; last_error: string | null; created_at: string };
type Data = { events: string[]; max_endpoints: number; endpoints: Endpoint[] };

const EVENT_TEXT: Record<string, string> = {
  "order.created": "An order is placed",
  "order.paid": "An order is paid",
  "order.status_changed": "An order changes status",
  "refund.recorded": "A refund is recorded",
  "shipment.shipped": "A parcel is sent",
  "shipment.delivered": "A parcel is delivered",
  "review.submitted": "A shopper submits a review",
};

export default async function Webhooks({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; created?: string; tested?: string }> }) {
  const { tenantId } = await params;
  const sp = await searchParams;
  const r = await authed<Data>(`/tenants/${tenantId}/webhooks`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  const secret = sp.created ? (await cookies()).get("wh_secret")?.value : undefined;
  const recent = await Promise.all(d.endpoints.map(async (e) => {
    const x = await authed<Delivery[]>(`/tenants/${tenantId}/webhooks/${e.id}/deliveries?limit=5`);
    return [e.id, x.ok ? x.data : []] as const;
  }));
  const byEndpoint = new Map(recent);

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Webhooks</h1>
      <p>A webhook tells your own system (accounting, a courier, a spreadsheet) the moment something happens in your shop. Each message is signed so your system can check it really came from here. Only the shop owner can manage webhooks.</p>
      {sp.error ? <div role="alert" style={errorBox}>{sp.error}</div> : null}
      {sp.tested ? <div role="status" style={okBox}>Test message queued. It is sent within a minute; refresh to see the result.</div> : null}
      {secret ? (
        <div role="status" style={okBox}>
          <strong>Copy your signing secret now. It is shown only once.</strong>
          <p><code style={{ wordBreak: "break-all" }}>{secret}</code></p>
        </div>
      ) : null}

      {d.endpoints.map((e) => (
        <section key={e.id} style={card} aria-labelledby={`w-${e.id}`}>
          <h2 id={`w-${e.id}`} style={{ fontSize: "1.05rem", wordBreak: "break-all" }}>{e.url}</h2>
          <p style={{ margin: 0 }}>{e.is_active ? "On" : "Off"} · secret ends {e.secret_hint} · {e.events.map((x) => EVENT_TEXT[x] ?? x).join(", ")}</p>
          {e.disabled_reason ? <p role="alert" style={{ color: "#b91c1c" }}>{e.disabled_reason}</p> : null}
          <div style={{ display: "flex", gap: ".5rem", flexWrap: "wrap", margin: ".75rem 0" }}>
            {[
              { act: testWebhook, label: "Send a test", extra: null },
              { act: setWebhookActive, label: e.is_active ? "Turn off" : "Turn on", extra: <input type="hidden" name="active" value={e.is_active ? "0" : "1"} /> },
              { act: rotateWebhookSecret, label: "New secret", extra: null },
              { act: deleteWebhook, label: "Delete", extra: null },
            ].map((b) => (
              <form key={b.label} action={b.act}>
                <input type="hidden" name="tenant_id" value={tenantId} /><input type="hidden" name="id" value={e.id} />{b.extra}
                <button type="submit" style={buttonQuiet}>{b.label}</button>
              </form>
            ))}
          </div>
          <h3 style={{ fontSize: ".95rem" }}>Recent messages</h3>
          {(byEndpoint.get(e.id) ?? []).length === 0 ? <p className="muted">None yet.</p> : (
            <ul style={{ paddingLeft: "1.1rem" }}>
              {(byEndpoint.get(e.id) ?? []).map((x) => (
                <li key={x.id}>
                  {x.event} · {x.status}{x.last_status_code ? ` (${x.last_status_code})` : ""} · {x.attempts} {x.attempts === 1 ? "try" : "tries"}{x.last_error ? ` · ${x.last_error}` : ""}
                  {x.status === "failed" ? (
                    <form action={retryWebhookDelivery} style={{ display: "inline", marginLeft: ".5rem" }}>
                      <input type="hidden" name="tenant_id" value={tenantId} /><input type="hidden" name="delivery_id" value={x.id} />
                      <button type="submit" style={{ ...buttonQuiet, padding: ".15rem .6rem" }}>Try again</button>
                    </form>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}

      {d.endpoints.length < d.max_endpoints ? (
        <form action={createWebhook} style={card}>
          <h2>Add a webhook</h2>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <label htmlFor="wh-url">Address your system listens on (must start with https://)</label>
          <input id="wh-url" name="url" type="url" required maxLength={500} placeholder="https://hooks.example.com/shop" style={field} />
          <fieldset style={{ border: 0, padding: 0, margin: "0 0 1rem" }}>
            <legend>Tell me when</legend>
            {d.events.map((ev) => <label key={ev} style={{ display: "block" }}><input type="checkbox" name="events" value={ev} defaultChecked={ev !== "review.submitted"} /> {EVENT_TEXT[ev] ?? ev}</label>)}
          </fieldset>
          <button type="submit" style={button}>Add webhook</button>
        </form>
      ) : <p>You have reached the limit of {d.max_endpoints} webhooks.</p>}

      <section style={card} aria-labelledby="verify-h">
        <h2 id="verify-h">Checking a message in your system</h2>
        <p>Each message carries <code>X-Webhook-Signature: t=&lt;time&gt;,v1=&lt;hex&gt;</code>. Compute HMAC-SHA256 of <code>&lt;time&gt;.&lt;raw body&gt;</code> with your secret, compare it with <code>v1</code>, and reject messages older than 5 minutes. <code>X-Webhook-Id</code> is the same on every retry of one event, so keep the ones you have handled and ignore repeats. Answer with any 2xx status to confirm; anything else is retried for about a day.</p>
      </section>
    </main>
  );
}
