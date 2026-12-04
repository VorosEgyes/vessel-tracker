import { describe, expect, it, vi } from "vitest";
import {
  fetchCatalog,
  fetchCatalogOptions,
  liveVesselPath,
  messages,
  parseQuery,
  referenceOptionLabel,
  translatedValue,
  vesselPath,
  vesselPathForLanguages,
  vesselStatuses,
  verificationLevels,
} from "../src/lib/catalog";
import {
  catalogContext,
  catalogReturnPath,
  vesselPathWithCatalog,
} from "../src/lib/catalog-navigation";
import {
  fetchVessel,
  formatTimestamp,
  identifierTypeLabel,
  listAllVessels,
  originLabel,
  vesselStaticPaths,
} from "../src/lib/vessel";
import {
  fetchPortPage,
  listPortsForBuild,
  portPath,
  portTypeLabel,
} from "../src/lib/ports";

describe("catalogue", () => {
  it("provides an API-backed detail path for a vessel not present in the build", () => {
    expect(liveVesselPath("hu", 123)).toBe("/hu/hajoadatlap/?id=123");
    expect(() => liveVesselPath("hu", 0)).toThrow();
  });
  it("uses the same language preference for detail links as vessel names", () => {
    expect(vesselPathForLanguages("de", "ship", ["hu", "en"])).toBe(
      "/en/hajos/ship/",
    );
    expect(vesselPathForLanguages("de", "ship", ["hu"])).toBe(
      "/hu/hajos/ship/",
    );
    expect(vesselPathForLanguages("hu", "ship", ["de", "en"])).toBe(
      "/en/hajos/ship/",
    );
    expect(vesselPathForLanguages("hu", "ship", ["de"])).toBe(
      "/de/hajos/ship/",
    );
    expect(vesselPathForLanguages("de", "ship", ["hu", "en", "de"])).toBe(
      "/de/hajos/ship/",
    );
    expect(vesselPathForLanguages("hu", "ship", [])).toBe("/hu/hajos/ship/");
  });

  it("labels fallback and untranslated reference options without changing their values", () => {
    for (const lang of ["hu", "en", "de"] as const) {
      expect(
        referenceOptionLabel(
          { name: "Ship", name_fallback: false, name_language: lang },
          lang,
        ),
      ).toBe("Ship");
      expect(
        referenceOptionLabel(
          { name: "Ship", name_fallback: true, name_language: "en" },
          lang,
        ),
      ).toBe(`Ship · ${messages[lang].fallbackLanguage}: EN`);
      expect(
        referenceOptionLabel(
          { name: "CODE", name_fallback: true, name_language: null },
          lang,
        ),
      ).toBe(`CODE · ${messages[lang].translationMissing}`);
    }
  });
  it("preserves only catalogue state in a safe internal return path", () => {
    const search =
      "?q=A%26B&type=cargo&operator=7&status=active&verification=name_only&sort=length&order=desc&page=3&extra=ignore";
    const detailUrl = vesselPathWithCatalog(
      "/hu/hajos/ship/",
      "balaton",
      search,
    );
    const context = detailUrl.slice(detailUrl.indexOf("?"));
    expect(catalogReturnPath("hu", "duna", context)).toBe(
      "/hu/balaton/hajok?q=A%26B&sort=length&order=desc&status=active&verification=name_only&type=cargo&operator=7&page=3",
    );
    expect(catalogReturnPath("de", "duna", context)).toMatch(
      /^\/de\/balaton\/hajok\?/,
    );
    expect(
      catalogReturnPath(
        "hu",
        "duna",
        "?catalog_area=//evil.test&catalog_query=q%3Dtest",
      ),
    ).toBe("/hu/duna/hajok");
    expect(catalogReturnPath("hu", "duna", "")).toBe("/hu/duna/hajok");
    expect(catalogContext("duna", "").toString()).toBe("catalog_area=duna");
    const escaped = new URLSearchParams({
      catalog_area: "duna",
      catalog_query: "q=//evil.test%26page%3D2&redirect=https://evil.test",
    });
    expect(catalogReturnPath("en", "balaton", `?${escaped}`)).toBe(
      "/en/duna/hajok?q=%2F%2Fevil.test%26page%3D2",
    );
  });

  it("validates URL state and preserves the selected area and language", () => {
    expect(
      parseQuery(
        new URLSearchParams("q=%20boat%20&sort=length&order=desc&page=2"),
        "balaton",
        "en",
      ),
    ).toEqual({
      area: "balaton",
      lang: "en",
      q: "boat",
      sort: "length",
      order: "desc",
      page: 2,
      per_page: 50,
    });
  });

  it("keeps and validates inclusive Balaton passenger bounds", () => {
    const params = new URLSearchParams("min_passengers=0&max_passengers=120");
    expect(parseQuery(params, "balaton", "hu")).toMatchObject({
      min_passengers: 0,
      max_passengers: 120,
    });
    const context = catalogContext("balaton", params.toString());
    expect(catalogReturnPath("hu", "duna", context.toString())).toBe(
      "/hu/balaton/hajok?min_passengers=0&max_passengers=120",
    );
    for (const raw of ["-1", "1.5", "1e2", "2147483648", "abc"]) {
      expect(() =>
        parseQuery(
          new URLSearchParams({ min_passengers: raw }),
          "balaton",
          "hu",
        ),
      ).toThrow();
    }
    expect(() =>
      parseQuery(
        new URLSearchParams("min_passengers=120&max_passengers=80"),
        "balaton",
        "hu",
      ),
    ).toThrow();
    expect(() => parseQuery(params, "duna", "hu")).toThrow();
  });

  it("preserves Balaton amenity filters including false and rejects invalid values", () => {
    const params = new URLSearchParams(
      "has_enclosed_deck=true&has_toilet=false&has_restaurant=true&has_reported_accessibility=false",
    );
    expect(parseQuery(params, "balaton", "hu")).toMatchObject({
      has_enclosed_deck: true,
      has_toilet: false,
      has_restaurant: true,
      has_reported_accessibility: false,
    });
    expect(
      catalogReturnPath(
        "hu",
        "duna",
        catalogContext("balaton", params.toString()).toString(),
      ),
    ).toBe(
      "/hu/balaton/hajok?has_enclosed_deck=true&has_toilet=false&has_restaurant=true&has_reported_accessibility=false",
    );
    expect(() => parseQuery(params, "duna", "hu")).toThrow();
    expect(() =>
      parseQuery(new URLSearchParams("has_toilet=unknown"), "balaton", "hu"),
    ).toThrow();
    expect(() =>
      parseQuery(
        new URLSearchParams("has_restaurant=unknown"),
        "balaton",
        "hu",
      ),
    ).toThrow();
    expect(() =>
      parseQuery(
        new URLSearchParams("has_reported_accessibility=unknown"),
        "balaton",
        "hu",
      ),
    ).toThrow();
    expect(() =>
      parseQuery(
        new URLSearchParams("has_reported_accessibility=false"),
        "duna",
        "hu",
      ),
    ).toThrow();
  });

  it("preserves exact nonempty type codes in catalogue requests and return links", async () => {
    const type = " cargo /+ ";
    const query = new URLSearchParams({ type });
    expect(parseQuery(query, "duna", "hu").type).toBe(type);
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      expect(url.searchParams.get("type")).toBe(type);
      return Response.json({ data: [], meta: { page: 1, has_more: false } });
    };
    await fetchCatalog("https://example.test", "duna", "hu", query, fetcher);
    const detailUrl = vesselPathWithCatalog(
      "/hu/hajos/test/",
      "duna",
      `?${query}`,
    );
    const returnPath = catalogReturnPath(
      "hu",
      "duna",
      detailUrl.slice(detailUrl.indexOf("?")),
    );
    expect(
      new URL(returnPath, "https://example.test").searchParams.get("type"),
    ).toBe(type);
    expect(
      parseQuery(new URLSearchParams({ type: "   " }), "duna", "hu").type,
    ).toBe("   ");
    expect(
      parseQuery(new URLSearchParams({ type: "" }), "duna", "hu").type,
    ).toBeUndefined();
  });
});

