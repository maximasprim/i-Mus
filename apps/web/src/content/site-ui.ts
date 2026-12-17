import type { Lang } from "@/lib/lang";

// Small pieces of text around the website's pages (menus, buttons, form labels), in both languages.
const EN = {
  skip: "Skip to content",
  nav: { features: "Features", solutions: "Solutions", ai: "AI", marketplace: "Marketplace", pricing: "Pricing", help: "Help" },
  foot: { integrations: "Integrations", security: "Security", about: "About", contact: "Contact", terms: "Terms", privacy: "Privacy", cookies: "Cookies" },
  signIn: "Sign in", createAccount: "Create an account", language: "Language", mainNav: "Main", accountNav: "Account", footerNav: "Footer", draft: "Draft:",
  home: { how: "See how it works", ready: "Ready to start?", readyText: "Create a free shop in a few minutes. No card needed.", create: "Create your shop", pricing: "See pricing", talk: "Talk to us" },
  pricing: {
    title: "Simple pricing", metaTitle: "Pricing", lead: "Start free. Upgrade when you need more products, staff or AI help. Prices in Kenya shillings.",
    unavailable: "Plans are not available right now. Please try again shortly, or", contactUs: "contact us", free: "Free", perMonth: "/ month", or: "or", aYear: "a year",
    trial: (d: number) => `${d}-day free trial`, products: "products", staff: (n: number | null | undefined) => `staff ${n === 1 ? "account" : "accounts"}`, ai: "AI requests a month",
    domain: "Your own web address", marketplace: "Marketplace with independent sellers", startFree: "Start free", choose: (n: string) => `Choose ${n}`, unlimited: "Unlimited",
    foot: "AI features also need an AI provider connected to the platform. Payment by M-Pesa. Questions?", talkToUs: "Talk to us",
  },
  contact: {
    metaTitle: "Contact", thanks: "Thank you. We will reply by email.", name: "Your name", email: "Email", phone: "Phone (optional)", company: "Business name (optional)",
    message: "What do you need?", leaveEmpty: "Leave this empty", send: "Send",
  },
};
const SW: typeof EN = {
  skip: "Ruka hadi maudhui",
  nav: { features: "Huduma", solutions: "Suluhisho", ai: "AI", marketplace: "Soko", pricing: "Bei", help: "Msaada" },
  foot: { integrations: "Miunganisho", security: "Usalama", about: "Kuhusu", contact: "Wasiliana", terms: "Masharti", privacy: "Faragha", cookies: "Vidakuzi" },
  signIn: "Ingia", createAccount: "Fungua akaunti", language: "Lugha", mainNav: "Menyu kuu", accountNav: "Akaunti", footerNav: "Chini ya ukurasa", draft: "Rasimu:",
  home: { how: "Angalia inavyofanya kazi", ready: "Uko tayari kuanza?", readyText: "Fungua duka bila malipo ndani ya dakika chache. Huhitaji kadi.", create: "Fungua duka lako", pricing: "Tazama bei", talk: "Zungumza nasi" },
  pricing: {
    title: "Bei rahisi", metaTitle: "Bei", lead: "Anza bila malipo. Ongeza kifurushi unapohitaji bidhaa zaidi, wafanyakazi zaidi au msaada wa AI. Bei ni kwa shilingi za Kenya.",
    unavailable: "Vifurushi havipatikani kwa sasa. Tafadhali jaribu tena baadaye, au", contactUs: "wasiliana nasi", free: "Bure", perMonth: "/ mwezi", or: "au", aYear: "kwa mwaka",
    trial: (d: number) => `Jaribio la bure la siku ${d}`, products: "bidhaa", staff: (n: number | null | undefined) => (n === 1 ? "akaunti ya mfanyakazi" : "akaunti za wafanyakazi"), ai: "maombi ya AI kwa mwezi",
    domain: "Anwani yako mwenyewe ya wavuti", marketplace: "Soko lenye wauzaji huru", startFree: "Anza bila malipo", choose: (n: string) => `Chagua ${n}`, unlimited: "Bila kikomo",
    foot: "Huduma za AI pia zinahitaji mtoa huduma wa AI aliyeunganishwa na jukwaa. Malipo kwa M-Pesa. Maswali?", talkToUs: "Zungumza nasi",
  },
  contact: {
    metaTitle: "Wasiliana", thanks: "Asante. Tutakujibu kwa barua pepe.", name: "Jina lako", email: "Barua pepe", phone: "Simu (si lazima)", company: "Jina la biashara (si lazima)",
    message: "Unahitaji nini?", leaveEmpty: "Acha hii wazi", send: "Tuma",
  },
};

export const siteUi = (lang: Lang) => (lang === "sw" ? SW : EN);
