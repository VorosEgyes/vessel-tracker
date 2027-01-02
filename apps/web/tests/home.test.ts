import { expect, it } from "vitest";
import { languages } from "../src/lib/catalog";
import { fetchHomeTeaser, homeExcerpt, homeMessages } from "../src/lib/home";

const jsonResponse = (body: unknown) =>
  new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });

const baseItem = {
  id: 5,
  slug: "bare",
  name: "Bare",
  name_language: "hu",
  name_fallback: false,
  available_languages: ["hu"],
  vessel_category_name: "",
  vessel_category_name_language: "hu",
  vessel_category_name_fallback: false,
  operator_name: null,
  operator_name_translation: null,
  last_ais_received_at: null,
};

it("returns an empty teaser when the catalogue has no recent vessels", async () => {
  const fetcher = (async () =>
    jsonResponse({
      data: [],
      meta: { page: 1, per_page: 16, total: 0, has_more: false },
    })) as typeof fetch;
  const teaser = await fetchHomeTeaser("http://api.test", "", "hu", fetcher);
  expect(teaser).toEqual({
    total: 0,
    latestAisReceivedAt: null,
    vessels: [],
  });
});

it("keeps a vessel off the tiles when it has no presentable data", async () => {
  const fetcher = (async (input: RequestInfo | URL) => {
    const url = new URL(
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.href
          : input.url,
    );
    if (url.pathname === "/api/v1/vessels")
      return jsonResponse({
        data: [baseItem],
        meta: { page: 1, per_page: 16, total: 1, has_more: false },
      });
    if (url.pathname === "/api/v1/vessels/5")
      return jsonResponse({
        data: {
          ...baseItem,
          description: null,
          photos: [],
          flag_country_code: null,
          mmsi_country_code: null,
          build_year: null,
          length_m: null,
          passenger_capacity: null,
        },
        meta: { total: 1, translation_fallback: {} },
      });
    return new Response("{}", { status: 404 });
  }) as typeof fetch;
  const teaser = await fetchHomeTeaser("http://api.test", "", "hu", fetcher);
  expect(teaser.vessels).toEqual([]);
  expect(teaser.total).toBe(1);
});

it("shortens only the first paragraph of the vessel description", () => {
  expect(homeExcerpt(null)).toBeNull();
  expect(homeExcerpt("  \n ")).toBeNull();
  expect(homeExcerpt("First line.\n\nSecond paragraph.")).toBe("First line.");
  expect(homeExcerpt("word ".repeat(40))).toMatch(/^word(?: word)*…$/);
});

it("provides teaser labels in every language", () => {
  for (const lang of languages) {
    for (const value of Object.values(homeMessages[lang])) {
      expect(value.trim().length).toBeGreaterThan(0);
    }
  }
});
