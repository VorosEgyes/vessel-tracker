import { describe, expect, it } from "vitest";
import { fetchPortPage, parsePortFilters } from "../src/lib/ports";

describe("port filters", () => {
  it("normalizes the search and country without inventing types or countries", () => {
    expect(
      parsePortFilters(
        new URLSearchParams({
          q: "  Buda  ",
          port_type: "future_type",
          country_code: " zz ",
        }),
      ),
    ).toEqual({ q: "Buda", port_type: "future_type", country_code: "ZZ" });
    expect(
      parsePortFilters(new URLSearchParams({ q: "  ", country_code: "" })),
    ).toEqual({});
    expect(parsePortFilters(new URLSearchParams({ country_code: "HUN" }))).toBe(
      null,
    );
  });

  it("sends filters with the resolved waterway and requested page", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      if (url.pathname.endsWith("/waterways"))
        return Response.json({
          data: [{ id: 2, code: "BALATON" }],
          meta: { page: 1, has_more: false },
        });
      expect(Object.fromEntries(url.searchParams)).toEqual({
        lang: "de",
        page: "2",
        per_page: "50",
        waterway_id: "2",
        q: "Buda & %",
        port_type: "marina",
        country_code: "HU",
      });
      return Response.json({
        data: [],
        meta: { page: 2, has_more: false },
      });
    };
    await fetchPortPage("https://example.test", "balaton", "de", 2, fetcher, {
      q: "Buda & %",
      port_type: "marina",
      country_code: "HU",
    });
  });
});
