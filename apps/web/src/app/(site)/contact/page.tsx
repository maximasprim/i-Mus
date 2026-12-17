import type { Metadata } from "next";
import ContentView from "@/components/content-view";
import { sendInquiry } from "@/app/actions";
import { getPage } from "@/content/site";
import { siteUi } from "@/content/site-ui";
import { getLang } from "@/lib/lang";

export async function generateMetadata(): Promise<Metadata> {
  const lang = await getLang();
  return { title: siteUi(lang).contact.metaTitle, description: lang === "sw" ? "Tuambie kuhusu biashara yako na unachohitaji." : "Tell us about your business and what you need." };
}

export default async function Contact({ searchParams }: { searchParams: Promise<{ error?: string; sent?: string }> }) {
  const { error, sent } = await searchParams;
  const lang = await getLang();
  const t = siteUi(lang).contact;
  const c = await getPage("contact", lang);
  return (
    <>
      <ContentView c={c} />
      <section className="wrap" style={{ paddingBottom: "3rem", maxWidth: 640 }}>
        {sent ? <div role="status" className="notice" style={{ background: "#f0fdf4", borderColor: "#15803d" }}>{t.thanks}</div> : (
          <form action={sendInquiry}>
            {error ? <div role="alert" className="notice" style={{ background: "#fef2f2", borderColor: "#b91c1c" }}>{error}</div> : null}
            <label htmlFor="name">{t.name}</label>
            <input id="name" name="name" required minLength={2} maxLength={120} autoComplete="name" />
            <label htmlFor="email">{t.email}</label>
            <input id="email" name="email" type="email" required autoComplete="email" />
            <label htmlFor="phone">{t.phone}</label>
            <input id="phone" name="phone" inputMode="tel" autoComplete="tel" />
            <label htmlFor="company">{t.company}</label>
            <input id="company" name="company" maxLength={160} autoComplete="organization" />
            <label htmlFor="message">{t.message}</label>
            <textarea id="message" name="message" rows={5} required minLength={10} maxLength={3000} />
            <div aria-hidden="true" style={{ position: "absolute", left: "-9999px" }}>
              <label htmlFor="website">{t.leaveEmpty}</label>
              <input id="website" name="website" tabIndex={-1} autoComplete="off" />
            </div>
            <button type="submit" className="btn" style={{ border: 0, cursor: "pointer", fontSize: "1rem" }}>{t.send}</button>
          </form>
        )}
      </section>
    </>
  );
}
