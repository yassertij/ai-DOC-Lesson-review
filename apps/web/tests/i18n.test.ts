import { expect, test } from "vitest";
import { dir, isLocale } from "../lib/i18n";

test("arabic is rtl, others ltr", () => {
  expect(dir("ar")).toBe("rtl");
  expect(dir("fr")).toBe("ltr");
  expect(dir("en")).toBe("ltr");
});

test("rejects unknown locales", () => {
  expect(isLocale("de")).toBe(false);
  expect(isLocale("fr")).toBe(true);
});