describe("port list", () => {
  it("uses safe IDs even for arbitrary or case-colliding port codes", async () => {
    expect(portPath("hu", 123)).toBe("/hu/kikotok/p-123/");
    expect(() => portPath("hu", -1)).toThrow("Invalid port ID");
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      if (url.pathname.endsWith("/waterways"))
        return Response.json({
          data: [
            { id: 1, code: "DUNA" },
            { id: 2, code: "BALATON" },
          ],
          meta: { page: 1, has_more: false },
        });
      const id = Number(url.searchParams.get("waterway_id"));
      return Response.json({
        data: [{ id, waterway_id: id, code: id === 1 ? "PT 1/" : "pt 1/" }],
        meta: { page: 1, has_more: false },
      });
    };
    const entries = await listPortsForBuild("https://example.test", fetcher);
    expect(entries.map(({ port }) => portPath("hu", port.id))).toEqual([
      "/hu/kikotok/p-1/",
    ]);
  });

  it("resolves the selected waterway across pages and requests one port page", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      const page = Number(url.searchParams.get("page"));
      if (url.pathname.endsWith("/waterways"))
        return Response.json({
          data: [{ id: page, code: page === 1 ? "DUNA" : "BALATON" }],
          meta: { page, has_more: page === 1 },
        });
      expect(url.searchParams.get("waterway_id")).toBe("2");
      expect(url.searchParams.get("lang")).toBe("de");
      expect(page).toBe(2);
      return Response.json({
        data: [{ id: 8, waterway_id: 2 }],
        meta: { page, has_more: false },
      });
    };
    expect(
      (await fetchPortPage("https://example.test", "balaton", "de", 2, fetcher))
        .data,
    ).toHaveLength(1);
    expect(portTypeLabel("de", "marina")).toBe("Marina");
    expect(portTypeLabel("en", "unknown")).toBe("unknown");
  });

  it("rejects failed, malformed or wrong-waterway results", async () => {
    const fetcher =
      (portResponse: Response): typeof fetch =>
      async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        return url.pathname.endsWith("/waterways")
          ? Response.json({
              data: [{ id: 1, code: "DUNA" }],
              meta: { page: 1, has_more: false },
            })
          : portResponse;
      };
    await expect(
      fetchPortPage(
        "https://example.test",
        "duna",
        "hu",
        1,
        fetcher(new Response(null, { status: 503 })),
      ),
    ).rejects.toThrow("HTTP 503");
    await expect(
      fetchPortPage(
        "https://example.test",
        "duna",
        "hu",
        1,
        fetcher(
          Response.json({
            data: [{ id: 1, waterway_id: 2 }],
            meta: { page: 1, has_more: false },
          }),
        ),
      ),
    ).rejects.toThrow("Invalid port page");
    await expect(
      fetchPortPage(
        "https://example.test",
        "duna",
        "hu",
        1,
        fetcher(Response.json({ data: [], meta: { page: 1, has_more: true } })),
      ),
    ).rejects.toThrow("Invalid port page");
    await expect(
      fetchPortPage(
        "https://example.test",
        "balaton",
        "hu",
        1,
        fetcher(
          Response.json({ data: [], meta: { page: 1, has_more: false } }),
        ),
      ),
    ).rejects.toThrow("Missing or ambiguous waterway");
  });
});

