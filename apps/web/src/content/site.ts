import { apiCall } from "@/lib/api";
import { DEFAULTS_SW } from "@/content/site.sw";
import type { Lang } from "@/lib/lang";

export type Section = { heading: string; body: string; bullets: string[] };
export type PageContent = { title: string; intro: string; sections: Section[]; cta?: { label: string; href: string }; notice?: string };
export const KEYS = ["home", "features", "solutions", "ai", "marketplace", "integrations", "security", "about", "help", "contact", "terms", "privacy", "cookies"] as const;
export type PageKey = (typeof KEYS)[number];

const s = (heading: string, body: string, bullets: string[] = []): Section => ({ heading, body, bullets });
const LEGAL = "Placeholder text. Replace it with wording reviewed by a lawyer before you launch. Edit it in Platform admin, Website content.";

// Built-in text, shown until a platform administrator edits a page. It describes only what the product does today.
export const DEFAULTS: Record<PageKey, PageContent> = {
  home: {
    title: "Launch, run and grow your online shop from one place",
    intro: "Set up a shop, take M-Pesa payments, manage stock and orders, and get help from AI that works only from your own data. Start free; upgrade when you grow.",
    cta: { label: "Create your shop", href: "/register" },
    sections: [
      s("Sell in minutes", "Add products with photos and variants, set delivery fees by county, choose a look, and publish your own web address.", ["Products, variants and photos", "Delivery zones and discount codes", "Your shop on yourname.platform or your own domain"]),
      s("Get paid the way your customers pay", "Customers pay with an M-Pesa prompt on their phone. Every payment is recorded in an append-only ledger, and refunds are recorded against the original payment.", ["M-Pesa STK Push", "Held-for-review payments when amounts do not match", "Refunds with an audit trail"]),
      s("Know what to do next", "Sales reports, a demand forecast and reorder suggestions come from your own orders, with the method and its limits shown.", ["Sales and top-product reports", "Forecasts with honest ranges", "Low-stock and reorder lists"]),
      s("AI that stays in its lane", "Listing drafts, marketing copy, a shopper assistant and a support assistant. The AI never touches money, orders or customers' data, and every change it suggests waits for your confirmation.", ["Off until you turn it on", "Monthly allowance per plan", "Prompts and replies are not stored"]),
    ],
  },
  features: {
    title: "Everything a growing shop needs",
    intro: "One system for the catalogue, stock, orders, payments, customers and reports.",
    cta: { label: "Start free", href: "/register" },
    sections: [
      s("Catalogue", "Categories, custom attributes, variants such as size and colour, photos and CSV import and export.", ["Import up to 5,000 products per file (files over 500 are saved in the background)", "Check the file before anything is saved"]),
      s("Inventory and purchasing", "Stock is reserved when an order is placed and taken off the shelf when it is dispatched. Record suppliers and purchase orders.", ["No overselling of the last unit", "Return goods to the shelf on a full refund"]),
      s("Orders and payments", "A clear order flow from payment to delivery, with M-Pesa payments, reconciliation of prompts that never called back, and refunds.", ["Order tracking link for customers", "Ledger kept separate from orders"]),
      s("Customers and promotions", "A customer list built from orders, discount codes with limits and dates, and risk checks that flag, never block, unusual activity.", ["Percent and fixed discounts", "Risk flags reviewed by a person"]),
      s("Reports", "Sales, top products, a demand forecast and reorder suggestions. Download CSV files for your accountant.", ["Figures come from your records, never estimated by AI"]),
      s("Your storefront", "Choose a look, announce a sale, add a help section and turn on the shopper assistant when you are ready.", ["Mobile-friendly pages", "Custom domain on paid plans"]),
    ],
  },
  solutions: {
    title: "Built for the way you sell",
    intro: "The same tools fit different kinds of business. These are examples of how shops use them.",
    cta: { label: "Create your shop", href: "/register" },
    sections: [
      s("Farms and fresh produce", "Sell by the kilo or the crate, keep stock honest, and take pickup or county-based delivery orders paid by M-Pesa."),
      s("Fashion and shoes", "Variants for size and colour, each with its own stock, and photos that sell."),
      s("Electronics and hardware", "SKUs, supplier purchase orders and low-stock lists so popular items do not run out."),
      s("Beauty and household goods", "Bundles by discount code, repeat-customer lists and marketing drafts for WhatsApp and SMS."),
      s("Made to order and services", "Products can skip stock tracking entirely, so you can take orders for things you make on request."),
    ],
  },
  ai: {
    title: "AI that helps, and knows its limits",
    intro: "Useful drafts and answers from your own shop data. You stay in charge of every decision.",
    cta: { label: "See pricing", href: "/pricing" },
    sections: [
      s("Product listing assistant", "Drafts a title, description, search text and tags in English or Swahili. You edit and save; nothing is published for you."),
      s("Photo help", "Checks photo size and quality, flags duplicates, removes location data, and suggests descriptions for people who use screen readers."),
      s("Commerce copilot", "Ask about your sales, stock and listings in plain words. It reads fixed reports, so figures come from your data. It can propose a stock change or hiding a product, and does nothing until you confirm."),
      s("Shopper and support assistants", "Help shoppers find products and answer questions from help articles you approve. Anything sensitive, such as payments, refunds or complaints, goes to a person."),
      s("Marketing drafts", "Campaign ideas, SMS, WhatsApp and email drafts that may only mention discounts you actually created."),
      s("How we keep it safe", "AI is off until you turn it on. Each plan has a monthly allowance and a usage log. Prompts and replies are not stored. Your text is cleaned of phone numbers and card-like numbers before it is sent. The AI never moves money, changes orders or edits customers.", ["Needs an AI provider to be connected by the platform", "Answers can still be wrong: check before you publish"]),
    ],
  },
  marketplace: {
    title: "Run a marketplace with independent sellers",
    intro: "On the Scale plan, let other businesses apply to sell in your shop.",
    cta: { label: "Talk to us", href: "/contact" },
    sections: [
      s("What works today", "Sellers apply online, you approve or suspend them, set each seller's commission rate, and assign products to them. A suspended seller's products disappear from the shop at once.", ["Seller applications and approvals", "Commission rate per seller", "Seller pages on your storefront"]),
      s("Statements, payouts and trust", "Each seller gets a statement of sales, refunds, your commission and what you owe them. You record a payout for a finished period and pay the seller yourself, or, if the platform team switches it on for your shop, send it by M-Pesa with a typed confirmation. Shoppers can report a problem, the seller replies, and you decide. You can require sellers to be verified before their products go live.", ["Seller statements and payout records (PDF too)", "Optional automatic M-Pesa payouts, off by default", "Shopper reports with seller reply and your decision", "Seller identity and business documents"]),
      s("Still true", "A shopper pays once, to your shop. Each seller sees and fulfils their own part of the order, and the platform never holds your sellers' money. Paying sellers involves regulated arrangements: check with your payment provider and adviser.", []),
    ],
  },
  integrations: {
    title: "Connects to what you already use",
    intro: "Working today, and what is planned.",
    sections: [
      s("Working today", "", ["M-Pesa payments through Safaricom Daraja (STK Push)", "Email through Resend or your own SMTP provider", "Text-message codes through Africa's Talking", "Your own web address (custom domain)", "CSV import and export for products and reports"]),
      s("Planned", "These are plans, not promises of a date.", ["Courier and delivery partners", "Accounting exports", "WhatsApp ordering"]),
    ],
  },
  security: {
    title: "Security and privacy",
    intro: "How your shop's data is protected, and where we are honest about what is still to come.",
    sections: [
      s("What is built", "", ["Every shop's data is kept apart: every query is scoped to your shop, with database row-level security as a second layer that is still being verified", "Staff roles with specific permissions, and a record of important actions", "Sign-in sessions that end when a password is reset, with a list of signed-in devices you can sign out", "Multi-factor sign-in with an authenticator app, required for our own staff", "Payment callbacks checked with per-shop secrets", "Customer phone numbers are not shown to AI features"]),
      s("What is not done yet", "This platform is new. It has not had an independent security audit and holds no security certification. Do not assume protections beyond those listed on this page.", ["Independent security review: planned", "Multi-factor sign-in for every shop owner is optional, not forced"]),
      s("Your data", "You own your shop's data. See the Privacy policy for how it is handled."),
    ],
  },
  about: {
    title: "About us",
    intro: "Tell visitors who you are, why you built this, and who stands behind it.",
    sections: [s("Our story", "This page has no text yet. A platform administrator can write it under Website content.")],
  },
  help: {
    title: "Help centre and FAQ",
    intro: "Quick answers. For anything else, contact us.",
    cta: { label: "Contact us", href: "/contact" },
    sections: [
      s("How do I get paid?", "Customers pay with an M-Pesa prompt. You need a payments account set up for your shop by the platform."),
      s("Is there a free plan?", "Yes. See the Pricing page for the current plans and limits."),
      s("Can I use my own domain?", "Yes, on paid plans."),
      s("Does the AI see my customers' details?", "No. Phone numbers and similar details are removed before text reaches AI features."),
      s("What happens when I cancel?", "Your shop stops being able to add products and take new plan features; contact us to export your data."),
    ],
  },
  contact: { title: "Talk to us", intro: "Tell us about your business and what you need. We reply by email.", sections: [] },
  terms: { title: "Terms of service", intro: LEGAL, notice: LEGAL, sections: [] },
  privacy: { title: "Privacy policy", intro: LEGAL, notice: LEGAL, sections: [] },
  cookies: {
    title: "Cookies and data handling", intro: LEGAL, notice: LEGAL,
    sections: [s("Cookies this site sets", "A sign-in cookie when you log in, a cart cookie on shop pages, and a small cookie that remembers your language. This site sets no advertising or analytics cookies.")],
  },
};

/** The edited page if one exists, otherwise the built-in text. Never throws: the website must render even if the API is down.
 *  Swahili pages are stored under "sw_<key>"; until one is edited, the built-in Swahili text is shown. */
export async function getPage(key: PageKey, lang: Lang = "en"): Promise<PageContent> {
  const r = await apiCall<{ page: PageContent | null }>(`/site/content/${lang === "sw" ? "sw_" : ""}${key}`);
  const edited = r.ok ? r.data.page : null;
  if (edited && edited.title) return { ...edited, sections: edited.sections ?? [] };
  return lang === "sw" ? DEFAULTS_SW[key] : DEFAULTS[key];
}
