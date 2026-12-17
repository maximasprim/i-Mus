import Link from "next/link";
import ContentView from "@/components/content-view";
import ProductPreview from "@/components/product-preview";
import { getPage } from "@/content/site";
import { siteUi } from "@/content/site-ui";
import { getLang } from "@/lib/lang";

export default async function Home() {
  const lang = await getLang();
  const t = siteUi(lang).home;
  const c = await getPage("home", lang);
  return (
    <>
      <ContentView c={c} hero />
      <section className="wrap" style={{ paddingBottom: "3rem" }}>
        <h2>{t.how}</h2>
        <ProductPreview />
      </section>
      <section className="section" style={{ background: "var(--soft)" }}>
        <div className="wrap">
          <h2>{t.ready}</h2>
          <p className="lead">{t.readyText}</p>
          <p><Link className="btn" href="/register">{t.create}</Link> <Link className="btn quiet" href="/pricing">{t.pricing}</Link> <Link className="btn quiet" href="/contact">{t.talk}</Link></p>
        </div>
      </section>
    </>
  );
}
