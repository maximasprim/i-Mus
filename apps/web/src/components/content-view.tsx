import Link from "next/link";
import type { PageContent } from "@/content/site";
import { siteUi } from "@/content/site-ui";
import { getLang } from "@/lib/lang";

// Renders an edited or built-in page. Text only: content is plain text, never HTML.
export default async function ContentView({ c, hero = false }: { c: PageContent; hero?: boolean }) {
  const t = siteUi(await getLang());
  return (
    <>
      <section className={hero ? "hero" : "section"}>
        <div className="wrap fade">
          <h1 style={hero ? undefined : { fontSize: "clamp(1.8rem,4vw,2.6rem)", margin: "0 0 .75rem" }}>{c.title}</h1>
          {c.intro ? <p className="lead">{c.intro}</p> : null}
          {c.notice ? <p className="notice" role="note"><strong>{t.draft}</strong> {c.notice}</p> : null}
          {c.cta ? <p><Link className="btn" href={c.cta.href}>{c.cta.label}</Link></p> : null}
        </div>
      </section>
      {c.sections.length > 0 ? (
        <section className="wrap" style={{ paddingBottom: "3rem" }}>
          <div className="grid">
            {c.sections.map((s, i) => (
              <div key={i} className="card fade">
                {s.heading ? <h2 style={{ fontSize: "1.2rem" }}>{s.heading}</h2> : null}
                {s.body ? <p style={{ whiteSpace: "pre-line" }}>{s.body}</p> : null}
                {s.bullets.length > 0 ? <ul className="tick">{s.bullets.map((b, j) => <li key={j}>{b}</li>)}</ul> : null}
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </>
  );
}
