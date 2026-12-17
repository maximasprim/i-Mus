import { deletePlatformFlag, savePlatformFlag, savePlatformSetting } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Settings = {
  maintenance: { enabled: boolean; message: string };
  announcement: { active: boolean; level: string; text: string; until: string | null };
  signups_open: { open: boolean };
  currencies: { supported: string[]; default: string };
};
type Flag = { key: string; description: string; enabled: boolean; rollout_pct: number; allow_tenants: string[]; deny_tenants: string[] };

export default async function PlatformSettings({ searchParams }: { searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { error, saved } = await searchParams;
  const [s, f] = await Promise.all([authed<{ settings: Settings }>("/admin/settings"), authed<{ flags: Flag[] }>("/admin/flags")]);
  if (!s.ok) return <main style={page}><div role="alert" style={errorBox}>{s.message}</div></main>;
  const v = s.data.settings;
  const flags = f.ok ? f.data.flags : [];
  return (
    <main style={page}>
      <h1>Platform settings and feature flags</h1>
      <p>Only the platform owner can save changes. Every change is written to the audit trail.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <h2>Maintenance mode</h2>
      <form action={savePlatformSetting} style={card}>
        <input type="hidden" name="key" value="maintenance" />
        <label><input type="checkbox" name="enabled" defaultChecked={v.maintenance.enabled} /> Maintenance on</label>
        <p style={{ color: "#555" }}>While on, shoppers cannot place orders and nobody can create a new account. Payments already in progress still complete, and people can still sign in, browse, and use staff tools.</p>
        <label htmlFor="mm">Message shown to visitors</label>
        <input id="mm" name="message" maxLength={300} defaultValue={v.maintenance.message} style={field} />
        <button type="submit" style={button}>Save</button>
      </form>

      <h2>Announcement banner</h2>
      <form action={savePlatformSetting} style={card}>
        <input type="hidden" name="key" value="announcement" />
        <label><input type="checkbox" name="active" defaultChecked={v.announcement.active} /> Show the banner</label>
        <label htmlFor="al">Level</label>
        <select id="al" name="level" defaultValue={v.announcement.level} style={field}><option value="info">Information</option><option value="warning">Warning</option><option value="critical">Critical</option></select>
        <label htmlFor="at">Text</label>
        <input id="at" name="text" maxLength={300} defaultValue={v.announcement.text} style={field} />
        <label htmlFor="au">Hide after (optional date)</label>
        <input id="au" name="until" type="date" defaultValue={v.announcement.until ?? ""} style={{ ...field, width: "auto" }} />
        <button type="submit" style={button}>Save</button>
      </form>

      <h2>New sign-ups</h2>
      <form action={savePlatformSetting} style={card}>
        <input type="hidden" name="key" value="signups_open" />
        <label><input type="checkbox" name="open" defaultChecked={v.signups_open.open} /> Allow new accounts to be created</label>
        <button type="submit" style={button}>Save</button>
      </form>

      <h2>Supported currencies</h2>
      <form action={savePlatformSetting} style={card}>
        <input type="hidden" name="key" value="currencies" />
        <label htmlFor="cs">Three-letter codes, separated by commas</label>
        <input id="cs" name="supported" defaultValue={v.currencies.supported.join(", ")} style={field} />
        <label htmlFor="cd">Default</label>
        <input id="cd" name="default" maxLength={3} defaultValue={v.currencies.default} style={{ ...field, width: "6rem" }} />
        <p style={{ color: "#555" }}>This list is published for apps to read. Shops still price in KES: the checkout, M-Pesa and reports are built for one currency, so adding codes here does not by itself let a shop sell in them.</p>
        <button type="submit" style={button}>Save</button>
      </form>

      <h2>Feature flags</h2>
      <p>A flag decides, per shop, whether a feature is on. Order of rules: switched off means off for everyone; then the "never" list; then the "always" list; then the percentage (each shop gets a fixed place from 0 to 99, so raising the percentage only ever adds shops). Features read their flag in code, so a new flag does nothing until something checks it.</p>
      {flags.map((x) => (
        <form key={x.key} action={savePlatformFlag} style={card}>
          <input type="hidden" name="key" value={x.key} />
          <strong>{x.key}</strong>
          <label htmlFor={`d-${x.key}`}>What it is for</label>
          <input id={`d-${x.key}`} name="description" maxLength={200} defaultValue={x.description} style={field} />
          <label><input type="checkbox" name="enabled" defaultChecked={x.enabled} /> On</label>
          <label htmlFor={`p-${x.key}`}>Percentage of shops (0 to 100)</label>
          <input id={`p-${x.key}`} name="rollout_pct" type="number" min={0} max={100} defaultValue={x.rollout_pct} style={{ ...field, width: "6rem" }} />
          <label htmlFor={`a-${x.key}`}>Always on for these shop ids</label>
          <textarea id={`a-${x.key}`} name="allow_tenants" rows={2} defaultValue={x.allow_tenants.join("\n")} style={field} />
          <label htmlFor={`n-${x.key}`}>Never on for these shop ids</label>
          <textarea id={`n-${x.key}`} name="deny_tenants" rows={2} defaultValue={x.deny_tenants.join("\n")} style={field} />
          <button type="submit" style={button}>Save flag</button>
          <button type="submit" formAction={deletePlatformFlag} style={buttonQuiet}>Delete</button>
        </form>
      ))}
      <form action={savePlatformFlag} style={card}>
        <strong>New flag</strong>
        <label htmlFor="nk">Key (lower-case letters, digits, underscores)</label>
        <input id="nk" name="key" required minLength={3} maxLength={40} pattern="[a-z][a-z0-9_]{2,39}" style={field} />
        <label htmlFor="nd">What it is for</label>
        <input id="nd" name="description" maxLength={200} style={field} />
        <label><input type="checkbox" name="enabled" /> On</label>
        <label htmlFor="np">Percentage of shops</label>
        <input id="np" name="rollout_pct" type="number" min={0} max={100} defaultValue={0} style={{ ...field, width: "6rem" }} />
        <button type="submit" style={button}>Create flag</button>
      </form>
    </main>
  );
}
