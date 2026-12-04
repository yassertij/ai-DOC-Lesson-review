import { expect, test } from "vitest";
import fr from "../messages/fr.json";
import en from "../messages/en.json";
import ar from "../messages/ar.json";
import { dir, errorText, isLocale, messages } from "../lib/i18n";

test("arabic is rtl, others ltr", () => {
  expect(dir("ar")).toBe("rtl");
  expect(dir("fr")).toBe("ltr");
  expect(dir("en")).toBe("ltr");
});

test("rejects unknown locales", () => {
  expect(isLocale("de")).toBe(false);
  expect(messages("de")).toBe(messages("fr"));
});

const keys = (o: object, p = ""): string[] =>
  Object.entries(o).flatMap(([k, v]) => (typeof v === "object" ? keys(v, `${p}${k}.`) : [`${p}${k}`]));

test("all locales have the same keys", () => {
  expect(keys(en).sort()).toEqual(keys(fr).sort());
  expect(keys(ar).sort()).toEqual(keys(fr).sort());
});

test("error text falls back to default", () => {
  expect(errorText(messages("en"), 423)).toMatch(/locked/);
  expect(errorText(messages("en"), 500)).toBe("Something went wrong.");
});
