import { cookies } from "next/headers";

export const LANGS = ["en", "sw"] as const;
export type Lang = (typeof LANGS)[number];
export const LANG_LABEL: Record<Lang, string> = { en: "English", sw: "Kiswahili" };

/** The visitor's chosen language (a plain cookie; it holds no personal data). English until they choose. */
export async function getLang(): Promise<Lang> {
  const v = (await cookies()).get("lang")?.value;
  return v === "sw" ? "sw" : "en";
}
