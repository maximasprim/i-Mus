import type { Metadata } from "next";
import { notFound } from "next/navigation";
import ContentView from "@/components/content-view";
import { DEFAULTS, getPage, type PageKey } from "@/content/site";
import { getLang } from "@/lib/lang";

// Pages with their own screens (home, pricing, contact) live in their own folders; every other key renders here.
const GENERIC = new Set<string>(["features", "solutions", "ai", "marketplace", "integrations", "security", "about", "help", "terms", "privacy", "cookies"]);

export async function generateMetadata({ params }: { params: Promise<{ page: string }> }): Promise<Metadata> {
  const { page } = await params;
  if (!GENERIC.has(page)) return {};
  const c = await getPage(page as PageKey, await getLang());
  return { title: c.title, description: c.intro.slice(0, 160) };
}

export default async function Generic({ params }: { params: Promise<{ page: string }> }) {
  const { page } = await params;
  if (!GENERIC.has(page) || !(page in DEFAULTS)) notFound();
  return <ContentView c={await getPage(page as PageKey, await getLang())} />;
}
