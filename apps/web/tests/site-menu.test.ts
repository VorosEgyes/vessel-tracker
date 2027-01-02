import { describe, expect, it } from "vitest";
import { languages } from "../src/lib/catalog";
import { siteMenuItems, siteMenuMessages } from "../src/lib/site-menu";

describe("site menu", () => {
  it("links the core functions, the source notices and the populated reference pages", () => {
    for (const lang of languages) {
      const items = siteMenuItems(lang);
      expect(items.map((item) => item.href)).toEqual([
        `/${lang}/duna/hajok/`,
        `/${lang}/ais-vevo/`,
        `/${lang}/hajotipusok/`,
        `/${lang}/visszajelzes/`,
        `/${lang}/about/`,
      ]);
      expect(items.at(-1)?.label).toBe(lang === "hu" ? "Az oldalról" : "About");
      for (const item of items) {
        expect(item.label.trim().length).toBeGreaterThan(0);
      }
    }
  });

  it("does not link empty sections or pages left out of the menu", () => {
    for (const lang of languages) {
      const hrefs = siteMenuItems(lang).map((item) => item.href);
      expect(hrefs).not.toContain(`/${lang}/uzemeltetok/`);
      expect(hrefs).not.toContain(`/${lang}/forrasok/`);
      expect(hrefs).not.toContain(`/${lang}/kikotok/`);
      expect(hrefs).not.toContain(`/${lang}/zsilipek/`);
      expect(hrefs).not.toContain(`/${lang}/cikkek/`);
      expect(hrefs).not.toContain(`/${lang}/duna/kereses/`);
      expect(hrefs).not.toContain(`/${lang}/szakaszok/`);
    }
  });

  it("provides an accessible toggle label in each language", () => {
    for (const lang of languages) {
      expect(siteMenuMessages[lang].toggle.trim().length).toBeGreaterThan(0);
      expect(siteMenuMessages[lang].label.trim().length).toBeGreaterThan(0);
    }
  });
});
