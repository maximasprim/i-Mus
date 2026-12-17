import { NextResponse } from "next/server";
import { host } from "@/lib/shopper";
import { fetchStorefrontTheme } from "@/lib/api";

const BACKGROUNDS = { classic: "#ffffff", modern: "#fafafa", earthy: "#fbf7f0" } as const;

// One manifest per shop, built from the shop's own name and colour, so "Add to home screen" installs that shop, not the platform.
export async function GET() {
  const theme = await fetchStorefrontTheme(await host());
  const name = theme.title || "Shop";
  const body = {
    name,
    short_name: name.length > 12 ? name.slice(0, 12).trimEnd() : name,
    description: theme.tagline || undefined,
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    theme_color: theme.accent,
    background_color: BACKGROUNDS[theme.preset] ?? "#ffffff",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
  return new NextResponse(JSON.stringify(body), { headers: { "Content-Type": "application/manifest+json", "Cache-Control": "public, max-age=300" } });
}
