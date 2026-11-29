import { describe, expect, it, vi } from "vitest";
import {
  fetchOperatorFleet,
  operatorCatalogParams,
  operatorFleetPath,
  operatorFleetPage,
  operatorName,
} from "../src/lib/operators";
import { referenceOptionLabel } from "../src/lib/catalog";

describe("operator fleets", () => {
  it("uses the operator ID and area in the existing catalogue API", async () => {
    const fetcher = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(
          JSON.stringify({ data: [], meta: { page: 2, has_more: false } }),
          {
            status: 200,
            headers: { "content-type": "application/json" },
          },
        ),
    );
    const result = await fetchOperatorFleet(
      "https://api.example.test",
      "balaton",
      "de",
      42,
      2,
      fetcher,
    );
    const request = fetcher.mock.calls[0][0] as unknown as Request;
    const url = new URL(request.url);
    expect(url.pathname).toBe("/api/v1/vessels");
    expect(Object.fromEntries(url.searchParams)).toMatchObject({
      operator: "42",
      area: "balaton",
      lang: "de",
      page: "2",
    });
    expect(result.meta.page).toBe(2);
  });

  it("validates paths and pages rather than silently dropping the filter", () => {
    expect(operatorFleetPath("en", 3)).toBe("/en/uzemeltetok/3/");
    expect(operatorCatalogParams(3).get("operator")).toBe("3");
    for (const id of [0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1])
      expect(() => operatorCatalogParams(id)).toThrow();
    expect(() => operatorFleetPath("hu", 0)).toThrow();
    expect(() => operatorCatalogParams(3, 0)).toThrow();
  });

  it("rejects a wrong page or an empty intermediate fleet page", async () => {
    for (const meta of [
      { page: 2, has_more: false },
      { page: 1, has_more: true },
    ]) {
      const fetcher = vi.fn(
        async () =>
          new Response(JSON.stringify({ data: [], meta }), {
            headers: { "content-type": "application/json" },
          }),
      );
      await expect(
        fetchOperatorFleet(
          "https://api.example.test",
          "duna",
          "hu",
          3,
          1,
          fetcher,
        ),
      ).rejects.toThrow("Invalid operator fleet pagination");
    }
  });

  it("parses independent fleet pages without accepting ambiguous values", () => {
    const params = new URLSearchParams("duna_page=3&balaton_page=2");
    expect(operatorFleetPage(params, "duna")).toBe(3);
    expect(operatorFleetPage(params, "balaton")).toBe(2);
    expect(operatorFleetPage(new URLSearchParams(), "duna")).toBe(1);
    for (const raw of [
      "0",
      "-1",
      "1.5",
      "01",
      "9007199254740992",
      "2&duna_page=3",
    ])
      expect(() =>
        operatorFleetPage(new URLSearchParams(`duna_page=${raw}`), "duna"),
      ).toThrow();
  });

  it("identifies missing or fallback operator names without inventing a language", () => {
    const base = {
      id: 8,
      name: " ",
      legal_name: "Legal name",
      name_language: null,
      name_fallback: true,
      country_code: "HU",
      founded: null,
      website: null,
    };
    const legal = operatorName(base, "en");
    expect(referenceOptionLabel(legal, "en")).toBe(
      "Legal name · Translation unavailable",
    );
    expect(operatorName({ ...base, legal_name: "" }, "hu").name).toBe(
      "Nincs adat (8)",
    );
    const fallback = operatorName(
      { ...base, name: "Name", name_language: "en" },
      "de",
    );
    expect(referenceOptionLabel(fallback, "de")).toBe(
      "Name · Andere Sprache: EN",
    );
  });
});
