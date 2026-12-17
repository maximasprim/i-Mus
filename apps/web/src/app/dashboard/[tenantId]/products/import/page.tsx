import Link from "next/link";
import ImportBox from "./import-box";
import { page } from "@/lib/ui";
import { apiCall } from "@/lib/api";
import { getToken } from "@/lib/session";

type Job = { id: string; status: string; total_rows: number; created: number; skipped: number; invalid_rows: number; message: string; created_at: string };

export default async function ImportProducts({ params }: { params: Promise<{ tenantId: string }> }) {
  const { tenantId } = await params;
  const token = await getToken();
  const jobs = token ? await apiCall<{ items: Job[] }>(`/tenants/${encodeURIComponent(tenantId)}/products/import/jobs`, { token }) : null;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/products`}>← Products</Link></p>
      <h1>Import or export products</h1>
      <p>
        <a href={`/dashboard/${tenantId}/products/export`}>Download your products as CSV</a> (a good starting template).
      </p>
      <p style={{ color: "#555" }}>
        Columns: <code>name</code> and <code>price</code> (shillings) are required; <code>slug</code>, <code>sku</code>, <code>description</code> and <code>status</code> (draft or published) are optional.
        Up to 500 products are saved at once; files of up to 5,000 products are saved in the background. Products whose slug already exists are skipped, never changed. Photos, categories and stock are added afterwards.
      </p>
      <ImportBox tenantId={tenantId} />
      {jobs?.ok && jobs.data.items.length > 0 ? (
        <section aria-label="Recent imports">
          <h2>Recent imports</h2>
          <ul>
            {jobs.data.items.map((j) => (
              <li key={j.id}>
                {new Date(j.created_at).toLocaleString("en-KE", { timeZone: "Africa/Nairobi" })} · {j.total_rows} rows · <strong>{j.status}</strong>
                {j.status === "done" ? ` · ${j.created} created, ${j.skipped} skipped, ${j.invalid_rows} with problems left out` : ""}
                {j.message ? ` · ${j.message}` : ""}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </main>
  );
}
