import fr from "../messages/fr.json";
import en from "../messages/en.json";
import ar from "../messages/ar.json";

export const locales = ["fr", "ar", "en"] as const;
export type Locale = (typeof locales)[number];
export type Messages = typeof fr;

const all: Record<Locale, Messages> = { fr, en, ar };

export const isLocale = (v: string): v is Locale => (locales as readonly string[]).includes(v);
export const dir = (l: Locale) => (l === "ar" ? "rtl" : "ltr");
export const messages = (l: string): Messages => all[isLocale(l) ? l : "fr"];
export const errorText = (m: Messages, status: number) =>
  (m.auth.errors as Record<string, string>)[String(status)] ?? m.auth.errors.default;
/** Gateway error codes (NO_ROUTE:<task>, CONSENT_REQUIRED, provider codes) to text. */
export const aiError = (l: string, code: string) => {
  const m = messages(l);
  const e = { ...(m.ai.errors as Record<string, string>), ...(m.chat.errors as Record<string, string>) };
  return e[code.split(":")[0]] ?? e.default;
};
