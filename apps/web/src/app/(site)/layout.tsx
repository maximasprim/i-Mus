import type { Metadata } from "next";
import type { ReactNode } from "react";
import SiteShell from "@/components/site-shell";

export const metadata: Metadata = {
  title: { default: "Commerce SaaS: launch and run your online shop", template: "%s | Commerce SaaS" },
  description: "Launch an online shop, take M-Pesa payments, manage stock and orders, and use AI that works from your own data.",
  openGraph: { type: "website", title: "Commerce SaaS", description: "Launch and run your online shop from one place." },
};

export default function SiteLayout({ children }: { children: ReactNode }) {
  return <SiteShell>{children}</SiteShell>;
}
