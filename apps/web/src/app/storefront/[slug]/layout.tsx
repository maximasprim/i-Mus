import type { CSSProperties, ReactNode } from "react";
import { headers } from "next/headers";
import Link from "next/link";
import type { Metadata, Viewport } from "next";
import PwaRegister from "@/components/pwa-register";
import ShopLink from "@/components/shop-link";
import { accountText, shopText } from "@/lib/shop-text";
import { shopperToken } from "@/lib/shopper";
import { getLang, LANG_LABEL } from "@/lib/lang";
import { apiCall, fetchStorefrontLayout, fetchStorefrontTheme } from "@/lib/api";

export const dynamic = "force-dynamic";

// Looks are a fixed set of presets: the shop chooses among them, it never supplies CSS or HTML.
const FONTS = {
  classic: 'system-ui, -apple-system, "Segoe UI", sans-serif',
  modern: '"Helvetica Neue", Arial, sans-serif',
  earthy: 'Georgia, "Times New Roman", serif',
} as const;
const BACKGROUNDS = { classic: "#ffffff", modern: "#fafafa", earthy: "#fbf7f0" } as const;

export async function generateViewport(): Promise<Viewport> {
  const theme = await fetchStorefrontTheme((await headers()).get("host") ?? "");
  return { themeColor: theme.accent, width: "device-width", initialScale: 1 };
}

export async function generateMetadata(): Promise<Metadata> {
  const h = await headers();
  const host = h.get("host") ?? "";
  const proto = h.get("x-forwarded-proto") === "http" ? "http" : process.env.NODE_ENV === "production" ? "https" : "http";
  const [theme, layout] = await Promise.all([fetchStorefrontTheme(host), fetchStorefrontLayout(host)]);
  const title = layout.seo_title || theme.title;
  const description = layout.seo_description || theme.tagline || undefined;
  return {
    metadataBase: new URL(`${proto}://${host}`), // so the sharing image and icon get this shop's own address
    manifest: "/manifest.webmanifest",
    appleWebApp: { capable: true, title: theme.title, statusBarStyle: "default" },
    title: { default: title, template: `%s | ${theme.title}` },
    description,
    openGraph: { title, description, siteName: theme.title, ...(layout.images.includes("social") ? { images: ["/images/social"] } : {}) },
    ...(layout.images.includes("favicon") ? { icons: { icon: "/images/favicon" } } : {}),
  };
}

export default async function StorefrontLayout({ children }: { children: ReactNode }) {
  const host = (await headers()).get("host") ?? "";
  const lang = await getLang();
  const t = shopText(lang);
  const a = accountText(lang);
  const signedIn = Boolean(await shopperToken()); // the account page itself checks the sign-in is still valid
  const [theme, layout] = await Promise.all([fetchStorefrontTheme(host), fetchStorefrontLayout(host)]);
  const pg = await apiCall<{ pages: { key: string; title: string }[] }>("/storefront/pages", { headers: { "X-Storefront-Host": host } });
  const pages = pg.ok ? pg.data.pages : [];
  const style = { "--accent": theme.accent, fontFamily: FONTS[theme.preset], background: BACKGROUNDS[theme.preset], minHeight: "100vh" } as CSSProperties;
  return (
    <div style={style}>
      <PwaRegister />
      {theme.announcement ? (
        <div role="note" style={{ background: theme.accent, color: "#fff", textAlign: "center", padding: ".5rem 1rem" }}>{theme.announcement}</div>
      ) : null}
      {theme.has_logo ? (
        <header style={{ textAlign: "center", padding: "1rem 1rem 0" }}>
          <Link href="/"><img src="/logo" alt={theme.title} style={{ maxHeight: 64, maxWidth: "80%" }} /></Link>
        </header>
      ) : null}
      {layout.nav.length > 0 ? (
        <nav aria-label={t.menu} style={{ textAlign: "center", padding: ".75rem 1rem 0" }}>
          {layout.nav.map((n) => <ShopLink key={n.href + n.label} href={n.href} style={{ margin: "0 .75rem" }}>{n.label}</ShopLink>)}
        </nav>
      ) : null}
      <form method="get" action="/search" role="search" aria-label={t.searchShop} style={{ textAlign: "center", padding: ".75rem 1rem 0" }}>
        <input type="search" name="q" maxLength={100} aria-label={t.searchShop} placeholder={t.searchShop} style={{ padding: ".4rem .6rem", width: "min(100%, 22rem)" }} />{" "}
        <button type="submit" style={{ padding: ".4rem .8rem" }}>{t.search}</button>{" "}
        <Link href={signedIn ? "/account" : "/account/login"}>{signedIn ? a.account : a.signIn}</Link>
      </form>
      {children}
      {layout.footer_links.length > 0 ? (
        <nav aria-label={t.footerLinks} style={{ textAlign: "center", padding: "1.5rem 1rem 0" }}>
          {layout.footer_links.map((n) => <ShopLink key={n.href + n.label} href={n.href} style={{ margin: "0 .6rem" }}>{n.label}</ShopLink>)}
        </nav>
      ) : null}
      {pages.length > 0 ? (
        <nav aria-label={t.info} style={{ textAlign: "center", padding: "1.5rem 1rem 0" }}>
          {pages.map((p) => <Link key={p.key} href={`/pages/${p.key}`} style={{ margin: "0 .6rem" }}>{p.title}</Link>)}
        </nav>
      ) : null}
      <p style={{ textAlign: "center", color: "#555", padding: "1rem 1rem 0" }}>
        {t.language}: {(["en", "sw"] as const).map((l) => (l === lang ? <strong key={l} style={{ margin: "0 .4rem" }}>{LANG_LABEL[l]}</strong> : <a key={l} href={`/lang?to=${l}`} style={{ margin: "0 .4rem" }}>{LANG_LABEL[l]}</a>))}
      </p>
      {theme.footer ? <footer style={{ textAlign: "center", color: "#555", padding: "2rem 1rem" }}>{theme.footer}</footer> : null}
    </div>
  );
}
