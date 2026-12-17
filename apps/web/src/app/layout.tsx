import type { ReactNode } from "react";
import type { Viewport } from "next";
import PlatformBanner from "@/components/platform-banner";
import { getLang } from "@/lib/lang";
import "./globals.css";

export const metadata = { title: "Commerce SaaS", description: "Launch and run your online store." };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default async function RootLayout({ children }: { children: ReactNode }) {
  const lang = await getLang(); // the page's language is what a screen reader will use to pronounce it
  return (
    <html lang={lang}>
      <body>
        <a href="#main-content" className="skip-link">{lang === "sw" ? "Ruka hadi maudhui" : "Skip to main content"}</a>
        <PlatformBanner />
        <div id="main-content" tabIndex={-1}>{children}</div>
      </body>
    </html>
  );
}
