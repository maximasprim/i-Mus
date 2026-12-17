import Link from "next/link";
import type { ReactNode } from "react";

import { siteUi } from "@/content/site-ui";
import { getLang, LANG_LABEL, LANGS } from "@/lib/lang";
import { headers } from "next/headers";

const NAV = ["features", "solutions", "ai", "marketplace", "pricing", "help"] as const;
const FOOT = ["integrations", "security", "about", "contact", "terms", "privacy", "cookies"] as const;

export const SITE_CSS = `
.site{--ink:#14211a;--muted:#4b5a52;--accent:#14532d;--soft:#f3f7f4;--line:#d6e0d9;color:var(--ink);background:#fff;min-height:100vh;display:flex;flex-direction:column}
.site a{color:var(--accent)}
.site .skip{position:absolute;left:-9999px}.site .skip:focus{left:1rem;top:1rem;background:#fff;padding:.5rem 1rem;z-index:10}
.site header{border-bottom:1px solid var(--line);background:#fff;position:sticky;top:0;z-index:5}
.site .bar{max-width:1100px;margin:0 auto;padding:.8rem 1.25rem;display:flex;flex-wrap:wrap;gap:.75rem 1.5rem;align-items:center;justify-content:space-between}
.site nav{display:flex;flex-wrap:wrap;gap:.5rem 1.1rem}.site nav a{text-decoration:none;color:var(--ink)}.site nav a:hover,.site nav a:focus-visible{text-decoration:underline}
.site .brand{font-weight:700;text-decoration:none;color:var(--ink)}
.site main{flex:1}.site .wrap{max-width:1100px;margin:0 auto;padding:0 1.25rem}
.site .hero{background:linear-gradient(180deg,var(--soft),#fff);padding:4rem 0 3rem}.site .hero h1{font-size:clamp(2rem,5vw,3.4rem);line-height:1.1;margin:0 0 1rem;max-width:18ch}
.site .lead{font-size:1.2rem;color:var(--muted);max-width:60ch}
.site .btn{display:inline-block;padding:.8rem 1.4rem;border-radius:8px;background:var(--accent);color:#fff!important;text-decoration:none;font-weight:600;transition:transform .15s ease,box-shadow .15s ease}
.site .btn:hover,.site .btn:focus-visible{transform:translateY(-1px);box-shadow:0 4px 14px rgba(20,83,45,.25)}
.site .btn.quiet{background:transparent;color:var(--accent)!important;border:1px solid var(--accent)}
.site .grid{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));margin:2rem 0}
.site .card{border:1px solid var(--line);border-radius:12px;padding:1.25rem;background:#fff}.site .card h2,.site .card h3{margin-top:0}
.site ul.tick{padding-left:1.1rem}.site ul.tick li{margin:.3rem 0}
.site .section{padding:2.5rem 0}.site .notice{background:#fff7e6;border:1px solid #d9a441;padding:.8rem 1rem;border-radius:8px;margin:1rem 0}
.site footer{border-top:1px solid var(--line);background:var(--soft);padding:1.5rem 0;color:var(--muted);font-size:.95rem}
.site .tabs{display:flex;gap:.5rem;flex-wrap:wrap;margin-bottom:.75rem}.site .tabs button{padding:.5rem .9rem;border:1px solid var(--line);border-radius:999px;background:#fff;cursor:pointer;font:inherit}
.site .tabs button[aria-selected="true"]{background:var(--accent);color:#fff;border-color:var(--accent)}
.site .fade{animation:fadein .35s ease both}@keyframes fadein{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.site input,.site textarea{display:block;width:100%;box-sizing:border-box;padding:.65rem .75rem;margin:.25rem 0 1rem;border:1px solid #7a8a80;border-radius:8px;font:inherit}
.site :focus-visible{outline:3px solid #1d4ed8;outline-offset:2px}
@media (prefers-reduced-motion:reduce){.site *{animation:none!important;transition:none!important}.site .btn:hover{transform:none}}
`;

export default async function SiteShell({ children }: { children: ReactNode }) {
  const lang = await getLang();
  const t = siteUi(lang);
  const here = (await headers()).get("x-pathname") ?? "/";
  return (
    <div className="site" lang={lang}>
      <style>{SITE_CSS}</style>
      <a className="skip" href="#content">{t.skip}</a>
      <header>
        <div className="bar">
          <Link className="brand" href="/">Commerce SaaS</Link>
          <nav aria-label={t.mainNav}>{NAV.map((k) => <Link key={k} href={`/${k}`}>{t.nav[k]}</Link>)}</nav>
          <nav aria-label={t.accountNav}>
            <Link href="/login">{t.signIn}</Link><Link className="btn" href="/register">{t.createAccount}</Link>
            <span aria-label={t.language}>{LANGS.map((l, i) => <span key={l}>{i > 0 ? " · " : ""}{l === lang ? <strong>{LANG_LABEL[l]}</strong> : <a href={`/lang?to=${l}&next=${encodeURIComponent(here)}`} hrefLang={l} lang={l}>{LANG_LABEL[l]}</a>}</span>)}</span>
          </nav>
        </div>
      </header>
      <main id="content">{children}</main>
      <footer>
        <div className="wrap" style={{ display: "flex", flexWrap: "wrap", gap: ".5rem 1.25rem", justifyContent: "space-between" }}>
          <span>© Commerce SaaS</span>
          <nav aria-label={t.footerNav}>{FOOT.map((k) => <Link key={k} href={`/${k}`}>{t.foot[k]}</Link>)}</nav>
        </div>
      </footer>
    </div>
  );
}