describe("vessel pages", () => {
  it("encodes links and rejects invalid path segments", () => {
    expect(vesselPath("en", "a b/<ship>")).toBe(
      "/en/hajos/a%20b%2F%3Cship%3E/",
    );
    expect(() => vesselPath("hu", "..")).toThrow("Invalid vessel slug");
  });

  it("reads every catalogue page and rejects repeated or inconsistent pages", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      const page = Number(url.searchParams.get("page"));
      return Response.json({
        data: [
          { id: page, slug: `ship-${page}`, available_languages: ["hu", "en"] },
        ],
        meta: { page, total: 2, per_page: 1, has_more: page === 1 },
      });
    };
    expect(
      (await listAllVessels("https://example.test", "duna", fetcher)).map(
        (item) => item.id,
      ),
    ).toEqual([1, 2]);
    await expect(
      listAllVessels("https://example.test", "duna", async () =>
        Response.json({ data: [], meta: { page: 1, has_more: true } }),
      ),
    ).rejects.toThrow("Invalid catalogue pagination");
    await expect(
      listAllVessels("https://example.test", "duna", async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        const page = Number(url.searchParams.get("page"));
        return Response.json({
          data: [{ id: 1, available_languages: ["hu"] }],
          meta: { page, has_more: page === 1 },
        });
      }),
    ).rejects.toThrow("Repeated vessel");
  });

  it("propagates detail and alias failures and refuses incomplete aliases", async () => {
    const detailFailure: typeof fetch = async () =>
      new Response(null, { status: 503 });
    await expect(
      fetchVessel("https://example.test", 1, "hu", detailFailure),
    ).rejects.toThrow("HTTP 503");
    const aliasFailure: typeof fetch = async (request) => {
      const url = request instanceof Request ? request.url : String(request);
      if (url.endsWith("/aliases")) return new Response(null, { status: 502 });
      return url.endsWith("/identifiers") || url.endsWith("/certificates")
        ? Response.json({ data: [], meta: { has_more: false } })
        : Response.json({ data: { id: 1 } });
    };
    await expect(
      fetchVessel("https://example.test", 1, "hu", aliasFailure),
    ).rejects.toThrow("aliases request failed: HTTP 502");
    const incomplete: typeof fetch = async (request) => {
      const url = request instanceof Request ? request.url : String(request);
      return url.endsWith("/aliases") ||
        url.endsWith("/identifiers") ||
        url.endsWith("/certificates")
        ? Response.json({
            data: [],
            meta: { has_more: url.endsWith("/aliases") },
          })
        : Response.json({ data: { id: 1 } });
    };
    await expect(
      fetchVessel("https://example.test", 1, "hu", incomplete),
    ).rejects.toThrow("Incomplete aliases");
  });

  it("rejects errors and incomplete identifier or certificate responses", async () => {
    for (const endpoint of ["identifiers", "certificates"]) {
      for (const incomplete of [false, true]) {
        const fetcher: typeof fetch = async (request) => {
          const url =
            request instanceof Request ? request.url : String(request);
          if (url.endsWith(`/${endpoint}`))
            return incomplete
              ? Response.json({ data: [], meta: { has_more: true } })
              : new Response(null, { status: 503 });
          if (
            ["aliases", "identifiers", "certificates"].some((part) =>
              url.endsWith(`/${part}`),
            )
          )
            return Response.json({ data: [], meta: { has_more: false } });
          return Response.json({ data: { id: 1 } });
        };
        await expect(
          fetchVessel("https://example.test", 1, "hu", fetcher),
        ).rejects.toThrow(
          incomplete
            ? `Incomplete ${endpoint}`
            : `${endpoint} request failed: HTTP 503`,
        );
      }
    }
  });

  it("translates known identifier and origin labels without hiding unknown codes", () => {
    expect(identifierTypeLabel("national_reg_no", "hu")).toBe(
      "Nemzeti lajstromszám",
    );
    expect(identifierTypeLabel("mmsi", "de")).toBe("MMSI");
    expect(identifierTypeLabel("unknown", "en")).toBe("unknown");
    expect(identifierTypeLabel("constructor", "en")).toBe("constructor");
    expect(originLabel("official", "de")).toBe("Behördliche Angabe");
    expect(originLabel("unknown", "en")).toBe("unknown");
    expect(originLabel("__proto__", "en")).toBe("__proto__");
  });

  it("formats timestamps in UTC and distinguishes missing from invalid data", () => {
    expect(formatTimestamp(null, "hu")).toBe("Nincs adat");
    expect(formatTimestamp("2026-01-01T12:00:00Z", "en")).toContain("UTC");
    expect(() => formatTimestamp("invalid", "en")).toThrow("Invalid timestamp");
  });
  it("rejects colliding and invalid static routes", async () => {
    const api =
      (slug: string): typeof fetch =>
      async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        return Response.json({
          data: [1, 2].map((id) => ({
            id,
            operating_area: url.searchParams.get("area"),
            slug,
            available_languages: ["hu"],
          })),
          meta: { page: 1, has_more: false },
        });
      };
    await expect(
      vesselStaticPaths("https://example.test", api("same")),
    ).rejects.toThrow("Duplicate vessel slug");
    await expect(
      vesselStaticPaths("https://example.test", api("../bad")),
    ).rejects.toThrow("Invalid vessel slug");
  });
  it("generates detail routes only for available vessel-name translations", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      return Response.json({
        data:
          url.searchParams.get("area") === "duna"
            ? [
                {
                  id: 1,
                  operating_area: "duna",
                  slug: "translated-vessel",
                  available_languages: ["hu", "en"],
                },
              ]
            : [],
        meta: { page: 1, has_more: false },
      });
    };
    const paths = await vesselStaticPaths("https://example.test", fetcher);
    expect(paths.map(({ params }) => params.lang)).toEqual(["hu", "en"]);
  });
  it("generates detail routes for vessels without a known name", async () => {
    const fetcher: typeof fetch = async () =>
      Response.json({
        data: [
          {
            id: 1,
            operating_area: "duna",
            slug: "243123456",
            name_language: null,
            available_languages: [],
          },
          {
            id: 2,
            operating_area: "duna",
            slug: "foreign-name",
            name_language: "fr",
            available_languages: [],
          },
        ],
        meta: { page: 1, has_more: false },
      });
    const paths = await vesselStaticPaths("https://example.test", fetcher);
    expect(paths.map(({ params }) => params)).toEqual([
      { lang: "hu", slug: "243123456" },
      { lang: "en", slug: "243123456" },
      { lang: "de", slug: "243123456" },
    ]);
  });
});

