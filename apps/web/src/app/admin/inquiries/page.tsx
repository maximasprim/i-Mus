import { markInquiry } from "@/app/actions";
import { authed } from "@/lib/session";
import { buttonQuiet, card, errorBox, okBox, page } from "@/lib/ui";

type Inquiry = { id: string; name: string; email: string; phone: string | null; company: string | null; message: string; status: string; created_at: string };

export default async function Inquiries({ searchParams }: { searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { error, saved } = await searchParams;
  const r = await authed<{ inquiries: Inquiry[] }>("/admin/site/inquiries");
  if (!r.ok) return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  return (
    <main style={page}>
      <h1>Sales inquiries</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {r.data.inquiries.length === 0 ? <p>No inquiries yet.</p> : null}
      {r.data.inquiries.map((i) => (
        <div key={i.id} style={card}>
          <strong>{i.name}</strong>{i.company ? ` · ${i.company}` : ""} · {i.status}
          <div style={{ color: "#555" }}><a href={`mailto:${i.email}`}>{i.email}</a>{i.phone ? ` · ${i.phone}` : ""} · {new Date(i.created_at).toLocaleString("en-KE")}</div>
          <p style={{ whiteSpace: "pre-line" }}>{i.message}</p>
          <form action={markInquiry}>
            <input type="hidden" name="id" value={i.id} />
            <input type="hidden" name="status" value={i.status === "new" ? "handled" : "new"} />
            <button type="submit" style={buttonQuiet}>{i.status === "new" ? "Mark as handled" : "Mark as new"}</button>
          </form>
        </div>
      ))}
    </main>
  );
}