describe("catalogue query and translations", () => {
  it("passes supported filters and drops invalid values", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      expect(url.searchParams.get("status")).toBe("inactive");
      expect(url.searchParams.get("verification")).toBe("ais_partial");
      expect(url.searchParams.get("page")).toBe("3");
      expect(url.searchParams.get("type")).toBe("cargo");
      expect(url.searchParams.get("operator")).toBe("7");
      expect(url.searchParams.get("moving")).toBe("false");
      expect(url.searchParams.has("section")).toBe(false);
      return Response.json({
        data: [],
        meta: { page: 3, total: 0, per_page: 50, has_more: false },
      });
    };
    await fetchCatalog(
      "https://example.test",
      "duna",
      "hu",
      new URLSearchParams(
        "status=inactive&verification=ais_partial&page=3&type=cargo&operator=7&moving=false&section=5",
      ),
      fetcher,
    );
    const invalid = parseQuery(
      new URLSearchParams("status=bad&verification=bad"),
      "duna",
      "hu",
    );
    expect(invalid.status).toBeUndefined();
    expect(invalid.verification).toBeUndefined();
    const all = parseQuery(
      new URLSearchParams("status=&verification="),
      "duna",
      "hu",
    );
    expect(all.status).toBeUndefined();
    expect(all.verification).toBeUndefined();
    expect(
      parseQuery(new URLSearchParams("moving=true"), "duna", "hu").moving,
    ).toBe(true);
    expect(
      parseQuery(new URLSearchParams("moving=false"), "duna", "hu").moving,
    ).toBe(false);
    expect(
      parseQuery(new URLSearchParams("moving=invalid"), "duna", "hu").moving,
    ).toBeUndefined();
    expect(
      parseQuery(new URLSearchParams("section=5&basin=7"), "duna", "hu")
        .section,
    ).toBeUndefined();
    expect(
      parseQuery(new URLSearchParams("section=5&basin=7"), "balaton", "hu")
        .basin,
    ).toBe(7);
    expect(
      parseQuery(new URLSearchParams("section=9007199254740992"), "duna", "hu")
        .section,
    ).toBeUndefined();
    for (const operator of ["0", "-1", "1.5", "1e2", "9007199254740992", ""]) {
      expect(
        parseQuery(new URLSearchParams({ operator }), "duna", "hu").operator,
      ).toBeUndefined();
    }
    for (const status of vesselStatuses) {
      expect(
        parseQuery(new URLSearchParams({ status }), "duna", "hu").status,
      ).toBe(status);
    }
    for (const verification of verificationLevels) {
      expect(
        parseQuery(new URLSearchParams({ verification }), "balaton", "en")
          .verification,
      ).toBe(verification);
    }
  });

  it("loads every localized reference page and rejects bad pagination and failures", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      expect(url.searchParams.get("lang")).toBe("de");
      expect(url.searchParams.get("per_page")).toBe("200");
      const page = Number(url.searchParams.get("page"));
      return Response.json({
        data: [
          url.pathname.endsWith("waterways")
            ? {
                id: page,
                code: page === 1 ? "DUNA" : "BALATON",
                name: `waterway ${page}`,
              }
            : url.pathname.endsWith("river-sections") ||
                url.pathname.endsWith("basins")
              ? { id: page, waterway_id: page, name: `location ${page}` }
              : url.pathname.endsWith("operators")
                ? { id: page, name: `operator ${page}` }
                : { code: `type-${page}`, name: `type ${page}` },
        ],
        meta: { page, has_more: page === 1 },
      });
    };
    const options = await fetchCatalogOptions(
      "https://example.test",
      "de",
      "duna",
      fetcher,
    );
    expect(options.types.map((item) => item.code)).toEqual([
      "type-1",
      "type-2",
    ]);
    expect(options.operators.map((item) => item.id)).toEqual([1, 2]);
    expect(options.locations.map((item) => item.id)).toEqual([1]);
    const balaton = await fetchCatalogOptions(
      "https://example.test",
      "de",
      "balaton",
      fetcher,
    );
    expect(balaton.locations.map((item) => item.id)).toEqual([2]);
    await expect(
      fetchCatalogOptions(
        "https://example.test",
        "hu",
        "duna",
        async () => new Response(null, { status: 503 }),
      ),
    ).rejects.toThrow("HTTP 503");
    await expect(
      fetchCatalogOptions("https://example.test", "hu", "duna", async () =>
        Response.json({ data: [], meta: { page: 1, has_more: true } }),
      ),
    ).rejects.toThrow("pagination");
    const empty = await fetchCatalogOptions(
      "https://example.test",
      "hu",
      "duna",
      async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        return Response.json({
          data: url.pathname.endsWith("waterways")
            ? [{ id: 1, code: "DUNA" }]
            : [],
          meta: { page: 1, has_more: false },
        });
      },
    );
    expect(empty).toEqual({ types: [], operators: [], locations: [] });
    await expect(
      fetchCatalogOptions("https://example.test", "hu", "duna", async () =>
        Response.json({ data: [], meta: { page: 2, has_more: false } }),
      ),
    ).rejects.toThrow("pagination");
    await expect(
      fetchCatalogOptions(
        "https://example.test",
        "hu",
        "duna",
        async (request) => {
          const url = new URL(
            request instanceof Request ? request.url : String(request),
          );
          const page = Number(url.searchParams.get("page"));
          return Response.json({
            data: [
              url.pathname.endsWith("operators")
                ? { id: 1 }
                : { code: "repeated" },
            ],
            meta: { page, has_more: page === 1 },
          });
        },
      ),
    ).rejects.toThrow("Repeated");
  });

  it("falls back for invalid URL state", () => {
    expect(
      parseQuery(
        new URLSearchParams("sort=bad&order=bad&page=-5"),
        "duna",
        "hu",
      ),
    ).toMatchObject({
      sort: "name",
      order: "asc",
      page: 1,
    });
  });

  it("fetches with typed query parameters and propagates HTTP and network errors", async () => {
    const fetcher: typeof fetch = vi.fn(async (request) => {
      expect(
        new URL(
          request instanceof Request ? request.url : String(request),
        ).searchParams.get("area"),
      ).toBe("balaton");
      return Response.json({
        data: [],
        meta: { page: 1, total: 0, per_page: 50, has_more: false },
      });
    });
    const data = await fetchCatalog(
      "https://example.test",
      "balaton",
      "de",
      new URLSearchParams(),
      fetcher,
    );
    expect(data.data).toEqual([]);
    await expect(
      fetchCatalog(
        "https://example.test",
        "duna",
        "hu",
        new URLSearchParams(),
        async () => new Response(null, { status: 503 }),
      ),
    ).rejects.toThrow("HTTP 503");
    await expect(
      fetchCatalog(
        "https://example.test",
        "duna",
        "hu",
        new URLSearchParams(),
        async () => {
          throw new Error("offline");
        },
      ),
    ).rejects.toThrow("offline");
  });

  it("has translated labels for all catalogue languages", () => {
    for (const lang of ["hu", "en", "de"] as const) {
      expect(translatedValue(lang, "active")).toBe(messages[lang].active);
      expect(translatedValue(lang, "unknown")).toBe("unknown");
    }
  });
});
